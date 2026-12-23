"""The graph: plan, wait for approval when the action is risky, act, reflect.

LangGraph saves the state after every node, so a run continues after a crash. A node that
was interrupted halfway runs again from its start, which is why `act` goes through the
ledger: the saved state alone does not stop an action from happening twice.
"""

from collections.abc import Callable
from typing import Any, TypedDict

import duckdb
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt
from pydantic import ValidationError

from incident_agent.planner import Planner
from incident_agent.tools import TOOLS, Risk
from incident_agent.warehouse import action_key, run_once

MAX_STEPS = 15
MAX_TOKENS = 100_000


class State(TypedDict, total=False):
    run_id: str
    goal: str
    history: list[dict[str, Any]]
    tool: str | None
    arguments: dict[str, Any]
    approved: bool
    result: dict[str, Any]
    tokens: int
    summary: str
    status: str


def approval_covers(request: dict[str, Any], answer: Any) -> bool:
    """True only when a person approved exactly the action that is about to run.

    `request` has the keys "key" (the action's fingerprint), "tool" and "arguments".
    `answer` comes from outside, so do not trust its shape. It is valid when:
    - it is a dict
    - answer["approved"] is the boolean True, not "yes", 1 or another truthy value
    - answer["key"] equals request["key"]

    The key is what stops an approval for January from being used to quarantine March.
    Anything else, including a missing field, is a no.
    """
    return (
        isinstance(answer, dict)
        and answer.get("approved") is True
        and answer.get("key") == request["key"]
    )


def no_crash(point: str) -> None:
    """Default hook. The evaluation replaces it to kill the process at a chosen point."""


def build_agent(
    planner: Planner,
    connection: duckdb.DuckDBPyConnection,
    checkpointer: BaseCheckpointSaver,
    crash: Callable[[str], None] = no_crash,
    use_ledger: bool = True,
) -> CompiledStateGraph:
    """Compile the graph. `use_ledger=False` exists only to measure what the ledger prevents."""

    def plan(state: State) -> State:
        step = len(state["history"])
        if step >= MAX_STEPS or state["tokens"] >= MAX_TOKENS:
            return {"tool": None, "status": "stopped", "summary": "Stopped at the run's limit."}
        decision = planner.next(state["goal"], state["history"])
        crash(f"plan {step}")
        return {
            "tool": decision.tool,
            "arguments": decision.arguments,
            "approved": False,
            "tokens": state["tokens"] + decision.input_tokens + decision.output_tokens,
            "summary": decision.summary,
            "status": "running" if decision.tool else "finished",
        }

    def request_of(state: State) -> dict[str, Any]:
        step = len(state["history"])
        key = action_key(state["run_id"], step, state["tool"], state["arguments"])
        return {"key": key, "tool": state["tool"], "arguments": state["arguments"]}

    def approve(state: State) -> State:
        request = request_of(state)
        return {"approved": approval_covers(request, interrupt(request))}

    def act(state: State) -> State:
        step = len(state["history"])
        tool = TOOLS.get(state["tool"])
        if tool is None:
            return {"result": {"error": f"unknown tool {state['tool']}"}}
        if tool.risk is Risk.HIGH and not state["approved"]:
            return {"result": {"error": "a person rejected this action"}}
        try:
            value = tool.schema.model_validate(state["arguments"])
        except ValidationError as error:
            return {"result": {"error": f"invalid arguments: {error.error_count()} problem(s)"}}

        def effect() -> dict[str, Any]:
            result = tool.run(connection, value)
            crash(f"during {step}")
            return result

        if tool.risk is Risk.READ or not use_ledger:
            result = effect()
        else:
            result = run_once(connection, request_of(state)["key"], effect)
        crash(f"after {step}")
        return {"result": result}

    def reflect(state: State) -> State:
        step = {k: state[k] for k in ("tool", "arguments", "approved", "result")}
        crash(f"reflect {len(state['history'])}")
        return {"history": [*state["history"], step]}

    def after_plan(state: State) -> str:
        if state["tool"] is None:
            return END
        tool = TOOLS.get(state["tool"])
        return "approve" if tool and tool.risk is Risk.HIGH else "act"

    graph = StateGraph(State)
    for node in (plan, approve, act, reflect):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", after_plan, ["approve", "act", END])
    graph.add_edge("approve", "act")
    graph.add_edge("act", "reflect")
    graph.add_edge("reflect", "plan")
    return graph.compile(checkpointer=checkpointer)


def new_run(run_id: str, goal: str) -> State:
    return {"run_id": run_id, "goal": goal, "history": [], "tokens": 0, "status": "running"}


def config_for(run_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": run_id}, "recursion_limit": 5 * MAX_STEPS}
