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


def test_buying_is_refused_for_now_and_capabilities_say_so(shop):
    assert shop.capabilities()["buying"] is False and shop.capabilities()["holds"] is False
    for call in (lambda: shop.create_checkout("t", [], "HCM"), lambda: shop.place_order("t", "c", "k"),
                 lambda: shop.cancel_order("t", "o", "k"), lambda: shop.get_order_by_key("t", "k")):
        with pytest.raises(UCPError) as e:
            call()
        assert e.value.code == ErrorCode.BAD_REQUEST and "not available yet" in str(e.value)
    assert not [r for r in seen if r.method != "GET" or "/store/" not in r.url.path]  # none of them reached Medusa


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
