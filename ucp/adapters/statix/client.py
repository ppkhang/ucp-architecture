"""Adapter for STATIX (a separate Next.js shop). Browsing only so far: account linking, checkout and orders come next.
STATIX's /api/shop answers in the mock shop's product shape, so the mapping is shared."""
from typing import Any
from urllib.parse import quote

import httpx

from ucp.adapters.mock.client import _product
from ucp.common.errors import ErrorCode, UCPError

TIMEOUT = 3.0
# its own connection pool, so a STATIX that hangs cannot use up the connections to another shop (ADR-009)
HTTP = httpx.Client()

NOT_YET = "buying through UCP is not available on statix yet; the user can buy on the STATIX website"


class StatixAdapter:
    platform_id = "statix"

    def __init__(self, http: httpx.Client, base_url: str):
        self.http, self.base = http, base_url.rstrip("/") + "/api/shop"

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        try:
            r = self.http.get(self.base + path, params=params, timeout=TIMEOUT)
            if r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND":  # a bare 404 means a wrong address
                raise UCPError(ErrorCode.NOT_FOUND, "product not found")
            r.raise_for_status()
            return r.json()
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise UCPError(ErrorCode.PLATFORM_UNAVAILABLE, "platform did not answer") from None

    def capabilities(self) -> dict[str, Any]:
        return {"holds": False, "webhooks": False, "hosted_confirmation_page": False, "cod": False,
                "partial_cancel": False}

    def search_products(self, query: str) -> list[dict[str, Any]]:
        return [_product(p, self.platform_id) for p in self._get("/products", {"q": query})["items"]]

    def get_product(self, product_id: str) -> dict[str, Any]:
        if product_id in (".", ".."):
            raise UCPError(ErrorCode.NOT_FOUND, "product not found")
        return _product(self._get(f"/products/{quote(product_id, safe='')}"), self.platform_id)

    def _not_yet(self, *_: Any, **__: Any) -> Any:
        raise UCPError(ErrorCode.BAD_REQUEST, NOT_YET)

    # the rest of the PlatformAdapter contract (ucp/adapters/base.py)
    get_quote = _not_yet
    create_checkout = _not_yet
    shipping_options = _not_yet
    renew_hold = _not_yet
    cancel_order = _not_yet
    place_order = _not_yet
    get_order_by_key = _not_yet
    get_order = _not_yet
    release_hold = _not_yet
