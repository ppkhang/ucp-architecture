"""Catalog (UC-01): live reads through the platform adapter. The platform owns price and stock (ADR-006)."""
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, Depends, Query, Request

from ucp.adapters import PLATFORMS, get_adapter
from ucp.common.errors import ErrorCode, UCPError
from ucp.modules.identity.router import current_agent

router = APIRouter(prefix="/v1/products", dependencies=[Depends(current_agent)])  # every agent has read_catalog
# shortcut: no short cache yet; add a Redis cache with a few seconds TTL when load needs it

MAX_PLATFORMS = 5
SUMMARY = ("product_id", "platform_id", "name", "selling_price", "currency", "rating", "availability_type")


def _adapter(request: Request, platform_id: str):
    return get_adapter(platform_id, request.app.state.platform_http)


def _search_many(request: Request, ids: list[str], q: str) -> tuple[list[dict], bool]:
    """Asks every platform at once; each has its own timeout and breaker (ADR-009). A platform that does not answer
    makes the result partial; only when none answers is it an error."""
    unknown = [i for i in ids if i not in PLATFORMS]
    if unknown:
        raise UCPError(ErrorCode.NOT_FOUND, f"unknown platform {unknown[0]}")
    with ThreadPoolExecutor(len(ids)) as pool:
        futures = [pool.submit(lambda i=i: _adapter(request, i).search_products(q)) for i in ids]
        found, failed = [], []
        for future in futures:
            try:
                found += future.result()
            except UCPError as e:
                if e.code != ErrorCode.PLATFORM_UNAVAILABLE:
                    raise
                failed.append(e)
    if len(failed) == len(ids):
        raise failed[0]
    return found, bool(failed)


@router.get("")
def search(request: Request, platform_id: str, q: str = "", category: str | None = None,
           max_price: int | None = Query(None, ge=0), page: int = Query(1, ge=1),
           limit: int = Query(20, ge=1, le=100)) -> dict:
    ids = list(dict.fromkeys(i.strip() for i in platform_id.split(",") if i.strip()))
    if not ids or len(ids) > MAX_PLATFORMS:
        raise UCPError(ErrorCode.BAD_REQUEST, f"platform_id needs 1 to {MAX_PLATFORMS} platforms, separated by commas")
    partial = False
    if len(ids) == 1:
        found = _adapter(request, ids[0]).search_products(q)  # one platform: its failure is the answer
    else:
        found, partial = _search_many(request, ids, q)
    if category is not None:
        found = [p for p in found if p.get("category") == category]  # the mock shop has no categories
    if max_price is not None:
        found = [p for p in found if p["selling_price"] <= max_price]
    start = (page - 1) * limit
    return {"products": [{k: p[k] for k in SUMMARY} for p in found[start:start + limit]],
            "total_count": len(found), "page": page, "partial": partial}


@router.get("/{product_id}")
def product(request: Request, product_id: str, platform_id: str) -> dict:
    p = _adapter(request, platform_id).get_product(product_id)
    return {k: v for k, v in p.items() if k != "available_qty"}


@router.get("/{product_id}/price")
def price(request: Request, product_id: str, platform_id: str) -> dict:
    p = _adapter(request, platform_id).get_product(product_id)
    return {"list_price": p["selling_price"], "selling_price": p["selling_price"], "currency": p["currency"]}


@router.get("/{product_id}/stock")
def stock(request: Request, product_id: str, platform_id: str) -> dict:
    p = _adapter(request, platform_id).get_product(product_id)
    # display only: the platform decides stock at checkout
    return {"available_qty": p["available_qty"], "availability_type": p["availability_type"],
            "max_per_user": (p.get("drop") or {}).get("limit_per_user")}
