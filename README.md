# Never Solve It Twice — ContextCon (Yugabyte / Meko)

Theme 02 · Agentic support. **If one agent fixed it yesterday, every agent
knows it today.**

Support fleets re-solve the same ticket forever because each agent's memory
dies with its session. Here three agents — **triage, resolver, auditor** —
share **one Meko datapack**: a resolution learned by any agent is recalled
by every other agent (even worded differently), and every decision leaves a
trace, so "why did the agent do that?" is one `audit()` call.

## How Meko is used (the context layer, not a side cache)
- `memory_add` — resolver stores each resolution once, as a versioned JSON
  payload (`kind/key/value/agent/version`) with metadata, in the shared datapack.
- `memory_search` — triage recalls by meaning (Meko semantic + keyword +
  entity ranking across agent namespaces); a keyword-overlap precision gate
  in our code decides auto-solve vs escalate, so a vague semantic neighbour
  never silently answers a ticket.
- `memory_add` (kind=trace) + `memory_get_all` — miss / learn / reuse /
  feedback decision traces the auditor replays in order.
- `conversation_create` + `conversation_add_message` — every ticket turn is
  captured (seeded, so retries never double-store); Meko extracts durable
  facts from saved turns server-side.
- `knowledgebase_search` — first-time tickets fall back to governed docs
  (`runbook.md`, uploaded to the datapack knowledge base) before escalating.
- `context_search` — one call across memory + knowledge base + conversations,
  buckets kept separate. `artifact_put` — the auditor publishes the eval
  report as a content-addressed artifact other agents can fetch.
- `selflearning_status` — what the datapack's searches are missing, so weak
  recall becomes a to-do, not a silent failure.
- One MCP endpoint for every datapack: `https://mcp.mekodata.ai/mcp`,
  selected per call with `datapack_id`; Bearer API key + User-Agent headers
  as Meko Cloud requires. MCP `initialize` handshake, session id, SSE or
  JSON responses, and loud `MekoError` on tool/HTTP errors are handled.

Governance built in: credentials and emails are redacted **before** anything
is stored in shared memory; resolutions are versioned (latest wins, history
kept); malformed records can never crash recall. Adapter honours Meko's
official contracts: `memory_get_all` is paged to `total_pages` (audit never
silently truncates), an error-shaped response is a loud failure — never an
"empty" search — and `artifact_put` verifies the returned SHA-256 against
the bytes sent. **Learn from people:** a human confirms or rejects a reuse
(`feedback()`); a rejection is traced and the next human fix versions over
the bad resolution, so the fleet learns from corrections, not just tickets.

## Run
```bash
python3 app.py     # demo: miss -> learn -> other agent reuses -> audit trail
python3 eval.py    # synthetic paraphrase-recall benchmark
python3 run_tests.py   # 16 tests incl. mock-Meko full-context contract (stdlib, no pytest)
```
No dependencies beyond the Python 3 standard library.

## Run against live Meko
1. Free account at https://cloud.mekodata.ai, create a datapack.
2. Settings > API Keys > Generate (shown once; keep it out of git).
3. ```bash
   export MEKO_API_KEY=mko_tkn_...        # never commit this
   export MEKO_DATAPACK_ID=<datapack id>  # or datapack name
   python3 -c "from app import MekoDatapack, SupportFleet; f=SupportFleet(MekoDatapack()); print(f.handle('login broken after password reset'))"
   ```
Without the key, `LocalDatapack` (SQLite, identical interface) runs the demo
and tests offline. It is a development fallback — the submission's context
layer is Meko.

## Measured (local, synthetic — labelled honestly)
`eval.py`: 12/12 paraphrased repeat tickets recalled by a different agent,
0/6 unrelated tickets falsely matched; resolver calls on repeats 12 -> 0
(180 resolver-minutes per 12 repeats at a labelled 15 min/ticket assumption). Paraphrases share keywords, so this
bounds the local keyword gate, not Meko semantic recall; rerun after wiring
the live datapack.

## Status
HackerEarth registered. Remaining before 17 Jan 2027 09:30 PT
(18 Jan 00:30 WIB): Meko free-account signup + live wiring verification,
demo video <5 min (script in `VIDEO_SCRIPT.md`), HackerEarth submission
(packet in `SUBMISSION.md`). MIT licence.
