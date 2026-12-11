"""Events the relay set aside (outbox dead-letter). `dead` lists them, `retry` puts one back in the queue.

    python -m ucp.tools.outbox dead
    python -m ucp.tools.outbox retry <schema> <event id>
"""
import argparse

from ucp.common.db import apply_schemas, connect
from ucp.outbox import SCHEMAS


def dead() -> list[dict]:
    out = []
    with connect() as conn:
        for schema in SCHEMAS:
            out += [{"schema": schema, **r} for r in conn.execute(
                f"SELECT id, type, agent_id, attempts, first_failed_at, dead_at FROM {schema}.outbox "
                "WHERE dead_at IS NOT NULL AND delivered_at IS NULL ORDER BY dead_at")]
    return out


def retry(schema: str, event_id: str) -> bool:
    assert schema in SCHEMAS  # the table name below comes from this list only
    with connect() as conn:
        row = conn.execute(f"UPDATE {schema}.outbox SET dead_at = NULL, attempts = 0, first_failed_at = NULL "
                           "WHERE id = %s AND dead_at IS NOT NULL AND delivered_at IS NULL RETURNING id", (event_id,)).fetchone()
    return row is not None


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="outbox")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("dead")
    again = sub.add_parser("retry")
    again.add_argument("schema", choices=SCHEMAS)
    again.add_argument("event_id")
    args = parser.parse_args(argv)
    apply_schemas()
    if args.cmd == "dead":
        for e in dead():
            print(f"{e['schema']} {e['id']} {e['type']} agent={e['agent_id']} attempts={e['attempts']} set aside {e['dead_at']:%Y-%m-%d %H:%M}")
    else:
        print("back in the queue" if retry(args.schema, args.event_id) else "no such dead event")


if __name__ == "__main__":
    main()
