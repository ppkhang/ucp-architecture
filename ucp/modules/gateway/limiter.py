"""Gateway limits: UCP_RATE_LIMITED (per minute) and UCP_QUOTA_EXCEEDED (intents per day), per agent.

Counters live in Redis so every UCP instance shares them. When Redis is down, reads fall back to a counter in this
process and `POST /v1/intent` is refused (addendum R-14, AGENTS.md section 9): writes cost money, so they are not
allowed through without a shared count.
"""
import threading
import time

import redis

from ucp.common.config import get_settings
from ucp.common.errors import ErrorCode, UCPError

MINUTE, DAY = 60, 86400
DOWN_FOR = 5.0  # after a Redis error, skip Redis this long instead of waiting on a timeout for every request


class Limiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._local: dict[str, tuple[int, int]] = {}  # key -> (window, count); this process only
        self._client: tuple[str, redis.Redis] | None = None
        self._down_until = 0.0

    def _redis(self) -> redis.Redis | None:
        if time.monotonic() < self._down_until:
            return None
        url = get_settings().redis_url
        if self._client is None or self._client[0] != url:  # read at call time, so tests can change it
            self._client = (url, redis.Redis.from_url(url, socket_connect_timeout=0.2, socket_timeout=0.2))
        return self._client[1]

    def _count(self, key: str, window: int) -> tuple[int, bool]:
        """Counts this call in its window. Returns (count so far, whether Redis kept it)."""
        bucket = int(time.time() // window)
        r = self._redis()
        if r is not None:
            try:
                pipe = r.pipeline()
                pipe.incr(f"{key}:{bucket}")
                pipe.expire(f"{key}:{bucket}", window * 2)
                return int(pipe.execute()[0]), True
            except redis.RedisError:
                self._down_until = time.monotonic() + DOWN_FOR
        with self._lock:
            start, count = self._local.get(key, (bucket, 0))
            count = count + 1 if start == bucket else 1
            # shortcut: one entry per agent and window kind stays in memory for the life of the process; fine for the
            # number of agents UCP will see, prune when it is not
            self._local[key] = (bucket, count)
            return count, False

    def check_rate(self, agent_id: str) -> None:
        """Every authenticated call. Redis if it is up, else this process's own count."""
        limit = get_settings().rate_limit_per_minute
        count, _ = self._count(f"rl:{agent_id}", MINUTE)
        if count > limit:
            retry = MINUTE - int(time.time()) % MINUTE
            raise UCPError(ErrorCode.RATE_LIMITED, f"more than {limit} requests a minute", {"retry_after": retry})

    def check_intent(self, agent_id: str) -> None:
        """Every `POST /v1/intent`. Needs Redis: with no shared count, a write is refused (503), not let through."""
        count, shared = self._count(f"qd:{agent_id}", DAY)
        if not shared:
            raise UCPError(ErrorCode.PLATFORM_UNAVAILABLE, "UCP cannot count requests right now, try again in a moment",
                           {"retry_after": int(DOWN_FOR)})
        limit = get_settings().daily_intent_quota
        if count > limit:
            raise UCPError(ErrorCode.QUOTA_EXCEEDED, f"more than {limit} intents a day",
                           {"retry_after": DAY - int(time.time()) % DAY})


limiter = Limiter()
