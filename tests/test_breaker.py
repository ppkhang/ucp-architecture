"""The circuit breaker: after a run of failures a shop is skipped for a while, then tested with one request."""
import httpx
import pytest

from ucp.adapters import breaker as b
from ucp.adapters.mock.client import MockPlatformAdapter
from ucp.adapters.statix.client import StatixAdapter
from ucp.common.errors import UCPError


def adapter(handler, cls=StatixAdapter):
    return cls(httpx.Client(transport=httpx.MockTransport(handler)), "http://shop.test")


def test_it_fails_fast_after_a_run_of_failures_then_tests_the_shop(monkeypatch):
    calls, up = [], {"ok": False}
    clock = {"now": 1000.0}
    monkeypatch.setattr(b.time, "monotonic", lambda: clock["now"])

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"items": []}) if up["ok"] else httpx.Response(503)

    a = adapter(handler)
    for _ in range(b.THRESHOLD):
        with pytest.raises(UCPError):
            a.search_products("x")
    assert len(calls) == b.THRESHOLD
    with pytest.raises(UCPError, match="not answering"):
        a.search_products("x")
    assert len(calls) == b.THRESHOLD  # failed fast: the shop was not called
    clock["now"] += b.COOLDOWN_SECONDS + 1
    up["ok"] = True
    assert a.search_products("x") == []  # one test request went through, and it closed the breaker
    assert a.search_products("x") == []
    assert len(calls) == b.THRESHOLD + 2


def test_a_failed_test_request_keeps_it_open(monkeypatch):
    clock = {"now": 1000.0}
    monkeypatch.setattr(b.time, "monotonic", lambda: clock["now"])
    calls = []
    a = adapter(lambda r: calls.append(r) or httpx.Response(500))
    for _ in range(b.THRESHOLD):
        with pytest.raises(UCPError):
            a.search_products("x")
    clock["now"] += b.COOLDOWN_SECONDS + 1
    with pytest.raises(UCPError):
        a.search_products("x")  # the test request, which fails
    n = len(calls)
    with pytest.raises(UCPError, match="not answering"):
        a.search_products("x")
    assert len(calls) == n


def test_a_refusal_from_the_shop_is_not_a_failure():
    calls = []
    a = adapter(lambda r: calls.append(r) or httpx.Response(409, json={"error": {"code": "CAP_REACHED", "message": "m"}}))
    for _ in range(b.THRESHOLD * 2):
        with pytest.raises(UCPError) as e:
            a.create_checkout("tok", [{"variant_id": "v", "qty": 1}], "HCM")
        assert e.value.code.value == "UCP_MAX_PER_USER"
    assert len(calls) == b.THRESHOLD * 2


def test_each_platform_has_its_own_breaker():
    down = adapter(lambda r: httpx.Response(500))
    for _ in range(b.THRESHOLD):
        with pytest.raises(UCPError):
            down.search_products("x")
    fine = adapter(lambda r: httpx.Response(200, json={"items": []}), cls=MockPlatformAdapter)
    assert fine.search_products("x") == []  # the mock shop is unaffected by STATIX being down
    assert b.breaker_for("statix").failures >= b.THRESHOLD and b.breaker_for("mock").failures == 0
