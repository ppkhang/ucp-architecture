"""Outbox dead-letter: a poison event blocks the queue until it is dead, then the relay goes on without it."""
import logging

import pytest

from tests.conftest import agent
from tests.test_reliability import rows
from ucp import outbox
from ucp.common.db import connect
from ucp.tools import outbox as tool


def emit_two(ucp, schema="trade", types=("A", "B")):
    aid = agent(ucp)[0]
    with connect() as conn:
        for t in types:
            outbox.emit(conn, schema, t, aid, {"n": t})
    return {r["type"]: str(r["id"]) for r in rows(f"SELECT id, type FROM {schema}.outbox")}


def state(schema, eid):
    return rows(f"SELECT attempts, first_failed_at, dead_at, delivered_at FROM {schema}.outbox WHERE id = %s", eid)[0]


def setup(monkeypatch, fail_on="A", sql_error=False):
    seen = []

    def handler(e):
        seen.append(e["type"])
        if e["type"] == fail_on:
            if sql_error:
                with connect() as c:
                    c.execute("SELECT 1/0")
            raise RuntimeError("poison")

    monkeypatch.setattr(outbox, "HANDLERS", [handler])
    return seen


def age(schema, eid, attempts=9, first="now()"):
    with connect() as conn:
        conn.execute(f"UPDATE {schema}.outbox SET attempts = %s, first_failed_at = {first} WHERE id = %s", (attempts, eid))


def test_poison_event_blocks_the_queue_before_it_is_dead(ucp, monkeypatch):
    ids = emit_two(ucp)
    seen = setup(monkeypatch)
    for _ in range(3):
        outbox.relay()
    a = state("trade", ids["A"])
    assert "B" not in seen and a["attempts"] == 3 and a["dead_at"] is None and a["first_failed_at"] is not None
    assert state("trade", ids["B"])["delivered_at"] is None


@pytest.mark.parametrize("sql_error", [False, True])
def test_time_floor_then_dead_then_skipped(ucp, monkeypatch, caplog, sql_error):
    ids = emit_two(ucp)
    seen = setup(monkeypatch, sql_error=sql_error)
    outbox.relay()  # first failure sets first_failed_at
    age("trade", ids["A"])  # 9 attempts, failing just now
    outbox.relay()
    a = state("trade", ids["A"])
    assert a["attempts"] == 10 and a["dead_at"] is None  # ten failures in seconds do not kill it
    assert "B" not in seen
    age("trade", ids["A"], attempts=10, first="now() - interval '6 minutes'")
    with caplog.at_level(logging.ERROR, logger="ucp.outbox"):
        assert outbox.relay() == 1
    assert state("trade", ids["A"])["dead_at"] is not None
    assert any(r.levelno == logging.ERROR and "set aside" in r.getMessage() for r in caplog.records)
    assert seen[-1] == "B" and state("trade", ids["B"])["delivered_at"] is not None
    n, attempts = len(seen), state("trade", ids["A"])["attempts"]
    assert outbox.relay() == 0  # dead is skipped, B not delivered twice
    assert len(seen) == n and seen.count("B") == 1 and state("trade", ids["A"])["attempts"] == attempts


def test_catalog_outbox_sets_aside_too(ucp, monkeypatch):
    ids = emit_two(ucp, "catalog", ("DropOpened", "DropRescheduled"))
    seen = setup(monkeypatch, fail_on="DropOpened")
    outbox.relay()
    age("catalog", ids["DropOpened"], attempts=10, first="now() - interval '6 minutes'")
    outbox.relay()
    assert state("catalog", ids["DropOpened"])["dead_at"] is not None and seen[-1] == "DropRescheduled"
    assert state("catalog", ids["DropRescheduled"])["delivered_at"] is not None


def test_tool_lists_and_retries_dead_events(ucp, monkeypatch, capsys):
    ids = emit_two(ucp)
    setup(monkeypatch)
    outbox.relay()
    age("trade", ids["A"], attempts=10, first="now() - interval '6 minutes'")
    outbox.relay()
    assert [(d["schema"], str(d["id"])) for d in tool.dead()] == [("trade", ids["A"])]
    tool.main(["dead"])
    assert ids["A"] in capsys.readouterr().out
    assert tool.retry("trade", ids["A"]) is True
    a = state("trade", ids["A"])
    assert a["dead_at"] is None and a["attempts"] == 0 and a["first_failed_at"] is None
    assert tool.retry("trade", ids["A"]) is False
    seen = setup(monkeypatch, fail_on="none")
    assert outbox.relay() == 1 and seen == ["A"]
