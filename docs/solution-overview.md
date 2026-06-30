# yb-dblog: DBLog SQLite POC

## Problem

Copying a live database table usually requires two streams of information:

- a snapshot of existing rows
- CDC events that happen while the snapshot is being read

If those streams are merged naively, stale snapshot rows can overwrite newer CDC changes. For example, a chunk select may read account `2`, then account `2` may be deleted before that chunk is written to the sink. Writing the selected row after the delete would resurrect stale data.

DBLog solves this by writing low and high watermarks into the source transaction log. The watermarks define the CDC window for each chunk. CDC events inside that window suppress matching rows from the selected chunk before the chunk is written downstream.

## Solution

This repository implements a small Python POC of the DBLog merge algorithm using SQLite files.

```text
+---------------------------------------------------------+
|                      yb-dblog POC                       |
|                                                         |
|  +----------------------+      +----------------------+ |
|  | source.db            |      | sink.db              | |
|  |                      |      |                      | |
|  | accounts             |      | accounts             | |
|  | watermarks           |      |                      | |
|  | change_log           |      |                      | |
|  +----------+-----------+      +----------^-----------+ |
|             |                             |             |
|             | low watermark               |             |
|             | chunk select                |             |
|             | demo CDC mutations          |             |
|             | high watermark              |             |
|             v                             |             |
|      +------------------------------------+------+      |
|      | DBLog loop                                |      |
|      | - read CDC between low/high watermarks    |      |
|      | - remove stale rows from selected chunk   |      |
|      | - apply CDC events                        |      |
|      | - upsert remaining snapshot rows          |      |
|      +-------------------------------------------+      |
+---------------------------------------------------------+
```

The POC keeps the system intentionally small:

- one table: `accounts(id, name, balance)`
- one deterministic mutation script
- no external dependencies
- no real DB2 or YugabyteDB connections

## Components

### 1. CLI

The CLI is implemented with `argparse`.

```bash
python3 -m dblog_poc init
python3 -m dblog_poc run-demo --chunk-size 2
python3 -m dblog_poc show
```

`init` resets the local demo databases.

`run-demo` executes the DBLog chunk loop.

`show` prints source and sink rows so the final state can be inspected directly.

### 2. Source SQLite Database

`data/source.db` simulates a DB2 source.

Tables:

```sql
accounts(id integer primary key, name text not null, balance integer not null)
watermarks(id integer primary key, value text not null)
change_log(seq integer primary key autoincrement, kind, account_id, name, balance, watermark_value)
```

`accounts` is the source table being copied.

`watermarks` holds one row. Updating it appends a synthetic watermark event to `change_log`.

`change_log` simulates source CDC. It contains both data changes and watermark events.

### 3. Sink SQLite Database

`data/sink.db` simulates the YugabyteDB sink.

```sql
accounts(id integer primary key, name text not null, balance integer not null)
```

CDC `create` and `update` events are applied as upserts. CDC `delete` events delete matching sink rows.

### 4. DBLog Loop

The merge loop lives in `dblog_poc/algorithm.py`.

For each chunk:

1. Write a low watermark to the source log.
2. Select the next source chunk by primary key.
3. In the first chunk only, apply the demo CDC script:
   - update `id=1` balance to `150`
   - delete `id=2`
   - create `id=6`
4. Write a high watermark to the source log.
5. Read CDC events between the low and high watermark log positions.
6. Remove any selected chunk row whose primary key appears in that CDC window.
7. Apply CDC events to the sink.
8. Upsert the remaining selected chunk rows into the sink.

The key rule is that CDC events win over snapshot rows inside the same watermark window.

## Data Flow

### Initialize

```text
python3 -m dblog_poc init
  -> recreate data/source.db and data/sink.db
  -> seed source accounts 1..5
  -> leave sink empty
```

### Run Demo

```text
python3 -m dblog_poc run-demo --chunk-size 2
  -> process account chunks
  -> write low/high watermark events
  -> apply deterministic CDC changes
  -> suppress stale selected rows
  -> merge CDC and snapshot rows into sink
```

With chunk size `2`, the demo processes three chunks and three CDC events. Four snapshot rows are upserted after stale-row suppression.

### Inspect Results

```text
python3 -m dblog_poc show
  -> print source accounts
  -> print sink accounts
```

The final source and sink rows should match:

```text
[(1, 'Ada', 150), (3, 'Cy', 300), (4, 'Dee', 400), (5, 'Eli', 500), (6, 'Fay', 600)]
```

## Testing

The test suite uses only `unittest`.

```bash
python3 -m unittest -v
```

The end-to-end test creates temporary SQLite databases, runs the demo with `chunk_size=2`, and asserts:

- source accounts equal sink accounts
- three CDC events were applied
- at least one chunk and one snapshot row were processed
- the source log contains `create`, `update`, and `delete`

## Non-Goals

This POC does not include:

- real DB2 log reading
- real YugabyteDB writes
- resume state or retry handling
- leader election
- concurrent workers
- schema discovery or user-defined tables

Those belong after the SQLite POC proves the merge algorithm.

## Future Work

The next useful step is resume support: persist the last completed chunk boundary after each chunk, then restart from that boundary after interruption. Real DB2 CDC and YugabyteDB output should come after that algorithmic path is stable.
