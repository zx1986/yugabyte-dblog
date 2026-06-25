# DBLog POC Design

Date: 2026-06-25

## Goal

Build a small Python proof of concept for the DBLog watermark-based CDC algorithm.
The POC prioritizes a runnable demo over production integrations.

The demo uses SQLite files to simulate:

- a DB2-like source database with a table, watermark row, and append-only change log
- a YugabyteDB-like sink database that receives merged snapshot and CDC events

## Non-Goals

- No real DB2 connection.
- No real YugabyteDB connection.
- No background worker or multi-process log consumer.
- No leader election.
- No retry framework.
- No resume support in the first version.
- No user-defined schema.

Resume support can be added later with a small `state.json` or state table that stores the last completed chunk boundary.

## Approach

Use a single stdlib-only Python package with an argparse CLI.

Commands:

```bash
python -m dblog_poc init
python -m dblog_poc run-demo --chunk-size 2
python -m dblog_poc show
```

`init` recreates fresh source and sink databases.
`run-demo` executes the DBLog chunk loop with a fixed mutation script.
`show` prints the final source/sink comparison.

## Data Model

The source SQLite database is `data/source.db`.

```sql
accounts(
  id integer primary key,
  name text not null,
  balance integer not null
)

watermarks(
  id integer primary key,
  value text not null
)

change_log(
  seq integer primary key autoincrement,
  kind text not null,
  account_id integer,
  name text,
  balance integer,
  watermark_value text
)
```

The sink SQLite database is `data/sink.db`.

```sql
accounts(
  id integer primary key,
  name text not null,
  balance integer not null
)
```

`change_log.kind` values:

- `watermark`
- `create`
- `update`
- `delete`

## Modules

`dblog_poc/db.py`

- Opens SQLite connections.
- Creates and resets schema.
- Seeds fixed `accounts` rows.
- Reads account chunks.
- Writes watermark updates and corresponding log rows.
- Applies source mutations and corresponding CDC log rows.
- Applies sink upserts and deletes.
- Reads source/sink rows for display and tests.

`dblog_poc/algorithm.py`

- Implements the DBLog loop.
- Receives source and sink connections plus `chunk_size`.
- Runs the fixed demo mutation script during the first chunk window.
- Performs stale-row suppression.
- Returns a small summary, including processed chunk count and applied CDC event count.

`dblog_poc/cli.py`

- Parses CLI commands with `argparse`.
- Calls `db.py` and `algorithm.py`.
- Prints concise human-readable output.

## Demo Mutation Script

During the first chunk window, apply these source changes and append CDC log rows:

- update `id=1` balance
- delete `id=2`
- insert `id=6`

With `--chunk-size 2`, this demonstrates:

- stale selected rows are removed when CDC updates/deletes the same primary keys
- deletes are not overwritten by older selected rows
- inserts that appear during the chunk window reach the sink through CDC

## Algorithm

The POC uses a synchronous loop:

1. Start with `last_pk = 0`.
2. Generate `low_uuid` and write it to the watermark table, also appending a `watermark` log row.
3. Select the next chunk:

   ```sql
   select * from accounts
   where id > ?
   order by id
   limit ?
   ```

4. If no rows are returned, generate and write `high_uuid` to close the watermark window, then stop.
5. Store selected chunk rows in memory as `dict[id] = row`.
6. On the first chunk only, run the fixed mutation script so its CDC events fall inside the low/high window.
7. Generate `high_uuid` and write it to the watermark table, also appending a `watermark` log row.
8. Read CDC events between the low and high watermark log positions.
9. For each CDC event in order:
   - if its `account_id` exists in the in-memory chunk, remove that chunk row
   - apply the CDC event to the sink
10. Upsert the remaining chunk rows into the sink.
11. Set `last_pk` to the maximum id from the original selected chunk.
12. Repeat.

This follows the approved POC interpretation of DBLog: watermark events delimit the log window, CDC events inside the window suppress stale selected rows, and the sink receives CDC events before remaining snapshot rows for that chunk.
Upserts make repeated delivery of the same row harmless in this demo.

## Error Handling

- `init` recreates `data/source.db` and `data/sink.db`.
- `run-demo` fails fast if required tables do not exist.
- High-level write operations use SQLite transactions.
- If the low or high watermark cannot be found in `change_log`, fail fast.
- Invalid `chunk_size` values are rejected.

## Testing

Add one focused stdlib `unittest` test:

1. Initialize fresh source and sink databases.
2. Run the demo with `chunk_size=2`.
3. Assert `sink.accounts == source.accounts`.
4. Assert the change log contains at least one `update`, one `delete`, and one `create`.

This catches the main POC failure modes: missed CDC window events, stale chunk rows overwriting newer changes, deletes being reinserted by snapshot rows, and inserts not reaching the sink.

## Scope Notes

This design intentionally keeps the first POC small. A future version can add resume support by persisting `last_pk` after each completed chunk. Real DB2 CDC and YugabyteDB output should come after the SQLite demo proves the merge algorithm.
