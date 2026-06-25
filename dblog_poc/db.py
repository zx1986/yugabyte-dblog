from __future__ import annotations

import sqlite3
from pathlib import Path
from uuid import uuid4


DATA_DIR = Path("data")
SOURCE_DB = DATA_DIR / "source.db"
SINK_DB = DATA_DIR / "sink.db"

SEED_ACCOUNTS = [
    (1, "Ada", 100),
    (2, "Ben", 200),
    (3, "Cy", 300),
    (4, "Dee", 400),
    (5, "Eli", 500),
]


def connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def reset_demo(source_path: Path = SOURCE_DB, sink_path: Path = SINK_DB) -> None:
    source_path.parent.mkdir(parents=True, exist_ok=True)
    for path in (source_path, sink_path):
        if path.exists():
            path.unlink()

    with connect(source_path) as source, connect(sink_path) as sink:
        create_source_schema(source)
        create_sink_schema(sink)
        seed_source(source)


def create_source_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        create table accounts(
          id integer primary key,
          name text not null,
          balance integer not null
        );

        create table watermarks(
          id integer primary key,
          value text not null
        );

        insert into watermarks(id, value) values (1, '');

        create table change_log(
          seq integer primary key autoincrement,
          kind text not null,
          account_id integer,
          name text,
          balance integer,
          watermark_value text
        );
        """
    )


def create_sink_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        create table accounts(
          id integer primary key,
          name text not null,
          balance integer not null
        );
        """
    )


def seed_source(conn: sqlite3.Connection) -> None:
    conn.executemany(
        "insert into accounts(id, name, balance) values (?, ?, ?)",
        SEED_ACCOUNTS,
    )


def ensure_schema(conn: sqlite3.Connection, table: str) -> None:
    row = conn.execute(
        "select name from sqlite_master where type = 'table' and name = ?",
        (table,),
    ).fetchone()
    if row is None:
        raise RuntimeError("demo databases are missing; run `python -m dblog_poc init` first")


def read_accounts(conn: sqlite3.Connection) -> list[tuple[int, str, int]]:
    rows = conn.execute(
        "select id, name, balance from accounts order by id"
    ).fetchall()
    return [(row["id"], row["name"], row["balance"]) for row in rows]


def read_chunk(conn: sqlite3.Connection, last_pk: int, chunk_size: int) -> list[sqlite3.Row]:
    return conn.execute(
        """
        select id, name, balance from accounts
        where id > ?
        order by id
        limit ?
        """,
        (last_pk, chunk_size),
    ).fetchall()


def write_watermark(conn: sqlite3.Connection) -> str:
    value = str(uuid4())
    with conn:
        conn.execute("update watermarks set value = ? where id = 1", (value,))
        conn.execute(
            "insert into change_log(kind, watermark_value) values ('watermark', ?)",
            (value,),
        )
    return value


def watermark_seq(conn: sqlite3.Connection, value: str) -> int:
    row = conn.execute(
        "select seq from change_log where kind = 'watermark' and watermark_value = ?",
        (value,),
    ).fetchone()
    if row is None:
        raise RuntimeError(f"watermark not found in change_log: {value}")
    return row["seq"]


def cdc_events_between(conn: sqlite3.Connection, low_uuid: str, high_uuid: str) -> list[sqlite3.Row]:
    low_seq = watermark_seq(conn, low_uuid)
    high_seq = watermark_seq(conn, high_uuid)
    return conn.execute(
        """
        select seq, kind, account_id, name, balance
        from change_log
        where seq > ? and seq < ? and kind in ('create', 'update', 'delete')
        order by seq
        """,
        (low_seq, high_seq),
    ).fetchall()


def apply_demo_mutations(conn: sqlite3.Connection) -> None:
    with conn:
        conn.execute("update accounts set balance = ? where id = ?", (150, 1))
        conn.execute(
            """
            insert into change_log(kind, account_id, name, balance)
            values ('update', 1, 'Ada', 150)
            """
        )

        conn.execute("delete from accounts where id = ?", (2,))
        conn.execute(
            "insert into change_log(kind, account_id) values ('delete', 2)"
        )

        conn.execute(
            "insert into accounts(id, name, balance) values (?, ?, ?)",
            (6, "Fay", 600),
        )
        conn.execute(
            """
            insert into change_log(kind, account_id, name, balance)
            values ('create', 6, 'Fay', 600)
            """
        )


def apply_cdc_event(sink: sqlite3.Connection, event: sqlite3.Row) -> None:
    if event["kind"] == "delete":
        sink.execute("delete from accounts where id = ?", (event["account_id"],))
        return
    sink.execute(
        """
        insert into accounts(id, name, balance) values (?, ?, ?)
        on conflict(id) do update set
          name = excluded.name,
          balance = excluded.balance
        """,
        (event["account_id"], event["name"], event["balance"]),
    )


def upsert_account(sink: sqlite3.Connection, account: sqlite3.Row | tuple[int, str, int]) -> None:
    if isinstance(account, sqlite3.Row):
        values = (account["id"], account["name"], account["balance"])
    else:
        values = account
    sink.execute(
        """
        insert into accounts(id, name, balance) values (?, ?, ?)
        on conflict(id) do update set
          name = excluded.name,
          balance = excluded.balance
        """,
        values,
    )


def change_kinds(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("select distinct kind from change_log").fetchall()
    return {row["kind"] for row in rows}
