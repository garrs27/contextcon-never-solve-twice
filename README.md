# Never Solve It Twice — ContextCon (Yugabyte / Meko)

Theme 02 · Agentic support. If one agent fixed it yesterday, every agent knows it today.

Three agents (triage, resolver, auditor) share **one governed memory**: resolutions
are stored once in a datapack, recalled by fingerprint when a similar ticket arrives
— even worded differently, even handled by a different agent — and every decision
leaves a trace, so "why did the agent do that?" is one `audit()` call.

## Memory layer
- **Meko** (submission target): set `MEKO_MCP_URL` (+ `MEKO_TOKEN`) and
  `MekoDatapack` talks to Meko's single MCP endpoint (`memory_store`,
  `memory_recall`, `trace_record`, `trace_list`).
- **Local fallback**: `LocalDatapack` (SQLite) implements the identical interface,
  so the demo and tests run anywhere with zero setup. Swapping to Meko is
  configuration, not a rewrite.

## Run
```bash
python3 app.py            # demo: miss -> learn -> other agent reuses -> audit trail
cd tests && python3 -m pytest -q
```
No dependencies beyond the Python 3 standard library.

## Status
Prototype built 1 Jan 2027. HackerEarth registration done (garrfreelance).
Remaining: Meko free-account signup + wire live endpoint, demo video <5 min,
submit before 17 Jan 2027 09:30 PT (18 Jan 00:30 WIB). MIT licence.
