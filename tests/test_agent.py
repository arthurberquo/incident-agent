import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from incident_agent.agent import MAX_STEPS, approval_covers, build_agent, config_for, new_run
from incident_agent.planner import Decision, ScriptedPlanner
from incident_agent.warehouse import open_warehouse

REQUEST = {"key": "abc", "tool": "quarantine_month", "arguments": {"month": "2020-02"}}
QUARANTINE = Decision(tool="quarantine_month", arguments={"month": "2020-02"})
DONE = Decision(summary="done")
CONFIG = config_for("run")


def test_exact_approval_is_accepted():
    assert approval_covers(REQUEST, {"approved": True, "key": "abc"}) is True


@pytest.mark.parametrize(
    "answer",
    [
        {"approved": False, "key": "abc"},
        {"approved": True, "key": "other action"},
        {"approved": True},
        {"approved": "yes", "key": "abc"},
        {"approved": 1, "key": "abc"},
        {"key": "abc"},
        True,
        None,
        "yes",
    ],
)
def test_anything_else_is_a_no(answer):
    assert approval_covers(REQUEST, answer) is False


@pytest.fixture
def connection(tmp_path):
    connection = open_warehouse(tmp_path / "test.duckdb")
    yield connection
    connection.close()


def start(connection, *decisions: Decision):
    agent = build_agent(ScriptedPlanner(list(decisions)), connection, InMemorySaver())
    return agent, agent.invoke(new_run("run", "goal"), CONFIG)


def quarantined(connection) -> int:
    return connection.execute("SELECT count(*) FROM quarantine").fetchone()[0]


def test_risky_action_waits_for_a_person(connection):
    agent, _ = start(connection, QUARANTINE, DONE)
    pending = agent.get_state(CONFIG).interrupts
    assert pending[0].value["arguments"] == {"month": "2020-02"}
    assert quarantined(connection) == 0


@pytest.mark.parametrize(("approved", "rows"), [(True, 4000), (False, 0)])
def test_the_answer_decides(connection, approved, rows):
    agent, _ = start(connection, QUARANTINE, DONE)
    key = agent.get_state(CONFIG).interrupts[0].value["key"]
    state = agent.invoke(Command(resume={"approved": approved, "key": key}), CONFIG)
    assert state["status"] == "finished"
    assert quarantined(connection) == rows


@pytest.mark.parametrize(
    "decision",
    [Decision(tool="drop_everything"), Decision(tool="status_values", arguments={"month": "x"})],
)
def test_bad_call_becomes_a_result_the_planner_can_read(connection, decision):
    _, state = start(connection, decision, DONE)
    assert "error" in state["history"][0]["result"]
    assert state["status"] == "finished"


def test_run_stops_at_the_step_limit(connection):
    _, state = start(connection, *[Decision(tool="summarize_months")] * (MAX_STEPS + 1))
    assert (state["status"], len(state["history"])) == ("stopped", MAX_STEPS)
