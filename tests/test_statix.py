"""STATIX adapter, browsing only. The shop is faked at the HTTP layer; its side is tested in the STATIX repo."""
import httpx
import pytest

from ucp.adapters import base, get_adapter, statix_client
from ucp.common.errors import UCPError
from tests.conftest import agent  # noqa: F401  (ucp is a fixture from conftest)

SPEAKER = {"id": "static-one", "name": "Static One", "description": "Desk speaker. Drop 001: not open yet.",
           "variants": [{"id": "ed-1", "name": "Clear", "price": 5_190_000, "available": 500, "in_stock": True}]}


@pytest.fixture
def shop(monkeypatch):
    def use(handler):
        monkeypatch.setattr(statix_client, "HTTP", httpx.Client(transport=httpx.MockTransport(handler)))
    return use


def store(request):
    if request.url.path == "/api/shop/products":
        return httpx.Response(200, json={"items": [SPEAKER] if request.url.params["q"] in ("", "speaker") else []})
    if request.url.path == "/api/shop/products/static-one":
        return httpx.Response(200, json=SPEAKER)
    return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "product not found"}})


def get(c, path, auth, **params):
    return c.get(path, params={"platform_id": "statix", **params}, headers=auth)


def test_search_and_detail(ucp, shop):
    _, _, auth = agent(ucp)
    shop(store)
    found = get(ucp, "/v1/products", auth, q="speaker").json()["products"]
    assert [(p["product_id"], p["platform_id"], p["selling_price"]) for p in found] == [("static-one", "statix", 5_190_000)]
    p = get(ucp, "/v1/products/static-one", auth).json()
    assert p["description"].endswith("not open yet.")
    assert p["variants"] == [{"variant_id": "ed-1", "name": "Clear", "selling_price": 5_190_000, "available_qty": 500}]
    assert get(ucp, "/v1/products/nope", auth).json()["error"]["code"] == "UCP_NOT_FOUND"


def test_a_wrong_address_or_a_dead_shop_is_unavailable_not_missing(ucp, shop):
    _, _, auth = agent(ucp)

    def down(request):
        raise httpx.ConnectError("down", request=request)

    for broken in (lambda _: httpx.Response(404, text="<html>404</html>"), lambda _: httpx.Response(500), down):
        shop(broken)
        r = get(ucp, "/v1/products/static-one", auth)
        assert (r.status_code, r.json()["error"]["code"]) == (503, "UCP_PLATFORM_UNAVAILABLE")


def test_linking_refuses_without_touching_a_shop_while_no_secret_is_set(ucp, shop, monkeypatch):
    from ucp.common.config import get_settings
    monkeypatch.setattr(get_settings(), "statix_client_secret", "")  # a local .env may set it
    agent_id, _, auth = agent(ucp)
    calls = []
    shop(lambda request: calls.append(request) or httpx.Response(500))
    link = ucp.post(f"/v1/agents/{agent_id}/links", json={"platform_id": "statix"}, headers=auth)
    assert (link.status_code, link.json()["error"]["code"]) == (400, "UCP_BAD_REQUEST")
    assert calls == []


def test_every_contract_method_exists():
    adapter = get_adapter("statix", httpx.Client())
    contract = [n for n, v in vars(base.PlatformAdapter).items() if callable(v) and not n.startswith("_")]
    for name in contract:
        assert callable(getattr(adapter, name))


def adapter_for(handler):
    return statix_client.StatixAdapter(httpx.Client(transport=httpx.MockTransport(handler)), "http://shop.test")


def test_checkout_calls_carry_the_buyers_token_and_the_mock_shops_shapes():
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path, request.headers.get("authorization")))
        if request.url.path == "/api/shop/checkouts":
            return httpx.Response(201, json={"id": "co-1", "status": "open", "lines": [], "hold": {"held": True, "expires_at": "x"}})
        if request.url.path == "/api/shop/shipping/options":
            return httpx.Response(200, json={"items": [{"id": "standard", "name": "Standard", "fee": 30000, "eta_days": 3}]})
        return httpx.Response(200, json={"id": "co-1", "status": "released"})

    a = adapter_for(handler)
    items = [{"variant_id": "ed-1", "qty": 1}]
    assert a.create_checkout("tok", items, "HCM")["id"] == "co-1"
    a.renew_hold("tok", "co-1")
    a.release_hold("tok", "co-1")
    assert a.shipping_options("HCM") == [{"method_id": "standard", "name": "Standard", "fee": 30000, "eta_days": 3}]
    assert seen[:3] == [("POST", "/api/shop/checkouts", "Bearer tok"), ("POST", "/api/shop/checkouts/co-1/renew", "Bearer tok"),
                        ("POST", "/api/shop/checkouts/co-1/release", "Bearer tok")]


@pytest.mark.parametrize("shop_code,status,ucp_code", [
    ("OUT_OF_STOCK", 409, "UCP_INSUFFICIENT_STOCK"), ("CAP_REACHED", 409, "UCP_MAX_PER_USER"),
    ("NOT_OPEN", 409, "UCP_PRODUCT_UNAVAILABLE"), ("NOT_ELIGIBLE", 403, "UCP_FORBIDDEN"),
    ("CHECKOUT_EXPIRED", 409, "UCP_CHECKOUT_EXPIRED"), ("SOMETHING_NEW", 500, "UCP_PLATFORM_UNAVAILABLE"),
])
def test_statix_refusals_map_to_ucp_codes(shop_code, status, ucp_code):
    a = adapter_for(lambda r: httpx.Response(status, json={"error": {"code": shop_code, "message": "what to do"}}))
    with pytest.raises(UCPError) as e:
        a.create_checkout("tok", [{"variant_id": "ed-1", "qty": 1}], "HCM")
    assert e.value.code.value == ucp_code
    if shop_code == "NOT_ELIGIBLE":
        assert "what to do" in str(e.value)  # STATIX's own words reach the buyer


def test_a_refused_token_means_link_again():
    a = adapter_for(lambda r: httpx.Response(401, json={"error": {"code": "UNAUTHORIZED", "message": "x"}}))
    with pytest.raises(UCPError) as e:
        a.create_checkout("tok", [{"variant_id": "ed-1", "qty": 1}], "HCM")
    assert e.value.code.value == "UCP_LINK_EXPIRED"


# -- signing in to STATIX (slice A). STATIX's OAuth side is tested in the STATIX repo; here it is faked over HTTP. --

@pytest.fixture
def signin(monkeypatch):
    """STATIX linking switched on, with a fake STATIX that records what UCP sends it."""
    from urllib.parse import parse_qs

    from ucp.api.main import app
    from ucp.common.config import get_settings

    monkeypatch.setattr(get_settings(), "statix_client_secret", "shared-secret")
    seen, state = [], {"refresh": "dead"}

    def handler(request):
        seen.append(request)
        if request.url.path == "/oauth/token":
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            if form["client_secret"] != "shared-secret":
                return httpx.Response(401, json={"error": {"code": "INVALID_CLIENT"}})
            if form["grant_type"] == "refresh_token" and state["refresh"] == "dead":
                return httpx.Response(400, json={"error": {"code": "INVALID_GRANT"}})
            body = {"access_token": "a" * 43, "token_type": "Bearer", "expires_in": 3600}
            return httpx.Response(200, json=body if form["client_id"] == "ucp-confirm" else {**body, "refresh_token": "r" * 43})
        if request.url.path == "/api/shop/me":
            assert request.headers["authorization"] == "Bearer " + "a" * 43
            return httpx.Response(200, json={"id": "acct-1", "name": "khang"})
        return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "no"}})

    monkeypatch.setattr(app.state, "platform_http", httpx.Client(transport=httpx.MockTransport(handler), base_url="http://localhost:3000"), raising=False)
    return seen


def test_linking_statix_sends_the_user_to_statix_and_stores_the_account(ucp, signin):
    from urllib.parse import parse_qs, urlparse

    agent_id, _, auth = agent(ucp)
    r = ucp.post(f"/v1/agents/{agent_id}/links", json={"platform_id": "statix"}, headers=auth)
    assert r.status_code == 201
    url = urlparse(r.json()["auth_url"])
    q = parse_qs(url.query)
    assert (url.netloc, url.path, q["client_id"]) == ("localhost:3000", "/oauth/authorize", ["ucp"])
    cb = ucp.get("/oauth/callback", params={"code": "c" * 20, "state": q["state"][0]})
    assert cb.status_code == 200
    token_call = next(c for c in signin if c.url.path == "/oauth/token")
    assert b"client_id=ucp" in token_call.content
    from ucp.common.db import connect
    with connect() as conn:
        row = conn.execute("SELECT platform_id, platform_user, status FROM identity.user_links").fetchone()
    assert (row["platform_id"], row["platform_user"], row["status"]) == ("statix", "acct-1", "active")


def test_dead_statix_refresh_token_expires_the_link(ucp, signin):
    from urllib.parse import parse_qs, urlparse

    from ucp.common.db import connect
    from ucp.modules.identity import service as identity

    agent_id, _, auth = agent(ucp)
    r = ucp.post(f"/v1/agents/{agent_id}/links", json={"platform_id": "statix"}, headers=auth)
    state = parse_qs(urlparse(r.json()["auth_url"]).query)["state"][0]
    ucp.get("/oauth/callback", params={"code": "c" * 20, "state": state})
    with connect() as conn:
        conn.execute("UPDATE identity.platform_tokens SET expires_at = now() - interval '1 minute'")
    from ucp.api.main import app
    with pytest.raises(UCPError) as dead:
        identity.get_link(agent_id, "statix", http=app.state.platform_http)
    assert dead.value.code.name == "LINK_EXPIRED"
    grants = [c.content for c in signin if c.url.path == "/oauth/token"]
    assert b"grant_type=refresh_token" in grants[-1]  # went to STATIX, not to the mock shop
    with connect() as conn:
        assert conn.execute("SELECT status FROM identity.user_links").fetchone()["status"] == "expired"


def test_confirmation_page_signs_in_with_the_statix_confirm_client(signin):
    from urllib.parse import parse_qs, urlparse

    from ucp.api.main import app
    from ucp.modules.identity import service as identity
    from ucp.modules.trade import service as trade

    q = parse_qs(urlparse(trade._login_url("statix")).query)
    assert q["client_id"] == ["ucp-confirm"]
    user, tokens = identity.platform_login("c" * 20, app.state.platform_http, "statix", confirm=True)
    assert user == "acct-1" and "refresh_token" not in tokens  # sign-in only: STATIX gives no refresh token to this client


# -- orders and webhooks (slice C) --

def test_orders_go_to_statix_with_the_buyers_token_and_the_key():
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path, request.headers.get("authorization"), request.headers.get("idempotency-key"), dict(request.url.params)))
        if request.url.params.get("idempotency_key") == "nope":
            return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "no order for this key"}})
        return httpx.Response(200, json={"id": "ST-ABC", "status": "pending_payment"})

    a = adapter_for(handler)
    assert a.place_order("tok", "co-1", "agent:key")["id"] == "ST-ABC"
    assert a.get_order("tok", "ST-ABC")["status"] == "pending_payment"
    assert a.get_order_by_key("tok", "agent:key")["id"] == "ST-ABC"
    assert a.get_order_by_key("tok", "nope") is None
    assert seen[0] == ("POST", "/api/shop/orders", "Bearer tok", "agent:key", {})
    assert seen[1][1] == "/api/shop/orders/ST-ABC"
    assert seen[2][4] == {"idempotency_key": "agent:key"}


def signed(secret, body, ts=None):
    import hashlib, hmac, time
    ts = str(int(time.time()) if ts is None else ts)
    sig = "sha256=" + hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    return {"x-statix-timestamp": ts, "x-statix-signature": sig, "x-statix-event-id": "evt_1"}


def test_the_signature_formula_matches_the_one_statix_tests_against():
    import hashlib, hmac
    # the same vector as src/lib/ucp-events.test.ts in the STATIX repo
    assert "sha256=" + hmac.new(b"whsec", b"1700000000." + b'{"a":1}', hashlib.sha256).hexdigest() == \
        "sha256=8ad37ba156048ae0e0a5533c75cdf26fee88b07f93cb57ee4c80adb053012032"


def test_statix_webhooks_are_checked_with_their_own_header_prefix_and_secret(ucp, monkeypatch):
    from ucp.common.config import get_settings
    monkeypatch.setattr(get_settings(), "statix_webhook_secret", "whsec")
    body = b'{"id":"evt_1","type":"order.paid","data":{"order_id":"ST-NONE","status":"placed"}}'
    ok = ucp.post("/v1/platform-events/statix", content=body, headers=signed("whsec", body))
    assert ok.status_code == 202  # no such order yet: accepted, and the sync worker catches up
    bad = ucp.post("/v1/platform-events/statix", content=body, headers=signed("other", body))
    assert (bad.status_code, bad.json()["error"]["code"]) == (401, "UCP_UNAUTHORIZED")
    stale = ucp.post("/v1/platform-events/statix", content=body, headers=signed("whsec", body, ts=1_700_000_000))
    assert (stale.status_code, stale.json()["error"]["code"]) == (401, "UCP_UNAUTHORIZED")
    mock_style = {k.replace("x-statix-", "x-mock-"): v for k, v in signed("whsec", body).items()}
    assert ucp.post("/v1/platform-events/statix", content=body, headers=mock_style).status_code == 401


def test_statix_webhooks_are_refused_while_no_secret_is_set(ucp, monkeypatch):
    from ucp.common.config import get_settings
    monkeypatch.setattr(get_settings(), "statix_webhook_secret", "")
    body = b"{}"
    r = ucp.post("/v1/platform-events/statix", content=body, headers=signed("", body))
    assert (r.status_code, r.json()["error"]["code"]) == (404, "UCP_NOT_FOUND")


def test_cancel_forwards_the_key_and_the_unpaid_only_flag_and_maps_order_paid():
    seen = []

    def handler(request):
        seen.append((request.url.path, request.headers.get("idempotency-key"), dict(request.url.params)))
        if request.url.params.get("only_if_unpaid"):
            return httpx.Response(409, json={"error": {"code": "ORDER_PAID", "message": "the user has to agree"}})
        return httpx.Response(200, json={"order": {"id": "ST-ABC", "status": "cancelled"}, "refund_ref": "rf-1"})

    a = adapter_for(handler)
    assert a.cancel_order("tok", "ST-ABC", "k1")["refund_ref"] == "rf-1"
    with pytest.raises(UCPError) as e:
        a.cancel_order("tok", "ST-ABC", "k2", only_if_unpaid=True)
    assert e.value.code.value == "UCP_CONFIRMATION_REQUIRED"
    assert seen == [("/api/shop/orders/ST-ABC/cancel", "k1", {}), ("/api/shop/orders/ST-ABC/cancel", "k2", {"only_if_unpaid": "true"})]
