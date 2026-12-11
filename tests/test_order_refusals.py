"""The shop refuses an order while UCP places or reconciles it: what is left behind, and what the agent sees."""
import logging

import httpx
import pytest

from tests.test_trade import checkout, code, confirm_order, setup, user_confirms
from ucp import outbox
from ucp.adapters import get_adapter
from ucp.api.main import app
from ucp.common.db import connect
from ucp.common.errors import UCPError
from ucp.modules.identity import service as identity
from ucp.modules.trade import service, workers


def rows(sql, *args):
    with connect() as conn:
        return conn.execute(sql, args).fetchall()


def shop_down(ucp):
    """Every call to the shop's /orders times out (the shop never sees it). Returns the switch."""
    state = {"down": True}
    shop = ucp.shop

    def transport(request):
        if state["down"] and request.url.path.startswith("/orders"):
            raise httpx.ReadTimeout("lost", request=request)
        r = shop.request(request.method, str(request.url), content=request.content, headers=request.headers)
        return httpx.Response(r.status_code, content=r.content, headers={"content-type": "application/json"})

    app.state.platform_http = httpx.Client(transport=httpx.MockTransport(transport))
    return state


def shop_refuses(ucp):
    """Free the shop's hold, so placeOrder answers CHECKOUT_EXPIRED."""
    for c in ucp.shop.app.state.platform.checkouts.values():
        c.status = "released"


def reconciling_order(ucp):
    agent_id, auth = setup(ucp)
    co = checkout(ucp, auth)
    user_confirms(ucp, co["checkout_id"])
    state = shop_down(ucp)
    assert code(confirm_order(ucp, auth, co["checkout_id"], "k")) == "UCP_PLATFORM_UNAVAILABLE"
    [order] = rows("SELECT * FROM trade.orders")
    assert order["reconciling"] is True
    return agent_id, auth, co, order, state


def assert_refusal_trace(agent_id, co, order=None):
    [ck] = rows("SELECT status, failure_code FROM trade.checkouts WHERE id = %s", co["checkout_id"])
    assert (ck["status"], ck["failure_code"]) == ("failed", "UCP_CHECKOUT_EXPIRED")
    [r] = rows("SELECT * FROM trade.order_refusals")
    assert (str(r["checkout_id"]), str(r["agent_id"]), r["platform_id"], r["code"]) == (
        co["checkout_id"], agent_id, "mock", "UCP_CHECKOUT_EXPIRED")
    assert r["idempotency_key"] == f"{agent_id}:k" and r["message"]
    assert not rows("SELECT 1 FROM trade.orders")
    return r


def test_refusal_found_by_the_sync_worker_leaves_a_trace(ucp, caplog):
    agent_id, auth, co, order, state = reconciling_order(ucp)
    state["down"] = False
    shop_refuses(ucp)
    caplog.set_level(logging.INFO)
    assert workers.sync_orders(app.state.platform_http, min_age=0) == 1

    assert not rows("SELECT 1 FROM trade.orders")  # (a)
    r = assert_refusal_trace(agent_id, co)  # (b) and (f)
    assert str(r["order_id"]) == str(order["id"]) and len(rows("SELECT 1 FROM trade.order_refusals")) == 1
    assert ucp.get(f"/v1/orders/{order['id']}", headers=auth).status_code == 404  # (c)
    outbox.relay()
    ev = ucp.get("/v1/events", params={"after": 0}, headers=auth).json()["events"]  # (d)
    [cc] = [e for e in ev if e["event_type"] == "CheckoutCancelled"]
    assert cc["payload"]["checkout_id"] == co["checkout_id"] and cc["payload"]["reason"] == "UCP_CHECKOUT_EXPIRED"
    again = confirm_order(ucp, auth, co["checkout_id"], "k")  # (e)
    assert again.status_code < 500 and code(again) == "UCP_CHECKOUT_EXPIRED"
    assert not rows("SELECT 1 FROM trade.orders") and not ucp.shop.app.state.platform.orders
    msgs = [(x.levelno, x.name, x.getMessage()) for x in caplog.records]  # (g)
    assert any(lv == logging.WARNING and n == "ucp.modules.trade.service" and "refused order" in m for lv, n, m in msgs)
    assert not any("still reconciling" in m for _, _, m in msgs)


def test_refusal_at_the_first_confirm_order(ucp, caplog):
    agent_id, auth = setup(ucp)
    co = checkout(ucp, auth)
    user_confirms(ucp, co["checkout_id"])
    shop_refuses(ucp)
    caplog.set_level(logging.WARNING)
    r = confirm_order(ucp, auth, co["checkout_id"], "k")
    assert (r.status_code, code(r)) == (410, "UCP_CHECKOUT_EXPIRED")  # the agent gets the shop's answer directly
    assert_refusal_trace(agent_id, co)
    assert any("refused order" in x.getMessage() for x in caplog.records)


def test_unresolved_timeout_writes_no_refusal(ucp, caplog):
    _, _, co, _, _ = reconciling_order(ucp)  # shop still down
    caplog.set_level(logging.INFO)
    assert workers.sync_orders(app.state.platform_http, min_age=0) == 0
    assert rows("SELECT reconciling FROM trade.orders")[0]["reconciling"] is True
    assert not rows("SELECT 1 FROM trade.order_refusals")
    assert rows("SELECT status FROM trade.checkouts")[0]["status"] == "open"
    assert any("still reconciling" in x.getMessage() for x in caplog.records)


def test_refusing_the_same_order_twice_keeps_one_row(ucp):
    agent_id, _, co, order, state = reconciling_order(ucp)
    state["down"] = False
    shop_refuses(ucp)
    link = identity.get_link(agent_id, link_id=str(order["link_id"]), http=app.state.platform_http)
    adapter = get_adapter("mock", app.state.platform_http)
    for _ in range(2):  # the second call finds no order row to delete, and must not add a refusal
        with pytest.raises(UCPError) as e:
            service._place(adapter, link["access_token"], order, rows("SELECT platform_checkout_id FROM trade.checkouts")[0]["platform_checkout_id"], True)
        assert e.value.code.value == "UCP_CHECKOUT_EXPIRED"
    assert len(rows("SELECT 1 FROM trade.order_refusals")) == 1
