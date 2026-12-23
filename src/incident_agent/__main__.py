"""Investigate the flight loads with Claude, asking before every risky action.

uv run python -m incident_agent            # new run
uv run python -m incident_agent RUN_ID     # continue one that stopped
"""

import json
import sys
import uuid

from dotenv import load_dotenv
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from incident_agent.agent import build_agent, config_for, new_run
from incident_agent.planner import ClaudePlanner
from incident_agent.warehouse import ROOT, open_warehouse

GOAL = "Find the monthly loads that cannot be used for delay analysis, and contain the problem."


def main() -> None:
    load_dotenv()
    run_id = sys.argv[1] if len(sys.argv) > 1 else uuid.uuid4().hex[:8]
    folder = ROOT / ".cache"
    folder.mkdir(exist_ok=True)
    config = config_for(run_id)
    with SqliteSaver.from_conn_string(str(folder / "runs.sqlite")) as checkpointer:
        agent = build_agent(
            ClaudePlanner(), open_warehouse(folder / f"{run_id}.duckdb"), checkpointer
        )
        started = agent.get_state(config).values
        print(f"run {run_id}")
        # None continues from the last saved step instead of starting again.
        state = agent.invoke(None if started else new_run(run_id, GOAL), config, durability="sync")
        while pending := agent.get_state(config).interrupts:
            request = pending[0].value
            print(f"\nApprove {request['tool']} {json.dumps(request['arguments'])}?")
            approved = input("Type yes to approve: ").strip().lower() == "yes"
            answer = {"approved": approved, "key": request["key"]}
            state = agent.invoke(Command(resume=answer), config, durability="sync")
    for number, step in enumerate(state["history"], 1):
        print(f"{number}. {step['tool']} {json.dumps(step['arguments'])}")
        print(f"   {json.dumps(step['result'], default=str)[:300]}")
    print(f"\n{state['status']}: {state['summary']}")


if __name__ == "__main__":
    main()
