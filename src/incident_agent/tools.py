"""Tools with typed inputs. Each one declares its risk; the agent cannot change it."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import duckdb
from pydantic import BaseModel, Field

MONTH = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="Load month, such as 2020-01")


class Risk(StrEnum):
    READ = "read"
    WRITE = "write"
    HIGH = "high"


class NoInput(BaseModel):
    pass


class MonthInput(BaseModel):
    month: str = MONTH


class TicketInput(BaseModel):
    title: str = Field(min_length=5, max_length=120)
    body: str = Field(min_length=10, max_length=2000)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: type[BaseModel]
    risk: Risk
    run: Callable[[duckdb.DuckDBPyConnection, Any], dict[str, Any]]


def _rows(connection: duckdb.DuckDBPyConnection, sql: str, *parameters: Any) -> list[dict]:
    cursor = connection.execute(sql, list(parameters))
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def _summarize(connection: duckdb.DuckDBPyConnection, _: NoInput) -> dict[str, Any]:
    return {
        "months": _rows(
            connection,
            """SELECT load_month, count(*) AS rows, count(scheduled_departure) AS with_schedule,
                      count(actual_departure) AS with_departure
               FROM flights GROUP BY load_month ORDER BY load_month""",
        )
    }


def _status_values(connection: duckdb.DuckDBPyConnection, value: MonthInput) -> dict[str, Any]:
    return {
        "status_values": _rows(
            connection,
            """SELECT status, count(*) AS rows FROM flights WHERE load_month = ?
               GROUP BY status ORDER BY rows DESC, status LIMIT 10""",
            value.month,
        )
    }


def _open_ticket(connection: duckdb.DuckDBPyConnection, value: TicketInput) -> dict[str, Any]:
    connection.execute("INSERT INTO tickets VALUES (?, ?)", [value.title, value.body])
    return {"ticket": value.title}


def _quarantine(connection: duckdb.DuckDBPyConnection, value: MonthInput) -> dict[str, Any]:
    connection.execute(
        "INSERT INTO quarantine SELECT * FROM flights WHERE load_month = ?", [value.month]
    )
    moved = connection.execute(
        "DELETE FROM flights WHERE load_month = ? RETURNING 1", [value.month]
    ).fetchall()
    return {"month": value.month, "rows_moved": len(moved)}


TOOLS = {
    tool.name: tool
    for tool in (
        Tool(
            "summarize_months",
            "Count rows and filled timestamps per load month",
            NoInput,
            Risk.READ,
            _summarize,
        ),
        Tool(
            "status_values",
            "List the flight status values of one month",
            MonthInput,
            Risk.READ,
            _status_values,
        ),
        Tool(
            "open_ticket",
            "Open a ticket for the data team",
            TicketInput,
            Risk.WRITE,
            _open_ticket,
        ),
        Tool(
            "quarantine_month",
            "Move every row of one month out of the flights table",
            MonthInput,
            Risk.HIGH,
            _quarantine,
        ),
    )
}
