import duckdb
import pytest

from incident_agent.warehouse import action_key, open_warehouse, run_once


@pytest.fixture
def connection(tmp_path):
    connection = open_warehouse(tmp_path / "test.duckdb")
    yield connection
    connection.close()


def tickets(connection) -> int:
    return connection.execute("SELECT count(*) FROM tickets").fetchone()[0]


def add_ticket(connection) -> dict:
    connection.execute("INSERT INTO tickets VALUES ('title', 'body')")
    return {"ticket": "title"}


def test_second_call_returns_the_stored_result_without_acting(connection):
    results = [run_once(connection, "k", lambda: add_ticket(connection)) for _ in range(2)]
    assert results == [{"ticket": "title"}] * 2
    assert tickets(connection) == 1


def test_different_keys_both_run(connection):
    for key in ("a", "b"):
        run_once(connection, key, lambda: add_ticket(connection))
    assert tickets(connection) == 2


def test_failure_undoes_the_effect_and_allows_another_try(connection):
    def broken() -> dict:
        add_ticket(connection)
        raise ValueError("lost connection")

    with pytest.raises(ValueError, match="lost connection"):
        run_once(connection, "k", broken)
    assert tickets(connection) == 0
    run_once(connection, "k", lambda: add_ticket(connection))
    assert tickets(connection) == 1


def test_result_survives_a_new_connection(tmp_path):
    path = tmp_path / "test.duckdb"
    first = open_warehouse(path)
    run_once(first, "k", lambda: add_ticket(first))
    first.close()
    second = open_warehouse(path)
    assert run_once(second, "k", lambda: add_ticket(second)) == {"ticket": "title"}
    assert tickets(second) == 1
    second.close()


def test_key_ignores_argument_order_but_not_values():
    key = action_key("run", 1, "tool", {"a": 1, "b": 2})
    assert key == action_key("run", 1, "tool", {"b": 2, "a": 1})
    assert key != action_key("run", 1, "tool", {"a": 1, "b": 3})


def test_published_data_has_the_defect(connection):
    found = connection.execute(
        """SELECT load_month FROM flights GROUP BY load_month
           HAVING count(scheduled_departure) = 0 ORDER BY load_month"""
    ).fetchall()
    assert found == [("2020-02",), ("2020-03",)]
    assert isinstance(connection, duckdb.DuckDBPyConnection)
