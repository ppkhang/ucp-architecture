"""Adapter for Medusa (our own self-hosted copy, v2 Store API). Browsing, quotes and shipping options only for now:
every buying method refuses until the checkout phase is built. The mapping lives here, Medusa is left as it is.

Medusa has one region per currency, so UCP's `region` (a delivery place) is not a Medusa region: the first VND region
is used and the delivery place is only checked against the country (Vietnam)."""
import re
from typing import Any
from urllib.parse import quote as urlquote

import httpx

from ucp.adapters.mock.client import MockPlatformAdapter, _product as mapped
from ucp.common.errors import ErrorCode, UCPError

TIMEOUT = 3.0
HTTP = httpx.Client()  # its own pool (ADR-009)
ADDRESS = {"country_code": "vn"}
FIELDS = "id,title,description,*variants,*variants.calculated_price,+variants.inventory_quantity"
NO_BUYING = "buying from Medusa is not available yet"


class MedusaAdapter(MockPlatformAdapter):
    platform_id = "medusa"
    timeout = TIMEOUT

    def __init__(self, http: httpx.Client, base_url: str, publishable_key: str):
        super().__init__(http, base_url)
        self.key = publishable_key
        self._region: str | None = None

    def _headers(self) -> dict[str, str]:
        return {"x-publishable-api-key": self.key}

    def _error_of(self, r: httpx.Response) -> tuple[str | None, str | None]:
        try:
            body = r.json()
        except ValueError:
            return None, None
        message = body.get("message")
        if body.get("code") == "insufficient_inventory":
            return "OUT_OF_STOCK", message
        if r.status_code == 404:
            return "NOT_FOUND", message
        if r.status_code == 400:  # unknown variant, unknown promotion code...
            return "INVALID_REQUEST", message
        return None, message

    def capabilities(self) -> dict[str, Any]:
        return {"holds": False, "webhooks": False, "hosted_confirmation_page": False, "cod": False,
                "partial_cancel": False, "drops": False, "buying": False}

    def _region_id(self) -> str:
        if self._region is None:
            regions = self._call("GET", "/store/regions")["regions"]
            vnd = [r["id"] for r in regions if r["currency_code"] == "vnd"]
            if not vnd:
                raise UCPError(ErrorCode.PLATFORM_UNAVAILABLE, "medusa has no VND region")
            self._region = vnd[0]
        return self._region

    def search_products(self, query: str) -> list[dict[str, Any]]:
        params = {"q": query, "region_id": self._region_id(), "fields": FIELDS, "limit": 50}
        found = (_shaped(p) for p in self._call("GET", "/store/products", params=params)["products"])
        return [mapped(p, self.platform_id) for p in found if p["variants"]]

    def get_product(self, product_id: str) -> dict[str, Any]:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", product_id):  # keeps "." and ".." out of the path
            raise UCPError(ErrorCode.NOT_FOUND, "product not found")
        data = self._call("GET", f"/store/products/{urlquote(product_id, safe='')}",
                          params={"region_id": self._region_id(), "fields": FIELDS})
        shaped = _shaped(data["product"])
        if not shaped["variants"]:
            raise UCPError(ErrorCode.PRODUCT_UNAVAILABLE, "this product has no price in Vietnam")
        return mapped(shaped, self.platform_id)

    def shipping_options(self, region: str) -> list[dict[str, Any]]:
        cart = self._call("POST", "/store/carts", json={"region_id": self._region_id(), "shipping_address": ADDRESS})
        options = self._call("GET", "/store/shipping-options", params={"cart_id": cart["cart"]["id"]})
        return [{"method_id": o["id"], "name": o["name"], "fee": o["amount"], "eta_days": _eta_days(o)}
                for o in options["shipping_options"]]

    def get_quote(self, token: str, items: list[dict[str, Any]], region: str, shipping_method_id: str | None = None,
                  promo_code: str | None = None) -> dict[str, Any]:
        # Medusa prices a cart, so a cart is made just to price it; it is never completed
        body = {"region_id": self._region_id(), "shipping_address": ADDRESS, "items": self._items(items)}
        if promo_code:
            body["promo_codes"] = [promo_code]
        cart = self._call("POST", "/store/carts", json=body)["cart"]
        options = self._call("GET", "/store/shipping-options", params={"cart_id": cart["id"]})["shipping_options"]
        if shipping_method_id:
            chosen = next((o for o in options if o["id"] == shipping_method_id), None)
        else:  # the mock shop defaults to "standard"; here the cheapest one
            chosen = min(options, key=lambda o: o["amount"], default=None)
        if chosen is None:
            raise UCPError(ErrorCode.BAD_REQUEST, f"unknown shipping method {shipping_method_id}")
        cart = self._call("POST", f"/store/carts/{cart['id']}/shipping-methods", json={"option_id": chosen["id"]})["cart"]
        lines = [{"variant_id": i["variant_id"], "name": i["title"], "unit_price": i["unit_price"],
                  "quantity": i["quantity"], "amount": i["unit_price"] * i["quantity"]} for i in cart["items"]]
        return {"lines": lines, "subtotal": cart["item_subtotal"], "shipping_fee": cart["shipping_total"],
                "discount": cart["discount_total"], "total": cart["total"], "shipping_method_id": chosen["id"],
                "promo_code": promo_code, "in_stock": True}  # a cart refuses stock the shop lacks, so it is in stock

    # -- buying: a later phase ------------------------------------------------

    def create_checkout(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        raise UCPError(ErrorCode.BAD_REQUEST, NO_BUYING)

    def place_order(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        raise UCPError(ErrorCode.BAD_REQUEST, NO_BUYING)

    def get_order(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        raise UCPError(ErrorCode.BAD_REQUEST, NO_BUYING)

    def get_order_by_key(self, *args: Any, **kwargs: Any) -> dict[str, Any] | None:
        raise UCPError(ErrorCode.BAD_REQUEST, NO_BUYING)

    def cancel_order(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        raise UCPError(ErrorCode.BAD_REQUEST, NO_BUYING)

    def renew_hold(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        raise UCPError(ErrorCode.BAD_REQUEST, NO_BUYING)

    def release_hold(self, *args: Any, **kwargs: Any) -> None:
        raise UCPError(ErrorCode.BAD_REQUEST, NO_BUYING)


def _eta_days(option: dict[str, Any]) -> int | None:
    """Medusa has no number for it, only text like "Ship in 2-3 days." or "Ship in 24 hours."."""
    text = (option.get("type") or {}).get("description") or ""
    days = re.findall(r"(\d+)\s*(?:-\s*(\d+))?\s*days?", text)
    if days:
        return int(days[0][1] or days[0][0])
    return 1 if re.search(r"\d+\s*hours?", text) else None


def _shaped(p: dict[str, Any]) -> dict[str, Any]:
    """Medusa's product into the shape the mock adapter's mapper reads (price and stock per variant)."""
    variants = []
    for v in p.get("variants") or []:
        price = (v.get("calculated_price") or {}).get("calculated_amount")
        if price is None:
            continue  # a variant with no price in this region cannot be sold here
        stock = (v.get("inventory_quantity") or 0) if v.get("manage_inventory") else 1_000_000  # unmanaged = unlimited
        variants.append({"id": v["id"], "name": v.get("title") or "", "price": int(price), "available": stock})
    return {"id": p["id"], "name": p["title"], "description": p.get("description") or "", "variants": variants}
