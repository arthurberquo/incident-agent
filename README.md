# Incident Agent

An agent investigates a broken data load. It asks a person before any risky action, and if
the process dies it continues without doing anything twice.

Saving the state is enough to finish, but not enough to finish right: in 4 of 29 crashes the
agent opened the same ticket twice. The ledger removes all four.

<!-- crashes:start -->
| After the crash | Finished | Same result as without a crash |
|---|---|---|
| Saved state only | 29 of 29 | 25 of 29 |
| Saved state + action ledger | 29 of 29 | 29 of 29 |
<!-- crashes:end -->

## The incident is real

For February and March 2020, the Brazilian aviation agency (ANAC) published flight files
where every timestamp is missing and every status is the text
`Microsoft.SqlServer.Dts.Pipeline.BlobColumn`, the name of an internal type of the export
tool. A pipeline that only counts rows accepts those files. The agent has to find them,
report them and move them out of the table.

## How it works

```
plan ─┬─ low risk ───────────────────┬─ act ─ reflect ─┐
      └─ high risk ─ person approves ┘                 │
  └────────────────────────────────────────────────────┘
```

1. **Plan:** Claude picks one tool with typed arguments, or finishes.
2. **Approve:** high-risk actions stop the run. The approval names one exact action, so it
   cannot be reused for another.
3. **Act:** writes go through a ledger in the same transaction as the data.
4. **Reflect:** the result joins the history the next plan reads.

[LangGraph](https://github.com/langchain-ai/langgraph) saves the state in SQLite before the
next step starts (`durability="sync"`). That is enough to continue, but not to act only
once: a step cut halfway runs again.

## How it is measured

A scripted investigation runs in its own process. The test kills it at every point, starts
it again, and compares the final tables with a run that was never killed. It does this with
and without the ledger. The script replaces Claude here, so the result is about the
machinery and not about the model's judgment.

## Decisions

| Decision | Reason |
|---|---|
| SQLite and DuckDB files, not Redis, Postgres and Celery | One process and one user. The ledger needs to share a transaction with the data, and two servers would make that harder |
| Risk is fixed in code | A model must not be able to classify its own action as safe |
| Limits on steps and tokens are in the graph | A prompt that asks for restraint is not a limit |

## Limits

- Exactly-once works because the effect and the ledger share a database. An outside service
  would need to accept an idempotency key.
- The sample has 4,000 flights per month, not the full files.
- How well Claude investigates is not measured yet.

## Run it

Needs [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest
uv run python -m evaluation.crashes       # no API key needed
```

With an Anthropic key in `.env` (see `.env.example`):

```bash
uv run python -m incident_agent           # stop it with Ctrl+C, then pass the run id
```

The model is `claude-haiku-5-5`. Set `INCIDENT_AGENT_MODEL` to try another one.

## License

Code is MIT. The flight data comes from ANAC. See [NOTICE](NOTICE).
