from __future__ import annotations

from dataclasses import dataclass
import sqlite3

from . import db


@dataclass(frozen=True)
class DemoResult:
    chunks: int
    applied_cdc_events: int
    upserted_snapshot_rows: int


def run_demo(source: sqlite3.Connection, sink: sqlite3.Connection, chunk_size: int) -> DemoResult:
    if chunk_size < 1:
        raise ValueError("chunk_size must be >= 1")

    db.ensure_schema(source, "accounts")
    db.ensure_schema(source, "watermarks")
    db.ensure_schema(source, "change_log")
    db.ensure_schema(sink, "accounts")

    last_pk = 0
    chunks = 0
    applied_cdc_events = 0
    upserted_snapshot_rows = 0
    mutation_script_ran = False

    while True:
        low_uuid = db.write_watermark(source)
        chunk = db.read_chunk(source, last_pk, chunk_size)

        if not chunk:
            db.write_watermark(source)
            break

        chunks += 1
        chunk_by_id = {row["id"]: row for row in chunk}

        if not mutation_script_ran:
            db.apply_demo_mutations(source)
            mutation_script_ran = True

        high_uuid = db.write_watermark(source)
        events = db.cdc_events_between(source, low_uuid, high_uuid)

        with sink:
            for event in events:
                chunk_by_id.pop(event["account_id"], None)
                db.apply_cdc_event(sink, event)
                applied_cdc_events += 1

            for row in chunk_by_id.values():
                db.upsert_account(sink, row)
                upserted_snapshot_rows += 1

        last_pk = max(row["id"] for row in chunk)

    return DemoResult(
        chunks=chunks,
        applied_cdc_events=applied_cdc_events,
        upserted_snapshot_rows=upserted_snapshot_rows,
    )
