# yb-dblog

SQLite proof of concept for the DBLog watermark-based CDC algorithm.

The demo simulates a DB2 source and a YugabyteDB sink with local SQLite files. It shows how a chunked snapshot read can be merged with CDC events without letting stale snapshot rows overwrite newer changes.

## Quick Start

This project uses only the Python standard library.

```bash
python3 -m unittest -v
python3 -m dblog_poc init
python3 -m dblog_poc run-demo --chunk-size 2
python3 -m dblog_poc show
```

Expected final result:

```text
source
id  name  balance
--  ----  -------
1   Ada       150
3   Cy        300
4   Dee       400
5   Eli       500
6   Fay       600

sink
id  name  balance
--  ----  -------
1   Ada       150
3   Cy        300
4   Dee       400
5   Eli       500
6   Fay       600
```

## What the Demo Does

`init` creates fresh SQLite databases under `data/`:

- `data/source.db`: source `accounts`, `watermarks`, and `change_log`
- `data/sink.db`: sink `accounts`

`run-demo` processes `accounts` in primary-key chunks. During the first watermark window it applies a fixed CDC script:

- update account `1`
- delete account `2`
- create account `6`

The algorithm suppresses stale snapshot rows when matching CDC events occur in the same low/high watermark window, then writes CDC events before the remaining snapshot rows.

`show` prints the final source/sink comparison.

## Documentation

- [Solution overview](docs/solution-overview.md)
- [Original POC notes](docs/poc.md)

## Scope

This is a POC, not a production DB2 or YugabyteDB connector.

Included:

- DBLog watermark-window merge loop
- SQLite source/sink simulation
- deterministic CDC mutation script
- stdlib `unittest` coverage

Not included:

- real DB2 transaction log consumption
- real YugabyteDB output
- resume state
- leader election
- background services
