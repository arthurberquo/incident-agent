"""Kill the agent at every point of a run, restart it, and compare with an untouched run.

    uv run python -m evaluation.crashes

No API key needed: the decisions are scripted, so only the machinery is under test.
"""

import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from evaluation.scenario import kill_points

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "evaluation" / "results" / "crashes.json"
START, END = "<!-- crashes:start -->", "<!-- crashes:end -->"
PARALLEL_RUNS = 4


def run_scenario(folder: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "evaluation.scenario", folder, *arguments]
    return subprocess.run(command, capture_output=True, text=True, cwd=ROOT, timeout=60)


def finish(folder: str, *arguments: str) -> dict:
    process = run_scenario(folder, *arguments)
    if process.returncode:
        raise RuntimeError(process.stderr[-2000:])
    return json.loads(process.stdout.splitlines()[-1])


def crash_and_resume(point: str, ledger: bool) -> dict:
    extra = [] if ledger else ["--no-ledger"]
    with tempfile.TemporaryDirectory() as folder:
        killed = run_scenario(folder, "--kill-at", point, *extra)
        if killed.returncode != 9:
            raise RuntimeError(f"the process was not killed at {point!r}: {killed.stderr[-2000:]}")
        return finish(folder, *extra)


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        expected = finish(folder)
    points = kill_points()
    cases = [(point, ledger) for ledger in (False, True) for point in points]
    with ThreadPoolExecutor(PARALLEL_RUNS) as pool:
        outcomes = list(pool.map(lambda case: crash_and_resume(*case), cases))

    lines = ["| After the crash | Finished | Same result as without a crash |", "|---|---|---|"]
    report = {"expected": expected, "kill_points": len(points), "different": {}}
    for ledger, label in ((False, "Saved state only"), (True, "Saved state + action ledger")):
        found = [
            (point, outcome)
            for (point, used), outcome in zip(cases, outcomes, strict=True)
            if used is ledger
        ]
        different = {point: outcome for point, outcome in found if outcome != expected}
        finished = sum(outcome["status"] == "finished" for _, outcome in found)
        report["different"][label] = different
        same = len(points) - len(different)
        lines.append(f"| {label} | {finished} of {len(points)} | {same} of {len(points)} |")
    table = "\n".join(lines)

    RESULTS.parent.mkdir(exist_ok=True)
    RESULTS.write_text(json.dumps(report, indent=2) + "\n")
    readme = (ROOT / "README.md").read_text()
    before, rest = readme.split(START, 1)
    (ROOT / "README.md").write_text(f"{before}{START}\n{table}\n{END}{rest.split(END, 1)[1]}")
    print(table)


if __name__ == "__main__":
    main()
