"""One scripted investigation, run in its own process so that it can really be killed.

python -m evaluation.scenario FOLDER [--kill-at POINT] [--no-ledger]
"""

import argparse
import json
import os
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from incident_agent.agent import build_agent, config_for, new_run
from incident_agent.planner import Decision, ScriptedPlanner
from incident_agent.warehouse import open_warehouse

RUN_ID = "scenario"
BROKEN = ("2020-02", "2020-03")


def script() -> list[Decision]:
    decisions = [Decision(tool="summarize_months")]
    for month in BROKEN:
        ticket = {
            "title": f"Unusable load {month}",
            "body": "Every schedule is empty and the status is a type name.",
        }
        decisions += [
            Decision(tool="status_values", arguments={"month": month}),
            Decision(tool="open_ticket", arguments=ticket),
            Decision(tool="quarantine_month", arguments={"month": month}),
        ]
    return [*decisions, Decision(summary="Two months were contained.")]


def kill_points() -> list[str]:
    steps = script()
    points = [f"plan {i}" for i in range(len(steps))]
    for i in range(len(steps) - 1):
        points += [f"during {i}", f"after {i}", f"reflect {i}"]
    return points


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--kill-at")
    parser.add_argument("--no-ledger", action="store_true")
    options = parser.parse_args()

    def crash(point: str) -> None:
        if point == options.kill_at:
            os._exit(9)  # no cleanup, no exception handlers: the closest to a power cut

    connection = open_warehouse(options.folder / "warehouse.duckdb")
    config = config_for(RUN_ID)
    with SqliteSaver.from_conn_string(str(options.folder / "runs.sqlite")) as checkpointer:
        agent = build_agent(
            ScriptedPlanner(script()),
            connection,
            checkpointer,
            crash,
            use_ledger=not options.no_ledger,
        )
        started = agent.get_state(config).values
        state = agent.invoke(
            None if started else new_run(RUN_ID, "contain broken loads"), config, durability="sync"
        )
        while pending := agent.get_state(config).interrupts:
            answer = {"approved": True, "key": pending[0].value["key"]}
            state = agent.invoke(Command(resume=answer), config, durability="sync")

    def count(sql: str) -> int:
        return connection.execute(sql).fetchone()[0]

    print(
        json.dumps(
            {
                "status": state["status"],
                "steps": len(state["history"]),
                "flights": count("SELECT count(*) FROM flights"),
                "quarantine": count("SELECT count(*) FROM quarantine"),
                "tickets": count("SELECT count(*) FROM tickets"),
            }
        )
    )


if __name__ == "__main__":
    main()
