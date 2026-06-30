from __future__ import annotations

import argparse
import sqlite3

from . import algorithm, db


def format_rows(title: str, rows: list[tuple[int, str, int]]) -> str:
    lines = [title, "id  name  balance", "--  ----  -------"]
    lines.extend(f"{row_id:<2}  {name:<4}  {balance:>7}" for row_id, name, balance in rows)
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m dblog_poc")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("init", help="recreate demo source and sink databases")

    run_demo = subparsers.add_parser("run-demo", help="run the DBLog demo")
    run_demo.add_argument("--chunk-size", type=int, default=2)

    subparsers.add_parser("show", help="show source and sink rows")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "init":
        db.reset_demo()
        print(f"created {db.SOURCE_DB} and {db.SINK_DB}")
        return 0
    if args.command == "run-demo":
        try:
            with db.connect(db.SOURCE_DB) as source, db.connect(db.SINK_DB) as sink:
                result = algorithm.run_demo(source, sink, args.chunk_size)
        except (RuntimeError, ValueError, sqlite3.Error) as exc:
            parser.error(str(exc))
        print(
            "processed "
            f"{result.chunks} chunks, "
            f"{result.applied_cdc_events} CDC events, "
            f"{result.upserted_snapshot_rows} snapshot rows"
        )
        return 0
    if args.command == "show":
        try:
            with db.connect(db.SOURCE_DB) as source, db.connect(db.SINK_DB) as sink:
                db.ensure_schema(source, "accounts")
                db.ensure_schema(sink, "accounts")
                source_rows = db.read_accounts(source)
                sink_rows = db.read_accounts(sink)
        except (RuntimeError, sqlite3.Error) as exc:
            parser.error(str(exc))
        print(format_rows("source", source_rows))
        print()
        print(format_rows("sink", sink_rows))
        return 0

    parser.error(f"unknown command: {args.command}")
    return 2
