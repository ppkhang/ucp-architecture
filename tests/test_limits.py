"""Gateway limits (addendum R-14): per-minute rate limit, daily intent quota, Redis-down behaviour."""
import time

import pytest
import redis

from tests.conftest import agent
from ucp.common.config import get_settings
from ucp.common.errors import ErrorCode, UCPError
from ucp.modules.gateway import limiter as limiter_mod
from ucp.modules.gateway.limiter import Limiter, limiter

DB15 = "redis://127.0.0.1:6379/15"


def hit(c, aid, auth):
    return c.get(f"/v1/agents/{aid}/permissions", headers=auth)


def intent(c, auth, key):
    return c.post("/v1/intent", json={"method": "create_checkout", "params": {}}, headers={**auth, "Idempotency-Key": key})


def code(r):
    return r.json()["error"]["code"]


@pytest.fixture
def settings(monkeypatch):
    s = get_settings()
    for name in ("rate_limit_per_minute", "daily_intent_quota", "redis_url"):
        monkeypatch.setattr(s, name, getattr(s, name))  # restored on teardown
    yield s
    limiter._client, limiter._down_until = None, 0.0
    limiter._local.clear()


def test_rate_limit_and_isolation(ucp, settings):
    settings.rate_limit_per_minute = 5
    a, _, auth_a = agent(ucp)  # the agent() calls count too: token call has no agent, so only the next calls count
    b, _, auth_b = agent(ucp)
    redis.Redis.from_url(DB15).flushdb()
    assert [hit(ucp, a, auth_a).status_code for _ in range(5)] == [200] * 5
    r = hit(ucp, a, auth_a)
    assert r.status_code == 429 and code(r) == "UCP_RATE_LIMITED"
    retry = r.json()["error"]["details"]["retry_after"]
    assert r.headers["Retry-After"] == str(retry) and 1 <= retry <= 60
    assert hit(ucp, b, auth_b).status_code == 200


def test_window_resets(ucp, settings, monkeypatch):
    settings.rate_limit_per_minute = 2
    a, _, auth = agent(ucp)
    redis.Redis.from_url(DB15).flushdb()
    hit(ucp, a, auth), hit(ucp, a, auth)
    assert hit(ucp, a, auth).status_code == 429
    real = time.time()
    monkeypatch.setattr("ucp.modules.gateway.limiter.time.time", lambda: real + 61)
    assert hit(ucp, a, auth).status_code == 200


def test_count_is_shared_across_instances(ucp, settings):
    settings.rate_limit_per_minute = 3
    one, two = Limiter(), Limiter()
    one.check_rate("shared"), one.check_rate("shared"), two.check_rate("shared")
    with pytest.raises(UCPError) as e:
        two.check_rate("shared")
    assert e.value.code == ErrorCode.RATE_LIMITED


def test_intent_quota(ucp, settings):
    settings.daily_intent_quota = 3
    a, _, auth = agent(ucp)
    for i in range(3):
        assert intent(ucp, auth, f"q-{i}").status_code != 429
    hit(ucp, a, auth)  # a GET does not count toward the quota
    r = intent(ucp, auth, "q-3")
    assert r.status_code == 429 and code(r) == "UCP_QUOTA_EXCEEDED"


def test_redis_down_reads_local_writes_refused_then_recovery(ucp, settings):
    settings.rate_limit_per_minute = 3
    a, _, auth = agent(ucp)
    settings.redis_url = "redis://127.0.0.1:1/0"
    limiter._client, limiter._down_until = None, 0.0
    limiter._local.clear()
    assert [hit(ucp, a, auth).status_code for _ in range(3)] == [200] * 3
    assert hit(ucp, a, auth).status_code == 429
    settings.rate_limit_per_minute = 100_000  # the rate check runs first, so lift it to reach the intent check
    r = intent(ucp, auth, "down-1")
    assert r.status_code == 503 and code(r) == "UCP_PLATFORM_UNAVAILABLE"
    # recovery
    settings.redis_url = DB15
    limiter._down_until = 0.0
    assert intent(ucp, auth, "down-2").status_code != 503


def test_uncounted_requests_leave_no_keys(ucp, settings):
    r = redis.Redis.from_url(DB15)
    assert ucp.post("/v1/auth/token", json={"grant_type": "api_key"}, headers={"X-API-Key": "nope"}).status_code in (401, 403)
    assert hit(ucp, "x", {}).status_code in (401, 403)
    assert r.keys("rl:*") == []
