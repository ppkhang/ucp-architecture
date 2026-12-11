"""Honeytoken API key (ADR-012): a decoy answers like a wrong key and leaves a hit behind."""
import logging

from tests.conftest import agent
from ucp.common.db import connect
from ucp.modules.identity.service import _hash, register_agent
from ucp.tools import honeytoken

LOGGER = "ucp.modules.identity.service"


def use(c, key, **headers):
    return c.post("/v1/auth/token", json={"grant_type": "api_key"}, headers={"X-API-Key": key, **headers})


def rows(sql):
    with connect() as conn:
        return conn.execute(sql).fetchall()


def hit_lines(caplog):
    return [r for r in caplog.records if "honeytoken used" in r.getMessage()]


def test_decoy_hit_is_recorded_after_the_answer(ucp):
    key = honeytoken.new("test")
    use(ucp, key)
    (row,) = rows("SELECT hit_count, source FROM identity.honeytoken_hits")
    assert row["hit_count"] == 1 and row["source"] == "testclient"


def test_decoy_answers_like_a_wrong_key(ucp):
    key = honeytoken.new("test")
    decoy, wrong = use(ucp, key), use(ucp, "ucp_not-a-key")
    assert decoy.status_code == wrong.status_code == 401
    assert decoy.json() == wrong.json() and decoy.json()["error"]["code"] == "UCP_UNAUTHORIZED"
    assert "token" not in decoy.json()
    assert rows("SELECT 1 FROM identity.agents") == []


def test_log_is_rate_limited_per_source(ucp, caplog):
    key = honeytoken.new("test")
    caplog.set_level(logging.WARNING, logger=LOGGER)
    use(ucp, key)
    use(ucp, key)
    assert len(hit_lines(caplog)) == 1
    assert rows("SELECT hit_count FROM identity.honeytoken_hits")[0]["hit_count"] == 2

    # a hit every few minutes must not push the next log line away
    with connect() as conn:
        conn.execute("UPDATE identity.honeytoken_hits SET logged_at = now() - interval '5 minutes'")
    before = rows("SELECT logged_at, last_seen FROM identity.honeytoken_hits")[0]
    use(ucp, key)
    after = rows("SELECT logged_at, last_seen FROM identity.honeytoken_hits")[0]
    assert len(hit_lines(caplog)) == 1
    assert after["logged_at"] == before["logged_at"] and after["last_seen"] > before["last_seen"]

    with connect() as conn:
        conn.execute("UPDATE identity.honeytoken_hits SET logged_at = now() - interval '11 minutes'")
    use(ucp, key)
    assert len(hit_lines(caplog)) == 2
    assert rows("SELECT hit_count FROM identity.honeytoken_hits")[0]["hit_count"] == 4


def test_key_is_never_logged_or_stored(ucp, caplog):
    key = honeytoken.new("test")
    caplog.set_level(logging.DEBUG)
    use(ucp, key)
    assert key not in caplog.text
    stored = [str(v) for t in ("honeytokens", "honeytoken_hits") for r in rows(f"SELECT * FROM identity.{t}") for v in r.values()]
    assert stored and not any(key in v for v in stored)
    assert rows("SELECT key_hash FROM identity.honeytokens")[0]["key_hash"] == _hash(key)


def test_source_ignores_x_forwarded_for(ucp):
    key = honeytoken.new("test")
    use(ucp, key, **{"X-Forwarded-For": "6.6.6.6"})
    assert [r["source"] for r in rows("SELECT source FROM identity.honeytoken_hits")] == ["testclient"]


def test_real_key_still_works_and_leaves_no_hit(ucp):
    honeytoken.new("test")
    agent(ucp)  # asserts 200 from /v1/auth/token
    assert rows("SELECT 1 FROM identity.honeytokens")
    assert rows("SELECT 1 FROM identity.honeytoken_hits") == []


def test_cli(ucp, capsys, caplog):
    key = honeytoken.new("test")
    assert key.startswith("ucp_") and len(key) == len(register_agent("x", None)["api_key"])
    use(ucp, key)
    found = honeytoken.hits()
    assert len(found) == 1 and found[0]["hit_count"] == 1
    assert key not in str(found)

    capsys.readouterr()
    honeytoken.main(["hits"])
    assert key not in capsys.readouterr().out

    honeytoken.main(["new", "--planted-at", "x"])
    out, err = capsys.readouterr()
    assert out.strip().startswith("ucp_") and key not in out and out.strip() not in err
