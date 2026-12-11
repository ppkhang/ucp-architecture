"""Medusa adapter, browse phase: answers shaped like a real Medusa 2.18 (CI never calls Medusa)."""
import json

import httpx
import pytest

from ucp.adapters import get_adapter
from ucp.adapters.medusa.client import MedusaAdapter
from ucp.common.config import get_settings
from ucp.common.errors import ErrorCode, UCPError

PRICE = {"calculated_amount": 250000, "currency_code": "vnd"}
SHIRT = {"id": "prod_1", "title": "Shirt", "description": "Cotton", "variants": [
    {"id": "var_s", "title": "S", "manage_inventory": True, "inventory_quantity": 10, "calculated_price": PRICE},
    {"id": "var_l", "title": "L", "manage_inventory": True, "inventory_quantity": 0, "calculated_price": PRICE},
    {"id": "var_x", "title": "XL", "manage_inventory": True, "inventory_quantity": 5, "calculated_price": None},
]}
NO_PRICE = {"id": "prod_2", "title": "Free gift", "variants": [{"id": "var_g", "calculated_price": None}]}
OPTIONS = [
    {"id": "so_std", "name": "Standard", "amount": 30000, "type": {"description": "Ship in 2-3 days."}},
    {"id": "so_exp", "name": "Express", "amount": 50000, "type": {"description": "Ship in 24 hours."}},
]
seen: list[httpx.Request] = []


def medusa(request: httpx.Request) -> httpx.Response:
    seen.append(request)
    path, method = request.url.path, request.method
    assert request.headers["x-publishable-api-key"] == "pk_test"
    if path == "/store/regions":
        return httpx.Response(200, json={"regions": [{"id": "reg_eu", "currency_code": "eur"},
                                                      {"id": "reg_vn", "currency_code": "vnd"}]})
    if path == "/store/products":
        q = request.url.params["q"]
        return httpx.Response(200, json={"products": [SHIRT, NO_PRICE] if q in ("", "shirt") else []})
    if path == "/store/products/prod_1":
        return httpx.Response(200, json={"product": SHIRT})
    if path == "/store/products/prod_2":
        return httpx.Response(200, json={"product": NO_PRICE})
    if path.startswith("/store/products/"):
        return httpx.Response(404, json={"type": "not_found", "message": "Product was not found"})
    if path == "/store/carts" and method == "POST":
        body = json.loads(request.content)
        if body.get("promo_codes") == ["NOPE"]:
            return httpx.Response(400, json={"type": "invalid_data", "message": "The promotion code NOPE is invalid"})
        if any(i["quantity"] > 10 for i in body.get("items", [])):
            return httpx.Response(400, json={"code": "insufficient_inventory", "type": "not_allowed",
                                             "message": "Some variant does not have the required inventory"})
        return httpx.Response(200, json={"cart": {"id": "cart_1"}})
    if path == "/store/shipping-options":
        return httpx.Response(200, json={"shipping_options": OPTIONS})
    if path == "/store/carts/cart_1/shipping-methods":
        fee = {"so_std": 30000, "so_exp": 50000}[json.loads(request.content)["option_id"]]
        return httpx.Response(200, json={"cart": {
            "items": [{"variant_id": "var_s", "title": "S", "unit_price": 250000, "quantity": 2}],
            "item_subtotal": 500000, "shipping_total": fee, "discount_total": 0, "total": 500000 + fee}})
    return httpx.Response(500, json={"message": "unexpected " + path})


@pytest.fixture
def shop():
    seen.clear()
    return MedusaAdapter(httpx.Client(transport=httpx.MockTransport(medusa)), "http://medusa.test", "pk_test")


def test_search_maps_price_and_stock_and_skips_unpriced(shop):
    found = shop.search_products("shirt")
    assert [p["product_id"] for p in found] == ["prod_1"]  # prod_2 has no price in Vietnam
    p = found[0]
    assert p["platform_id"] == "medusa" and p["selling_price"] == 250000 and p["currency"] == "VND"
    assert p["availability_type"] == "partial" and p["available_qty"] == 10  # S in stock, L sold out
    assert [v["variant_id"] for v in p["variants"]] == ["var_s", "var_l"]  # XL has no price
    assert next(r for r in seen if r.url.path == "/store/products").url.params["region_id"] == "reg_vn"


def test_product_detail_and_missing(shop):
    assert shop.get_product("prod_1")["name"] == "Shirt"
    for bad in ("prod_nope", "..", "a b"):
        with pytest.raises(UCPError) as e:
            shop.get_product(bad)
        assert e.value.code == ErrorCode.NOT_FOUND
    with pytest.raises(UCPError) as e:
        shop.get_product("prod_2")
    assert e.value.code == ErrorCode.PRODUCT_UNAVAILABLE


def test_shipping_options_with_eta(shop):
    assert shop.shipping_options("HCM") == [
        {"method_id": "so_std", "name": "Standard", "fee": 30000, "eta_days": 3},
        {"method_id": "so_exp", "name": "Express", "fee": 50000, "eta_days": 1}]


def test_quote_prices_a_cart_and_defaults_to_the_cheapest_method(shop):
    items = [{"variant_id": "var_s", "qty": 2}]
    q = shop.get_quote("", items, "HCM")
    assert (q["subtotal"], q["shipping_fee"], q["total"], q["shipping_method_id"]) == (500000, 30000, 530000, "so_std")
    assert q["lines"] == [{"variant_id": "var_s", "name": "S", "unit_price": 250000, "quantity": 2, "amount": 500000}]
    assert shop.get_quote("", items, "HCM", "so_exp")["total"] == 550000


@pytest.mark.parametrize("kwargs, qty, code", [
    ({}, 11, ErrorCode.INSUFFICIENT_STOCK),
    ({"promo_code": "NOPE"}, 1, ErrorCode.BAD_REQUEST),
    ({"shipping_method_id": "so_x"}, 1, ErrorCode.BAD_REQUEST),
])
def test_quote_refusals(shop, kwargs, qty, code):
    with pytest.raises(UCPError) as e:
        shop.get_quote("", [{"variant_id": "var_s", "qty": qty}], "HCM", **kwargs)
    assert e.value.code == code


LINES = [{"variant_id": "var_s", "name": "S", "unit_price": 250000, "quantity": 2, "amount": 500000}]
refuse: list = []  # (status, code) the fake shop answers to a cancel, when set
orders: dict[str, dict] = {}  # idempotency key -> (checkout id, order) of the fake /ucp shop


def _err(status, code, message="x"):
    return httpx.Response(status, json={"error": {"code": code, "message": message}})


def ucp_shop(request: httpx.Request) -> httpx.Response:
    seen.append(request)
    path, method = request.url.path, request.method
    token = request.headers.get("authorization")
    if token == "Bearer bad":
        return httpx.Response(401, json={"error": {"code": "UNAUTHORIZED"}})
    if token == "Bearer noaddr" and path == "/ucp/checkouts":
        return _err(403, "NOT_ELIGIBLE", "add a delivery address to your shop account first")
    assert token in ("Bearer tok", "Bearer noaddr")
    if path == "/ucp/checkouts":
        if any(i["quantity"] > 10 for i in json.loads(request.content)["items"]):
            return _err(409, "OUT_OF_STOCK", "Some variant does not have the required inventory")
        return httpx.Response(201, json={
            "id": "cart_1", "status": "open", "lines": LINES, "subtotal": 500000, "shipping_fee": 30000, "discount": 0,
            "total": 530000, "shipping_method_id": "so_std", "hold": {"held": False, "expires_at": None}})
    if path == "/ucp/orders" and method == "POST":
        key, checkout = request.headers["idempotency-key"], json.loads(request.content)["checkout_id"]
        if key in orders:
            if orders[key][0] != checkout:
                return _err(422, "IDEMPOTENCY_CONFLICT")
            return httpx.Response(200, json=orders[key][1])
        orders[key] = (checkout, {
            "id": "order_1", "status": "pending", "paid": False, "payment_failed": False, "lines": LINES,
            "subtotal": 500000, "shipping_fee": 30000, "discount": 0, "total": 530000,
            "created_at": "2026-12-11T00:00:00Z", "idempotency_key": key, "refund_ref": None,
            "payment_url": "http://shop.test/ucp/pay/order_1", "order_url": "http://shop.test/ucp/pay/order_1"})
        return httpx.Response(201, json=orders[key][1])
    found = [o for _, o in orders.values()]
    if path.endswith("/cancel"):
        if refuse:
            return _err(*refuse)
        o = next((o for o in found if o["id"] == path.split("/")[3]), None)
        if o is None:
            return _err(404, "NOT_FOUND")
        o["status"], o["refund_ref"] = "canceled", ("ref_1" if o["paid"] else None)
        return httpx.Response(200, json={"order": o, "refund_ref": o["refund_ref"]})
    if path == "/ucp/orders":
        found = [o for o in found if o["idempotency_key"] == request.url.params["idempotency_key"]]
    elif path.startswith("/ucp/orders/"):
        found = [o for o in found if o["id"] == path.rsplit("/", 1)[1]]
    if found:
        return httpx.Response(200, json=found[0])
    return _err(404, "NOT_FOUND", "no order for this key")


@pytest.fixture
def buyer():
    seen.clear()
    orders.clear()
    refuse.clear()
    return MedusaAdapter(httpx.Client(transport=httpx.MockTransport(ucp_shop)), "http://medusa.test", "pk_test")


def _stored(key="k1", **changes):
    orders[key][1].update(changes)


ITEMS = [{"variant_id": "var_s", "qty": 2}]


def test_capabilities_say_buying_but_no_holds(shop):
    assert shop.capabilities()["buying"] is True and shop.capabilities()["holds"] is False


def test_cancel_unpaid_sends_flag_and_key(buyer):
    buyer.place_order("tok", "cart_1", "k1")
    seen.clear()
    r = buyer.cancel_order("tok", "order_1", "c1", only_if_unpaid=True)
    assert (r["order"]["status"], r["refund_ref"]) == ("cancelled", None)
    req = seen[0]
    assert req.url.params["only_if_unpaid"] == "true" and req.headers["idempotency-key"] == "c1"
    buyer.cancel_order("tok", "order_1", "c2")
    assert "only_if_unpaid" not in seen[1].url.params


def test_cancel_paid_keeps_payment_succeeded_and_returns_refund_ref(buyer):
    buyer.place_order("tok", "cart_1", "k1")
    _stored(paid=True, payment_url=None)
    r = buyer.cancel_order("tok", "order_1", "c1")
    assert (r["order"]["status"], r["order"]["payment_status"], r["refund_ref"]) == ("cancelled", "succeeded", "ref_1")


@pytest.mark.parametrize("status, code, expected", [
    (409, "ORDER_PAID", ErrorCode.CONFIRMATION_REQUIRED),
    (409, "CANNOT_CANCEL", ErrorCode.CANNOT_CANCEL),
    (422, "IDEMPOTENCY_CONFLICT", ErrorCode.IDEMPOTENCY_CONFLICT),
    (404, "NOT_FOUND", ErrorCode.NOT_FOUND),
])
def test_cancel_refusals(buyer, status, code, expected):
    refuse[:] = [status, code]
    with pytest.raises(UCPError) as e:
        buyer.cancel_order("tok", "order_1", "c1")
    assert e.value.code == expected


def test_cancel_bad_id_never_reaches_the_shop(buyer):
    with pytest.raises(UCPError) as e:
        buyer.cancel_order("tok", "../x", "c1")
    assert e.value.code == ErrorCode.NOT_FOUND and not seen


def test_create_checkout_has_no_hold_and_echoes_region_and_promo(buyer):
    c = buyer.create_checkout("tok", ITEMS, "HCM", promo_code="SALE")
    assert (c["id"], c["total"], c["region"], c["promo_code"], c["hold"]["held"]) == ("cart_1", 530000, "HCM", "SALE", False)


def test_create_checkout_refusals(buyer):
    with pytest.raises(UCPError) as e:
        buyer.create_checkout("tok", [{"variant_id": "var_s", "qty": 11}], "HCM")
    assert e.value.code == ErrorCode.INSUFFICIENT_STOCK
    with pytest.raises(UCPError) as e:
        buyer.create_checkout("noaddr", ITEMS, "HCM")
    assert e.value.code == ErrorCode.FORBIDDEN


def test_place_order_is_pending_payment(buyer):
    o = buyer.place_order("tok", "cart_1", "k1")
    assert (o["status"], o["payment_status"], o["payment_url"]) == ("pending_payment", "pending", "http://shop.test/ucp/pay/order_1")


def test_same_key_replays_and_other_checkout_conflicts(buyer):
    first = buyer.place_order("tok", "cart_1", "k1")
    assert buyer.place_order("tok", "cart_1", "k1")["id"] == first["id"] and len(orders) == 1
    with pytest.raises(UCPError) as e:
        buyer.place_order("tok", "cart_2", "k1")
    assert e.value.code == ErrorCode.IDEMPOTENCY_CONFLICT


def test_get_order_by_key(buyer):
    buyer.place_order("tok", "cart_1", "k1")
    assert buyer.get_order_by_key("tok", "k1")["id"] == "order_1"
    assert buyer.get_order_by_key("tok", "nope") is None


def test_get_order_maps_medusa_states(buyer):
    buyer.place_order("tok", "cart_1", "k1")
    _stored(payment_failed=True)
    o = buyer.get_order("tok", "order_1")
    assert (o["status"], o["payment_status"]) == ("pending_payment", "failed")
    _stored(payment_failed=False, paid=True, payment_url=None)
    o = buyer.get_order("tok", "order_1")
    assert (o["status"], o["payment_status"], o["payment_url"]) == ("placed", "succeeded", None)
    _stored(paid=False, status="canceled")
    assert buyer.get_order("tok", "order_1")["status"] == "cancelled"


def test_get_order_refusals(buyer):
    with pytest.raises(UCPError) as e:
        buyer.get_order("bad", "order_1")
    assert e.value.code == ErrorCode.LINK_EXPIRED
    seen.clear()
    with pytest.raises(UCPError) as e:
        buyer.get_order("tok", "../x")
    assert e.value.code == ErrorCode.NOT_FOUND and not seen


def test_holds_are_not_a_thing_at_medusa(buyer):
    assert buyer.release_hold("tok", "cart_1") is None and not seen
    with pytest.raises(UCPError) as e:
        buyer.renew_hold("tok", "cart_1")
    assert e.value.code == ErrorCode.BAD_REQUEST


def test_medusa_is_off_without_a_publishable_key(monkeypatch):
    monkeypatch.setenv("MEDUSA_PUBLISHABLE_KEY", "")
    get_settings.cache_clear()
    try:
        with pytest.raises(UCPError) as e:
            get_adapter("medusa", httpx.Client())
        assert e.value.code == ErrorCode.PLATFORM_UNAVAILABLE
        monkeypatch.setenv("MEDUSA_PUBLISHABLE_KEY", "pk_x")
        get_settings.cache_clear()
        assert get_adapter("medusa", httpx.Client()).platform_id == "medusa"
    finally:
        get_settings.cache_clear()


# -- linking: Medusa's OAuth routes are tested live (see PROGRESS.md); here Medusa is faked over HTTP --

def test_linking_medusa_is_off_until_a_secret_is_set(ucp):
    from tests.conftest import agent
    agent_id, _, auth = agent(ucp)
    r = ucp.post(f"/v1/agents/{agent_id}/links", json={"platform_id": "medusa"}, headers=auth)
    assert (r.status_code, r.json()["error"]["code"]) == (400, "UCP_BAD_REQUEST")


def test_linking_medusa_sends_the_user_to_medusa_and_stores_the_customer(ucp, monkeypatch):
    from urllib.parse import parse_qs, urlparse

    from tests.conftest import agent
    from ucp.api.main import app
    from ucp.common.db import connect

    monkeypatch.setattr(get_settings(), "medusa_client_secret", "shared-secret")
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.path == "/oauth/token":
            return httpx.Response(200, json={"access_token": "a" * 43, "refresh_token": "r" * 43, "expires_in": 3600})
        if request.url.path == "/ucp/me":
            assert request.headers["authorization"] == "Bearer " + "a" * 43
            return httpx.Response(200, json={"id": "cus_1", "name": "Khang Test"})
        return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "no"}})

    monkeypatch.setattr(app.state, "platform_http", httpx.Client(transport=httpx.MockTransport(handler)), raising=False)
    agent_id, _, auth = agent(ucp)
    r = ucp.post(f"/v1/agents/{agent_id}/links", json={"platform_id": "medusa"}, headers=auth)
    assert r.status_code == 201
    url = urlparse(r.json()["auth_url"])
    q = parse_qs(url.query)
    assert (url.netloc, url.path, q["client_id"]) == ("localhost:9100", "/oauth/authorize", ["ucp"])
    assert ucp.get("/oauth/callback", params={"code": "c" * 20, "state": q["state"][0]}).status_code == 200
    assert next(c for c in seen if c.url.path == "/oauth/token").url.port == 9100
    with connect() as conn:
        row = conn.execute("SELECT platform_id, platform_user, status FROM identity.user_links").fetchone()
    assert (row["platform_id"], row["platform_user"], row["status"]) == ("medusa", "cus_1", "active")


# -- webhooks --

def _signed(secret, body, prefix="x-medusa-"):
    import hashlib, hmac, time
    ts = str(int(time.time()))
    sig = "sha256=" + hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    return {prefix + "timestamp": ts, prefix + "signature": sig, prefix + "event-id": "evt_" + sig[-8:]}


def test_medusa_webhooks_are_checked_with_their_own_header_prefix_and_secret(ucp, monkeypatch):
    monkeypatch.setattr(get_settings(), "medusa_webhook_secret", "whsec")
    body = b'{"id":"evt_1","type":"order.paid","data":{"order_id":"order_none","status":"placed"}}'
    assert ucp.post("/v1/platform-events/medusa", content=body, headers=_signed("whsec", body)).status_code == 202
    for headers in (_signed("other", body), _signed("whsec", body, prefix="x-mock-")):
        r = ucp.post("/v1/platform-events/medusa", content=body, headers=headers)
        assert (r.status_code, r.json()["error"]["code"]) == (401, "UCP_UNAUTHORIZED")


def test_medusa_webhooks_are_refused_while_no_secret_is_set(ucp, monkeypatch):
    monkeypatch.setattr(get_settings(), "medusa_webhook_secret", "")
    body = b"{}"
    r = ucp.post("/v1/platform-events/medusa", content=body, headers=_signed("", body))
    assert (r.status_code, r.json()["error"]["code"]) == (404, "UCP_NOT_FOUND")


def test_medusa_paid_and_cancelled_events_move_the_order(ucp, monkeypatch):
    import uuid
    from ucp.common.db import connect
    monkeypatch.setattr(get_settings(), "medusa_webhook_secret", "whsec")
    cid, oid, agent = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with connect() as conn:  # rows made directly: a full medusa checkout is not needed to test the webhook
        conn.execute("INSERT INTO trade.checkouts (id, agent_id, link_id, platform_id, platform_user, platform_checkout_id, items, region,"
                     " proposal, proposal_hash, expires_at) VALUES (%s, %s, %s, 'medusa', 'cus_1', 'cart_1', '[]', 'vn', '{}', 'h',"
                     " now() + interval '1 hour')", (cid, agent, uuid.uuid4()))
        conn.execute("INSERT INTO trade.orders (id, checkout_id, agent_id, platform_id, link_id, idempotency_key, platform_order_id)"
                     " VALUES (%s, %s, %s, 'medusa', %s, 'k', 'order_1')", (oid, cid, agent, uuid.uuid4()))

    def send(event_id, etype, data):
        body = json.dumps({"id": event_id, "type": etype, "data": {"order_id": "order_1", **data}}).encode()
        h = _signed("whsec", body)
        h["x-medusa-event-id"] = event_id
        assert ucp.post("/v1/platform-events/medusa", content=body, headers=h).status_code == 202

    def row():
        with connect() as conn:
            return conn.execute("SELECT status, payment_status, refund_ref FROM trade.orders WHERE id = %s", (oid,)).fetchone()

    send("e1", "order.paid", {})
    assert (row()["status"], row()["payment_status"]) == ("placed", "succeeded")
    send("e2", "order.cancelled", {"status": "cancelled", "refund_ref": "ref_1"})
    assert (row()["status"], row()["refund_ref"]) == ("cancelled", "ref_1")
