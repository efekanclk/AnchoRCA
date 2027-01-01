"""Stage 1 scoring: per-service Isolation Forest with PELT regime check.

Every service is scored against its own normal behaviour, learned from a
training window at the start of the run:

1. Each feature is scaled with the training median and MAD (robust z-score).
2. An Isolation Forest trained on the training window gives a point anomaly
   score for every step. A step is a point anomaly when its score is above
   the highest score seen in training plus a margin. It catches unusual
   combinations of features.
3. PELT splits each feature's z-score series into regimes. A regime whose
   median deviates by more than `z_regime` from the training median is a
   regime anomaly. It catches a sustained shift in a single feature, which
   the forest dilutes when only one of many features moves.

A step is anomalous when either check fires. Short spikes are left to the
persistence filter.

This first version replays a recorded run. PELT runs on the whole series,
an online version will run it on a sliding window.
"""

import numpy as np
import pandas as pd
import ruptures as rpt
from sklearn.ensemble import IsolationForest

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


def score_service(frame, train_mask, margin=0.05, z_regime=5.0, seed=0):
    """Score one service. Returns a DataFrame indexed by timestamp."""
    train = frame[train_mask]
    z = robust_scale(frame, train)
    forest = IsolationForest(n_estimators=200, random_state=seed)
    forest.fit(z[train_mask].values)
    score = -forest.score_samples(z.values)
    threshold = score[train_mask.values].max() + margin
    point = score > threshold

    regime = np.zeros(len(z), dtype=bool)
    regime_feature = np.array([""] * len(z), dtype=object)
    regime_z = np.zeros(len(z))
    for feature in z.columns:
        values = z[feature].values
        for start, end in pelt_regimes(values, train_mask.values):
            # The median, not the mean: one extreme step inside an otherwise
            # normal regime must not make the whole regime anomalous.
            level = abs(np.median(values[start:end]))
            if level > z_regime:
                hit = level > regime_z[start:end]
                idx = np.arange(start, end)[hit]
                regime[idx] = True
                regime_feature[idx] = feature
                regime_z[idx] = level

    top = z.abs().idxmax(axis=1).values
    return pd.DataFrame({
        "score": score,
        "threshold": threshold,
        "point_anomaly": point,
        "regime_anomaly": regime,
        "anomaly": point | regime,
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
