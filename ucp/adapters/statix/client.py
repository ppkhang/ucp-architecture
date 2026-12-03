"""Adapter for STATIX (a separate Next.js shop). Browsing, quotes, shipping and holds so far; orders come next.
STATIX's /api/shop copies the mock shop's paths, shapes and error format, so this is the mock adapter with its own
address, connection pool and a few more error codes (ADR-009)."""
from typing import Any
from urllib.parse import quote

import httpx

from ucp.adapters.mock.client import ERRORS, MockPlatformAdapter, _product
from ucp.common.errors import ErrorCode, UCPError

TIMEOUT = 3.0
# its own connection pool, so a STATIX that hangs cannot use up the connections to another shop (ADR-009)
HTTP = httpx.Client()

NOT_YET = "buying through UCP is not available on statix yet; the user can buy on the STATIX website"


class StatixAdapter(MockPlatformAdapter):
    platform_id = "statix"
    timeout = TIMEOUT
    # what STATIX says that the mock shop doesn't: the buyer's own limits and the drop's state
    errors = {
        **ERRORS,
        "CAP_REACHED": ErrorCode.MAX_PER_USER,
        "NOT_OPEN": ErrorCode.PRODUCT_UNAVAILABLE,
        "NOT_ELIGIBLE": ErrorCode.FORBIDDEN,  # STATIX's message says what to do on its website
    }

    def __init__(self, http: httpx.Client, base_url: str):
        super().__init__(http, base_url.rstrip("/") + "/api/shop")

    def search_products(self, query: str) -> list[dict[str, Any]]:
        return [_product(p, self.platform_id) for p in self._call("GET", "/products", params={"q": query})["items"]]

    def get_product(self, product_id: str) -> dict[str, Any]:
        if product_id in (".", ".."):
            raise UCPError(ErrorCode.NOT_FOUND, "product not found")
        return _product(self._call("GET", f"/products/{quote(product_id, safe='')}"), self.platform_id)

    def _not_yet(self, *_: Any, **__: Any) -> Any:
        raise UCPError(ErrorCode.BAD_REQUEST, NOT_YET)

    # slices C and D
    cancel_order = _not_yet
    place_order = _not_yet
    get_order_by_key = _not_yet
    get_order = _not_yet
