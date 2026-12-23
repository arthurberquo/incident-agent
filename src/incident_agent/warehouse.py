"""The data the agent works on, and the ledger that makes its actions happen only once."""

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import duckdb

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "data" / "flights.parquet"

SCHEMA = """
CREATE TABLE flights AS SELECT * FROM read_parquet('{source}');
CREATE TABLE quarantine AS SELECT * FROM flights LIMIT 0;
CREATE TABLE tickets (title VARCHAR, body VARCHAR);
CREATE TABLE ledger (key VARCHAR PRIMARY KEY, result VARCHAR);
"""


def open_warehouse(path: Path) -> duckdb.DuckDBPyConnection:
    """Open the database, creating it from the flight sample the first time."""
    connection = duckdb.connect(str(path))
    if not connection.execute("SELECT count(*) FROM duckdb_tables()").fetchone()[0]:
        connection.execute("BEGIN")
        for statement in SCHEMA.format(source=SOURCE).split(";"):
            if statement.strip():
                connection.execute(statement)
        connection.execute("COMMIT")
    return connection


def action_key(run_id: str, step: int, tool: str, arguments: dict[str, Any]) -> str:
    """Identify one action of one run. Argument order does not change the key."""
    payload = json.dumps([run_id, step, tool, arguments], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def run_once(
    connection: duckdb.DuckDBPyConnection, key: str, effect: Callable[[], dict[str, Any]]
) -> dict[str, Any]:
    """Run `effect` at most once per `key`, even if the process dies and tries again.

    - if the ledger has the key, return the stored result without calling `effect`
    - otherwise open a transaction, call `effect`, insert (key, result as JSON) in the
      ledger and commit
    - if anything fails, roll back and raise the same error. The effect is undone, and a
      later attempt with the same key can run it

    The point is the transaction. If the effect were committed before the ledger row, a
    crash between the two would repeat it. In the other order, it would be lost.
    """
    row = connection.execute("SELECT result FROM ledger WHERE key = ?", [key]).fetchone()
    if row:
        return json.loads(row[0])
    connection.execute("BEGIN")
    try:
        result = effect()
        connection.execute("INSERT INTO ledger VALUES (?, ?)", [key, json.dumps(result)])
        connection.execute("COMMIT")
    except BaseException:
        connection.execute("ROLLBACK")
        raise
    return result
