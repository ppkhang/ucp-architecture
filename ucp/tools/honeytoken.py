"""Honeytokens (ADR-012). `new` makes a decoy API key and prints it once; `hits` lists who used one. Not an API: only
someone with database access can make or read these.

    python -m ucp.tools.honeytoken new --planted-at "backup of .env on the VPS"
    python -m ucp.tools.honeytoken hits
"""
import argparse
import secrets
import sys
import uuid

from ucp.common.db import apply_schemas, connect
from ucp.modules.identity.service import _hash


def new(planted_at: str) -> str:
    key = "ucp_" + secrets.token_urlsafe(32)  # the same shape as a real agent key
    with connect() as conn:
        conn.execute("INSERT INTO identity.honeytokens (id, kind, planted_at, key_hash) VALUES (%s, 'api_key', %s, %s)",
                     (uuid.uuid4(), planted_at, _hash(key)))
    return key


def hits() -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT t.kind, t.planted_at, h.source, h.first_seen, h.last_seen, h.hit_count "
            "FROM identity.honeytoken_hits h JOIN identity.honeytokens t ON t.id = h.honeytoken_id "
            "ORDER BY h.last_seen DESC")]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="honeytoken")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("new").add_argument("--planted-at", required=True, help="where you will put the key")
    sub.add_parser("hits")
    args = parser.parse_args(argv)
    apply_schemas()
    if args.cmd == "new":
        print("Shown once, store it where it is meant to be found. It is kept only as a hash.", file=sys.stderr)
        print(new(args.planted_at))  # stdout only: never through logging
    else:
        for row in hits():
            print(f"{row['last_seen']:%Y-%m-%d %H:%M} {row['kind']} planted at {row['planted_at']!r}: "
                  f"{row['hit_count']} from {row['source']} (first {row['first_seen']:%Y-%m-%d %H:%M})")


if __name__ == "__main__":
    main()
