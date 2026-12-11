"""A 401 on an access token UCP thinks is valid: one refresh, one retry, never a loop. The shop is faked over HTTP."""
from urllib.parse import parse_qs

import httpx
import pytest

from tests.conftest import agent, link
from ucp.adapters import get_adapter
from ucp.common.db import connect
from ucp.common.errors import UCPError
from ucp.modules.identity import service as identity


class FakeShop:
    """Answers resource calls 401 unless the bearer token was handed out by its refresh grant."""

    def __init__(self, refresh_alive=True, always_401=False):
        self.refresh_alive, self.always_401 = refresh_alive, always_401
        self.valid, self.grants, self.calls = set(), 0, []
        self.http = httpx.Client(transport=httpx.MockTransport(self.handle))

    def handle(self, request):
        if request.url.path == "/oauth/token":
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            assert form["grant_type"] == "refresh_token"
            self.grants += 1
            if not self.refresh_alive:
                return httpx.Response(400, json={"error": {"code": "INVALID_GRANT"}})
            tok = f"fresh-{self.grants}"
            self.valid.add(tok)
            return httpx.Response(200, json={"access_token": tok, "refresh_token": f"ref-{self.grants}", "expires_in": 3600})
        self.calls.append(request)
        if self.always_401 or request.headers.get("authorization", "").removeprefix("Bearer ") not in self.valid:
            return httpx.Response(401, json={"error": {"code": "UNAUTHORIZED", "message": "x"}})
        return httpx.Response(200, json={"id": "ord_1", "status": "pending_payment"})


def linked(ucp):
    agent_id, _, auth = agent(ucp)
    link(ucp, agent_id, auth)
    return agent_id


def status():
    with connect() as conn:
        return conn.execute("SELECT status FROM identity.user_links").fetchone()["status"]


def still_valid():  # UCP's own clock says the stored access token is fine
    with connect() as conn:
        return conn.execute("SELECT expires_at > now() AS ok FROM identity.platform_tokens").fetchone()["ok"]


def test_early_revocation_refreshes_once_and_retries(ucp):
    agent_id = linked(ucp)
    shop = FakeShop()
    old = identity.get_link(agent_id, "mock", http=shop.http)["access_token"]
    assert still_valid()
    got = get_adapter("mock", shop.http).get_order(old, "ord_1")
    assert got["id"] == "ord_1" and shop.grants == 1 and len(shop.calls) == 2
    assert identity.get_link(agent_id, "mock", http=shop.http)["access_token"] == "fresh-1" != old


def test_dead_refresh_token_expires_the_link(ucp):
    agent_id = linked(ucp)
    shop = FakeShop(refresh_alive=False)
    old = identity.get_link(agent_id, "mock", http=shop.http)["access_token"]
    with pytest.raises(UCPError) as e:
        get_adapter("mock", shop.http).get_order(old, "ord_1")
    assert e.value.code.name == "LINK_EXPIRED" and shop.grants == 1 and status() == "expired"


def test_still_401_after_the_refresh_is_one_grant_and_the_link_stays_active(ucp):
    agent_id = linked(ucp)
    shop = FakeShop(always_401=True)
    old = identity.get_link(agent_id, "mock", http=shop.http)["access_token"]
    with pytest.raises(UCPError) as e:
        get_adapter("mock", shop.http).get_order(old, "ord_1")
    assert e.value.code.name == "LINK_EXPIRED" and shop.grants == 1 and len(shop.calls) == 2 and status() == "active"


def test_second_request_with_the_old_token_does_not_refresh_again(ucp):
    agent_id = linked(ucp)
    shop = FakeShop()
    old = identity.get_link(agent_id, "mock", http=shop.http)["access_token"]
    a = get_adapter("mock", shop.http)
    assert a.get_order(old, "ord_1")["id"] == "ord_1"
    assert a.get_order(old, "ord_1")["id"] == "ord_1"  # a request that was already in flight with the old token
    assert shop.grants == 1


def test_a_token_ucp_never_handed_out_is_link_expired_without_a_refresh(ucp):
    linked(ucp)
    shop = FakeShop()
    with pytest.raises(UCPError) as e:
        get_adapter("mock", shop.http).get_order("never-issued-" + "x" * 30, "ord_1")
    assert e.value.code.name == "LINK_EXPIRED" and shop.grants == 0 and len(shop.calls) == 1


@pytest.mark.parametrize("op", ["place_order", "cancel_order"])
def test_the_retry_repeats_the_idempotency_key(ucp, op):
    agent_id = linked(ucp)
    shop = FakeShop()
    old = identity.get_link(agent_id, "mock", http=shop.http)["access_token"]
    a = get_adapter("mock", shop.http)
    (a.place_order(old, "co_1", "key-123") if op == "place_order" else a.cancel_order(old, "ord_1", "key-123"))
    assert shop.grants == 1
    assert [c.headers["idempotency-key"] for c in shop.calls] == ["key-123", "key-123"]
    assert [c.headers["authorization"] for c in shop.calls] == [f"Bearer {old}", "Bearer fresh-1"]
