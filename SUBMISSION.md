# HackerEarth submission packet — ContextCon (ready to paste)

Deadline (earliest official): **17 Jan 2027 09:30 PT = 18 Jan 2027 00:30 WIB**.
Registered already (26 Dec 2026) — do NOT register again; use "Submit your project".
Required: demo video <5 min link + public GitHub repo. Optional docs below.

## Title
Never Solve It Twice — multi-agent support with one shared Meko memory

## Theme
02 · Agentic support

## Short description (paste)
Support agents re-solve the same ticket forever because each agent's memory
dies with its session. Never Solve It Twice gives a fleet of agents — triage,
resolver, auditor — one shared Meko datapack. When the resolver fixes a
ticket, the resolution is stored once in Meko (`memory_add`, versioned).
When a similar ticket arrives, worded differently and handled by a different
agent, triage recalls it from Meko (`memory_search` across agent namespaces)
and answers instantly, gated by a keyword-overlap precision check so vague
matches escalate instead of auto-solving. Every miss, learn, and reuse is
written back as a decision trace, so the auditor can replay exactly why any
agent did what it did. Credentials and emails are redacted before storage.

## How we use Meko (judging: Use of Meko 30%)
- One datapack = the fleet's shared context layer on YugabyteDB via Meko MCP
  (`https://mcp.mekodata.ai/mcp`, `datapack_id` per call, Bearer key).
- `memory_add`: versioned resolutions + decision traces with metadata.
- `memory_search`: cross-agent semantic/keyword/entity recall of prior fixes.
- `memory_get_all`: auditor replay of the trace trail.
- `conversation_create`/`conversation_add_message`: every ticket turn captured
  (seeded idempotent); Meko extracts durable facts from saved turns.
- `knowledgebase_search`: governed runbook answers first-time tickets.
- `context_search`: memory + knowledge + conversation buckets in one call.
- `artifact_put`: auditor publishes the eval report for cross-agent fetch.
- `selflearning_status`: weak-search to-dos close the learning loop.
  (Rubric: conversations, memory, learning, knowledge, artifacts, decision
  tracing — all six, shared across triage/resolver/auditor namespaces.)
- Official contracts honoured: `memory_get_all` paged to `total_pages`
  (complete audit), error-shaped responses raise instead of reading as
  empty, `artifact_put` SHA-256 verified against bytes sent.
- Learn from people (theme brief): human feedback on a reuse is traced;
  a rejected reuse is versioned over by the next human fix.
- Local SQLite pack with the identical interface exists only so tests/demo
  run offline; it is not the submission's context layer.

## Architecture
triage-1/2 --handle()--> recall_similar (Meko memory_search + precision gate)
   | miss                     | hit
   v                          v
resolver-1 --resolve()--> memory_add (versioned)   answer + trace(reuse)
auditor-1  --audit()----> memory_get_all traces (miss/learn/reuse, ordered)

## Metrics (honest, synthetic local benchmark — eval.py)
- Paraphrase recall: 12/12 repeat tickets recalled by a different agent.
- False positives: 0/6 unrelated tickets.
- Escalations avoided: 12/12 repeats; resolver calls 12 -> 0 (180 resolver-
  minutes per 12 repeats at a labelled 15 min/ticket assumption).
- Caveat: paraphrases share keywords; this bounds the local gate. Live Meko
  semantic numbers to be added after datapack wiring, before submit.

## Links
- Repo: https://github.com/garrs27/contextcon-never-solve-twice
- Demo video: <PASTE LINK after recording VIDEO_SCRIPT.md, under 5:00>

## Pre-submit checklist (all must be true, no exceptions)
- [ ] Meko account + datapack created; MEKO_API_KEY/MEKO_DATAPACK_ID wired
- [ ] runbook.md uploaded to datapack knowledge base (portal), knowledge-hit verified
- [ ] Live proof captured: memory_add then memory_search hit from 2nd agent
      (screenshot/terminal in video; key never visible)
- [ ] Video <5:00, link opens incognito, shows live Meko datapack
- [ ] Repo public, README setup works from clean clone, no secrets in history
- [ ] Submit on HackerEarth, screenshot confirmation, save in sub file
- [ ] After submit: share project link for People's Choice ($1,000 community
      vote) — genuine sharing only, no fake/bought votes
