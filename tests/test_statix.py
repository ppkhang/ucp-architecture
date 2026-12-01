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
