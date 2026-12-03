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


def test_linking_and_buying_refuse_without_touching_a_shop(ucp, shop):
    agent_id, _, auth = agent(ucp)
    calls = []
    shop(lambda request: calls.append(request) or httpx.Response(500))
    link = ucp.post(f"/v1/agents/{agent_id}/links", json={"platform_id": "statix"}, headers=auth)
    assert (link.status_code, link.json()["error"]["code"]) == (400, "UCP_BAD_REQUEST")
    ship = get(ucp, "/v1/shipping/options", auth, city="HCM")
    assert ship.json()["error"]["code"] in ("UCP_BAD_REQUEST", "UCP_NO_USER_LINK")
    assert calls == []


def test_every_contract_method_exists_and_the_unbuilt_ones_refuse():
    adapter = get_adapter("statix", httpx.Client())
    contract = [n for n, v in vars(base.PlatformAdapter).items() if callable(v) and not n.startswith("_")]
    built = {"capabilities", "search_products", "get_product"}
    assert built < set(contract)
    for name in set(contract) - built:
        with pytest.raises(UCPError, match="not available on statix yet"):
            getattr(adapter, name)()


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
