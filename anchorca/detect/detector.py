"""Stage 1 scoring: per-service anomaly detection in four scenarios.

Every service is scored against its own normal behaviour, learned from a
training window at the start of the run. Each feature is first scaled with
the training median and MAD (robust z-score). The scenarios from the project
proposal then decide which steps are anomalous:

- ae: an autoencoder learns to rebuild normal steps. A step it rebuilds
  badly (reconstruction error above the training maximum) is anomalous.
- iforest_pelt: an Isolation Forest flags unusual combinations of features
  (point anomalies), and PELT flags sustained shifts in single features
  (regime anomalies). Either one makes the step anomalous.
- lof_pelt: the same with Local Outlier Factor in place of the forest.
- gated: PELT runs all the time as a cheap trigger with a lower level.
  Isolation Forest and LOF are consulted only inside the regimes it marks,
  and a step is anomalous when either of them confirms it.

A regime anomaly is a PELT regime whose median deviates by more than the
given level from the training median. It catches a sustained shift in one
feature, which the point detectors dilute when only one of many features
moves. Short spikes are left to the persistence filter.

This version replays a recorded run. PELT runs on the whole series, an
online version will run it on a sliding window.
"""

import numpy as np
import pandas as pd
import ruptures as rpt
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import LocalOutlierFactor
from sklearn.neural_network import MLPRegressor

Z_CLIP = 50.0


# Smallest change in each feature that counts as one unit of deviation.
# Without these floors a nearly idle feature (a cache that receives a few
# bytes per second) turns every small fluctuation into a huge z-score.
ABS_FLOOR = {
    "cpu_usage_cores": 0.005,
    "cpu_throttled_seconds": 0.01,
    "memory_working_set_bytes": 5e6,
    "network_rx_bytes": 2e3,
    "network_tx_bytes": 2e3,
    "span_p50_ms": 0.5,
    "span_p95_ms": 1.0,
    "span_count": 2.0,
    "span_errors": 0.5,
    "silent": 0.01,
}


def robust_scale(frame, train):
    median = train.median()
    mad = (train - median).abs().median() * 1.4826
    floor = pd.Series({c: ABS_FLOOR.get(c, 1e-3) for c in frame.columns})
    scale = np.maximum(mad, np.maximum(median.abs() * 0.05, floor))
    return ((frame - median) / scale).clip(-Z_CLIP, Z_CLIP)


def pelt_regimes(series, train_mask, min_size=3):
    """Return a list of (start_index, end_index) regimes of a 1-D series.

    The PELT penalty is set from the variance of the training window, the
    normal noise level. Using the variance of the whole series would let a
    large fault inflate the penalty until PELT stops splitting, and the fault
    would then be averaged with the normal steps around it.
    """
    signal = np.asarray(series, dtype=float).reshape(-1, 1)
    noise = np.var(signal[np.asarray(train_mask)])
    penalty = 3 * np.log(len(signal)) * max(noise, 1.0)
    breaks = rpt.Pelt(model="l2", min_size=min_size).fit(signal).predict(pen=penalty)
    starts = [0] + breaks[:-1]
    return list(zip(starts, breaks))


SCENARIOS = ("ae", "iforest_pelt", "lof_pelt", "gated")


def iforest_scores(z, train_mask, seed=0, margin=0.05):
    forest = IsolationForest(n_estimators=200, random_state=seed)
    forest.fit(z[train_mask].values)
    score = -forest.score_samples(z.values)
    return score, score[train_mask.values].max() + margin


def lof_scores(z, train_mask, factor=1.1):
    train = z[train_mask].values
    lof = LocalOutlierFactor(n_neighbors=min(10, len(train) - 1), novelty=True)
    lof.fit(train)
    # About 1 for a step as dense as its neighbours, larger for outliers.
    score = -lof.score_samples(z.values)
    return score, score[train_mask.values].max() * factor


def ae_scores(z, train_mask, seed=0, factor=1.5):
    """Reconstruction error of a small autoencoder trained on the normal steps."""
    train = z[train_mask].values
    width = max(2, z.shape[1] // 2)
    # L-BFGS suits the small training set (about 30 steps) better than the
    # default stochastic optimizer, which does not settle on so few samples.
    ae = MLPRegressor(hidden_layer_sizes=(width,), activation="tanh",
                      solver="lbfgs", max_iter=2000, random_state=seed, alpha=10.0)
    ae.fit(train, train)
    score = ((ae.predict(z.values) - z.values) ** 2).mean(axis=1)
    # The 95th percentile, not the maximum: reconstruction error is unbounded,
    # so a single odd step in training would otherwise push the threshold
    # far above every real fault.
    return score, np.quantile(score[train_mask.values], 0.95) * factor


def regimes(z, train_mask, level):
    """Per step: whether a PELT regime deviates by more than `level`, the
    feature behind it and the regime's median |z|."""
    flag = np.zeros(len(z), dtype=bool)
    feature_at = np.array([""] * len(z), dtype=object)
    level_at = np.zeros(len(z))
    for feature in z.columns:
        values = z[feature].values
        for start, end in pelt_regimes(values, train_mask.values):
            # The median, not the mean: one extreme step inside an otherwise
            # normal regime must not make the whole regime anomalous.
            median = abs(np.median(values[start:end]))
            if median > level:
                hit = median > level_at[start:end]
                idx = np.arange(start, end)[hit]
                flag[idx] = True
                feature_at[idx] = feature
                level_at[idx] = median
    return flag, feature_at, level_at


def score_service(frame, train_mask, scenario="iforest_pelt", z_regime=5.0,
                  z_trigger=3.0, seed=0):
    """Score one service with one scenario. Returns a DataFrame indexed by timestamp."""
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario {scenario!r}, expected one of {SCENARIOS}")
    train = frame[train_mask]
    z = robust_scale(frame, train)
    top = z.abs().idxmax(axis=1).values
    regime = np.zeros(len(z), dtype=bool)
    regime_feature = top
    regime_z = np.zeros(len(z))

    if scenario == "ae":
        score, threshold = ae_scores(z, train_mask, seed)
        point = score > threshold
        anomaly = point
    elif scenario in ("iforest_pelt", "lof_pelt"):
        if scenario == "iforest_pelt":
            score, threshold = iforest_scores(z, train_mask, seed)
        else:
            score, threshold = lof_scores(z, train_mask)
        point = score > threshold
        regime, regime_feature, regime_z = regimes(z, train_mask, z_regime)
        anomaly = point | regime
    else:
        regime, regime_feature, regime_z = regimes(z, train_mask, z_trigger)
        if_score, if_threshold = iforest_scores(z, train_mask, seed)
        lof_score, lof_threshold = lof_scores(z, train_mask)
        point = (if_score > if_threshold) | (lof_score > lof_threshold)
        anomaly = regime & point
        score, threshold = if_score, if_threshold

    return pd.DataFrame({
        "score": score,
        "threshold": threshold,
        "point_anomaly": point,
        "regime_anomaly": regime,
        "anomaly": anomaly,
        "top_feature": np.where(regime, regime_feature, top),
        "regime_z": regime_z,
        "max_z": z.abs().max(axis=1).values,
    }, index=frame.index)


def score_all(features, train_start, train_end, **kwargs):
    """Score every service from train_start on, treating [train_start, train_end) as normal."""
    results = {}
    for service, frame in features.items():
        frame = frame[frame.index >= train_start]
        mask = pd.Series(frame.index < train_end, index=frame.index)
        if mask.sum() < 10:
            continue
        results[service] = score_service(frame, mask, **kwargs)
    return results
