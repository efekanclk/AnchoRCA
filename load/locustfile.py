"""DeathStarBench Social Network load generator.

Mirrors DSB's wrk2 mixed workload (wrk2/scripts/social-network/mixed-workload.lua):
60% read home timeline, 30% read user timeline, 10% compose post.

Each Locust user sends one request per second (constant_throughput), so the
number of users equals the target request rate. This keeps the load level
fixed and repeatable across experiments.

Usage (from the repo root):

    locust -f load/locustfile.py --host http://localhost:8080 \
        --headless -u 50 -r 10 -t 10m --csv data/load/baseline

Environment variables:
    DSB_NUM_USERS   number of users in the social graph (default 962, socfb-Reed98)
"""

import os
import random
import string

from locust import FastHttpUser, constant_throughput, task

NUM_USERS = int(os.getenv("DSB_NUM_USERS", "962"))
CHARSET = string.ascii_letters + string.digits


def random_string(length: int) -> str:
    return "".join(random.choices(CHARSET, k=length))


def random_digits(length: int) -> str:
    return "".join(random.choices(string.digits, k=length))


def random_user_id() -> int:
    # init_social_graph.py registers users with ids 0 .. NUM_USERS - 1
    return random.randint(0, NUM_USERS - 1)


class SocialNetworkUser(FastHttpUser):
    wait_time = constant_throughput(1)

    @task(6)
    def read_home_timeline(self):
        start = random.randint(0, 100)
        self.client.get(
            "/wrk2-api/home-timeline/read",
            params={"user_id": random_user_id(), "start": start, "stop": start + 10},
            name="read_home_timeline",
        )

    @task(3)
    def read_user_timeline(self):
        start = random.randint(0, 100)
        self.client.get(
            "/wrk2-api/user-timeline/read",
            params={"user_id": random_user_id(), "start": start, "stop": start + 10},
            name="read_user_timeline",
        )

    @task(1)
    def compose_post(self):
        user_id = random_user_id()

        text = random_string(256)
        for _ in range(random.randint(0, 5)):
            text += f" @username_{random_user_id()}"
        for _ in range(random.randint(0, 5)):
            text += f" http://{random_string(64)}"

        num_media = random.randint(1, 5)
        media_ids = ",".join(f'"{random_digits(18)}"' for _ in range(num_media))
        media_types = ",".join('"png"' for _ in range(num_media))

        self.client.post(
            "/wrk2-api/post/compose",
            data={
                "username": f"username_{user_id}",
                "user_id": user_id,
                "text": text,
                "media_ids": f"[{media_ids}]",
                "media_types": f"[{media_types}]",
                "post_type": 0,
            },
            name="compose_post",
        )
