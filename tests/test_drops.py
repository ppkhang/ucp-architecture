"""ADR-011: drop state in the catalog, watch_drop, the DropWatcher and the events an unlinked agent may read."""
from datetime import UTC, datetime, timedelta

from tests.conftest import agent, link
from tests.test_notification import event, short_streams, stream  # noqa: F401  (short_streams is a fixture)
from tests.test_reliability import rows
from tests.test_trade import code, intent
from ucp import outbox
from ucp.api.main import app
from ucp.common.config import get_settings
from ucp.common.db import connect
from ucp.modules.catalog import drops
from ucp.modules.notification import service as notification

LAMP = {"platform_id": "mock", "product_id": "p_lamp"}  # one unit in stock


def at(seconds: float) -> str:
    return (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat()


def set_drop(c, product="p_lamp", **times):
    assert c.shop.post(f"/_admin/products/{product}/drop", json=times).status_code == 200


def watch(c, auth, key="w1", method="watch_drop", **params):
    return intent(c, auth, key, method, {**LAMP, **params})


def check(c) -> int:
    """Make every watch due, run the watcher, deliver what it emitted."""
    with connect() as conn:
        conn.execute("UPDATE catalog.drop_watches SET next_check_at = now()")
    n = drops.check_drops(app.state.platform_http)
    outbox.relay()
    return n


def events(c, auth) -> list[tuple[str, str]]:
    found = c.get("/v1/events", params={"after": 0}, headers=auth).json()["events"]
    return [(e["event_type"], e["payload"].get("state")) for e in found]


def product(c, auth):
    return c.get("/v1/products/p_lamp", params={"platform_id": "mock"}, headers=auth).json()


def test_catalog_shows_the_shops_drop_state(ucp):
    _, _, auth = agent(ucp)
    assert "drop" not in product(ucp, auth)
    set_drop(ucp, public_at=at(3600), limit_per_user=1)
    p = product(ucp, auth)
    assert p["availability_type"] == "upcoming"  # not in_stock before the opening
    assert p["drop"]["state"] == "upcoming" and p["drop"]["limit_per_user"] == 1 and p["drop"]["opens_at"]
    set_drop(ucp, early_access_at=at(-1), public_at=at(3600))
    p = product(ucp, auth)
    assert (p["drop"]["state"], p["availability_type"], p["drop"]["requires"]) == ("early_access", "upcoming", ["invite"])
    set_drop(ucp, public_at=at(-1))
    assert product(ucp, auth)["availability_type"] == "in_stock"
    set_drop(ucp, public_at=at(-10), close_at=at(-1))
    assert product(ucp, auth)["availability_type"] == "out_of_stock"


def test_nothing_can_be_bought_before_the_opening(ucp):
    a, _, auth = agent(ucp)
    link(ucp, a, auth)
    set_drop(ucp, public_at=at(3600))
    r = intent(ucp, auth, "k1", "create_checkout", {"platform_id": "mock", "items": [{"product_id": "p_lamp", "qty": 1}]})
    assert code(r) == "UCP_PRODUCT_UNAVAILABLE"


def test_an_unlinked_agent_watches_and_hears_the_opening_once(ucp):
    _, _, auth = agent(ucp)  # no user link
    set_drop(ucp, public_at=at(3600))
    first = watch(ucp, auth)
    assert first.status_code == 200 and first.json()["watching"]
    assert watch(ucp, auth, key="w2").json()["watch_id"] == first.json()["watch_id"]  # same watch, not a second one
    assert check(ucp) == 1 and events(ucp, auth) == []  # nothing changed yet
    set_drop(ucp, public_at=at(7200))
    check(ucp)
    set_drop(ucp, public_at=at(-1))
    check(ucp)
    check(ucp)
    assert events(ucp, auth) == [("DropRescheduled", "upcoming"), ("DropOpened", "open")]
    ucp.shop.post("/_admin/variants/v_lamp", params={"stock": 0})
    check(ucp)
    assert events(ucp, auth)[-1] == ("DropSoldOut", "sold_out")
    assert rows("SELECT 1 FROM catalog.drop_watches") == []  # nothing left to watch


def test_a_closed_drop_is_reported_and_forgotten(ucp):
    _, _, auth = agent(ucp)
    set_drop(ucp, public_at=at(3600))
    watch(ucp, auth)
    set_drop(ucp, public_at=at(-10), close_at=at(-1))
    check(ucp)
    assert events(ucp, auth) == [("DropClosed", "closed")] and rows("SELECT 1 FROM catalog.drop_watches") == []


def test_unwatch_stops_the_news(ucp):
    _, _, auth = agent(ucp)
    set_drop(ucp, public_at=at(3600))
    watch(ucp, auth)
    assert watch(ucp, auth, key="u1", method="unwatch_drop").json()["removed"] is True
    set_drop(ucp, public_at=at(-1))
    assert check(ucp) == 0 and events(ucp, auth) == []


def test_what_cannot_be_watched(ucp, monkeypatch):
    _, _, auth = agent(ucp)
    assert code(watch(ucp, auth, key="a")) == "UCP_BAD_REQUEST"  # not a drop
    assert code(watch(ucp, auth, key="b", product_id="")) == "UCP_BAD_REQUEST"
    set_drop(ucp, public_at=at(-10), close_at=at(-1))
    assert code(watch(ucp, auth, key="c")) == "UCP_BAD_REQUEST"  # over
    monkeypatch.setattr(get_settings(), "max_drop_watches", 1)
    set_drop(ucp, public_at=at(3600))
    set_drop(ucp, product="p_mug", public_at=at(3600))
    assert watch(ucp, auth, key="d").status_code == 200
    assert code(watch(ucp, auth, key="e", product_id="p_mug")) == "UCP_QUOTA_EXCEEDED"
    assert watch(ucp, auth, key="f").status_code == 200  # the one already watched still answers


def test_the_shop_is_asked_once_per_product_however_many_watch(ucp):
    set_drop(ucp, public_at=at(3600))
    auths = [agent(ucp)[2] for _ in range(3)]
    for auth in auths:
        assert watch(ucp, auth).status_code == 200
    set_drop(ucp, public_at=at(-1))
    seen, real = [], app.state.platform_http.request

    def count(method, url, **kw):
        seen.append(str(url))
        return real(method, url, **kw)

    with __import__("pytest").MonkeyPatch.context() as m:
        m.setattr(app.state.platform_http, "request", count)
        assert check(ucp) == 3
    assert len([u for u in seen if "p_lamp" in u]) == 1
    assert [events(ucp, a) for a in auths] == [[("DropOpened", "open")]] * 3


def test_watches_due_at_different_times_share_one_schedule(ucp):
    set_drop(ucp, public_at=at(300))  # inside the last 10 minutes: the 15 s pace
    for _ in range(3):
        assert watch(ucp, agent(ucp)[2]).status_code == 200
    with connect() as conn:  # only one of the three is due, the others a few seconds apart
        conn.execute("UPDATE catalog.drop_watches w SET next_check_at = now() + make_interval(secs => n.i * 5) "
                     "FROM (SELECT id, row_number() OVER () - 1 AS i FROM catalog.drop_watches) n WHERE w.id = n.id")
    assert drops.check_drops(app.state.platform_http) == 3  # all asked about together
    assert len(rows("SELECT DISTINCT next_check_at FROM catalog.drop_watches")) == 1
    assert drops.check_drops(app.state.platform_http) == 0  # nothing due again for 15 s


def test_a_shop_that_does_not_answer_keeps_the_watch(ucp):
    _, _, auth = agent(ucp)
    set_drop(ucp, public_at=at(3600))
    watch(ucp, auth)
    import httpx

    def down(request):
        raise httpx.ConnectError("down", request=request)

    with connect() as conn:
        conn.execute("UPDATE catalog.drop_watches SET next_check_at = now()")
    assert drops.check_drops(httpx.Client(transport=httpx.MockTransport(down))) == 1
    assert len(rows("SELECT 1 FROM catalog.drop_watches")) == 1
    set_drop(ucp, public_at=at(-1))
    check(ucp)
    assert events(ucp, auth) == [("DropOpened", "open")]  # late, not lost


def test_poll_pace():
    now = datetime.now(UTC)

    def wait(state, opens_in=None):
        drop = {"state": state, "early_access_at": None,
                "opens_at": (now + timedelta(seconds=opens_in)).isoformat() if opens_in is not None else None}
        return round((drops.next_check(drop, now) - now).total_seconds())

    assert wait("upcoming", 86_400) == 300  # far off
    assert wait("upcoming", 700) == 100  # lands on the start of the last 10 minutes
    assert wait("upcoming", 300) == 15
    assert wait("upcoming", -5) == 15  # due but the shop still says upcoming
    assert wait("open") == 30


def test_without_a_link_only_drop_events_show_and_unlinking_hides_order_events(ucp):
    a, _, auth = agent(ucp)
    drop_news = {**event(a, 2), "type": "DropOpened"}
    notification.record(event(a, 1))  # an order event
    notification.record(drop_news)

    def kinds():
        replayed = [e["event_type"] for e in ucp.get("/v1/events", params={"after": 0}, headers=auth).json()["events"]]
        streamed = [e["event_type"] for e in stream(ucp, auth, **{"Last-Event-ID": "0"})]
        assert replayed == streamed
        return replayed

    assert kinds() == ["DropOpened"]
    link_id, _ = link(ucp, a, auth)
    assert kinds() == ["OrderStatusChanged", "DropOpened"]
    assert ucp.delete(f"/v1/agents/{a}/links/{link_id}", headers=auth).status_code == 204
    assert kinds() == ["DropOpened"]
