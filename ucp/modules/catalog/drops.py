"""Drop watches (ADR-011): watch_drop, unwatch_drop and the DropWatcher.

A watch needs only read_catalog: whether a drop is open is public, and buying still needs a link and the user's
Agree. The state is always the shop's (hard rule 1); UCP's clock only decides when to ask again."""
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from ucp import outbox
from ucp.adapters import get_adapter
from ucp.common.config import get_settings
from ucp.common.db import connect
from ucp.common.errors import ErrorCode, UCPError

log = logging.getLogger("ucp.catalog.drops")
WATCHABLE = ("upcoming", "early_access", "open")
ENDED = ("sold_out", "closed")


def _target(params: dict) -> tuple[str, str]:
    platform_id, product_id = params.get("platform_id"), params.get("product_id")
    if not (isinstance(platform_id, str) and platform_id and isinstance(product_id, str) and 0 < len(product_id) <= 200):
        raise UCPError(ErrorCode.BAD_REQUEST, "platform_id and product_id are required")
    return platform_id, product_id


def _time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


def next_check(drop: dict[str, Any], now: datetime) -> datetime:
    """Every 5 minutes while far off, every 15 s in the last 10 minutes, every 30 s once open. Never under 15 s."""
    s = get_settings()
    if drop["state"] != "upcoming":
        return now + timedelta(seconds=s.drop_poll_open_seconds)
    starts = [t for t in (_time(drop["early_access_at"]), _time(drop["opens_at"])) if t]
    wait = s.drop_poll_far_seconds
    if starts:
        wait = min(wait, (min(starts) - now).total_seconds() - s.drop_near_window_seconds)
    return now + timedelta(seconds=max(s.drop_poll_near_seconds, wait))


def _drop_of(platform_id: str, product_id: str, http: httpx.Client) -> dict[str, Any] | None:
    return get_adapter(platform_id, http).get_product(product_id).get("drop")


def watch(agent_id: str, params: dict, http: httpx.Client) -> dict:
    platform_id, product_id = _target(params)
    drop = _drop_of(platform_id, product_id, http)
    if not drop:
        raise UCPError(ErrorCode.BAD_REQUEST, "this product is not sold in a drop")
    if drop["state"] not in WATCHABLE:
        raise UCPError(ErrorCode.BAD_REQUEST, f"this drop is {drop['state']}, there is nothing left to watch")
    with connect() as conn:
        # one writer per agent, so two calls at once cannot both pass the cap
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 11))", (agent_id,))
        row = conn.execute("SELECT id FROM catalog.drop_watches WHERE agent_id = %s AND platform_id = %s "
                           "AND product_id = %s", (agent_id, platform_id, product_id)).fetchone()
        if row:
            watch_id = row["id"]  # already watched: the same watch, not an error
        else:
            count = conn.execute("SELECT count(*) AS n FROM catalog.drop_watches WHERE agent_id = %s",
                                 (agent_id,)).fetchone()["n"]
            if count >= get_settings().max_drop_watches:
                raise UCPError(ErrorCode.QUOTA_EXCEEDED, f"an agent can watch at most {count} drops at a time")
            watch_id = uuid.uuid4()
            conn.execute(
                "INSERT INTO catalog.drop_watches (id, agent_id, platform_id, product_id, known_state, "
                "known_early_access_at, known_opens_at, next_check_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (watch_id, agent_id, platform_id, product_id, drop["state"], _time(drop["early_access_at"]),
                 _time(drop["opens_at"]), next_check(drop, datetime.now(UTC))))
    return {"watch_id": str(watch_id), "platform_id": platform_id, "product_id": product_id, "watching": True,
            "drop": drop}


def unwatch(agent_id: str, params: dict, http: httpx.Client) -> dict:
    platform_id, product_id = _target(params)
    with connect() as conn:
        gone = conn.execute("DELETE FROM catalog.drop_watches WHERE agent_id = %s AND platform_id = %s "
                            "AND product_id = %s RETURNING id", (agent_id, platform_id, product_id)).fetchone()
    return {"platform_id": platform_id, "product_id": product_id, "watching": False, "removed": gone is not None}


def _event(row: dict, drop: dict[str, Any] | None) -> str | None:
    """Which event a change means, or None. A product that stopped being a drop counts as closed."""
    state = drop["state"] if drop else "closed"
    if state != row["known_state"]:
        return {"early_access": "DropOpened", "open": "DropOpened", "sold_out": "DropSoldOut",
                "closed": "DropClosed", "upcoming": "DropRescheduled"}[state]
    if state == "upcoming" and (_time(drop["early_access_at"]), _time(drop["opens_at"])) != (
            row["known_early_access_at"], row["known_opens_at"]):
        return "DropRescheduled"
    return None


def check_drops(http: httpx.Client) -> int:
    """DropWatcher. When any watch of a product is due, claims every watch of that product and pushes them back (so
    other instances skip them), commits, then asks the shop once. All watchers of a product share one schedule, so
    the poll floor holds per product however many agents watch it."""
    lease = get_settings().drop_poll_open_seconds  # a shop that does not answer is asked again after this
    with connect() as conn:
        rows = conn.execute(
            "UPDATE catalog.drop_watches SET next_check_at = now() + make_interval(secs => %s) WHERE id IN ("
            "SELECT id FROM catalog.drop_watches WHERE (platform_id, product_id) IN ("
            "SELECT DISTINCT platform_id, product_id FROM catalog.drop_watches WHERE next_check_at <= now() LIMIT 50) "
            "FOR UPDATE SKIP LOCKED) RETURNING id, platform_id, product_id", (lease,)).fetchall()
    products: dict[tuple[str, str], list] = {}
    for r in rows:
        products.setdefault((r["platform_id"], r["product_id"]), []).append(r["id"])
    for (platform_id, product_id), ids in products.items():
        try:
            drop = _drop_of(platform_id, product_id, http)
        except UCPError as e:
            if e.code != ErrorCode.NOT_FOUND:
                log.info("drop %s/%s not checked: %s", platform_id, product_id, e.code)
                continue
            drop = None  # the product is gone: the drop is over
        now = datetime.now(UTC)
        with connect() as conn:
            for watch_id in ids:
                row = conn.execute("SELECT * FROM catalog.drop_watches WHERE id = %s FOR UPDATE",
                                   (watch_id,)).fetchone()
                if not row:
                    continue  # unwatched meanwhile
                type_ = _event(row, drop)
                if type_:
                    outbox.emit(conn, "catalog", type_, row["agent_id"], {
                        "watch_id": str(row["id"]), "platform_id": platform_id, "product_id": product_id,
                        "state": drop["state"] if drop else "closed", "opens_at": drop["opens_at"] if drop else None})
                if not drop or drop["state"] in ENDED:
                    conn.execute("DELETE FROM catalog.drop_watches WHERE id = %s", (watch_id,))
                    continue
                conn.execute("UPDATE catalog.drop_watches SET known_state = %s, known_early_access_at = %s, "
                             "known_opens_at = %s, next_check_at = %s, checked_at = %s WHERE id = %s",
                             (drop["state"], _time(drop["early_access_at"]), _time(drop["opens_at"]),
                              next_check(drop, now), now, watch_id))
    return len(rows)
