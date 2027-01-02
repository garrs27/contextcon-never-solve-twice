# Demo video script — under 5 minutes (target 4:30)

Record terminal + Meko portal side by side. API key NEVER on screen
(export it before recording; clear scrollback). Narrate in English.

| Time | Screen | Narration |
|---|---|---|
| 0:00–0:30 | Title slide / README | "Every support fleet solves the same ticket a hundred times, because each agent forgets. Never Solve It Twice gives three agents — triage, resolver, auditor — one shared memory in Meko." |
| 0:30–1:00 | Architecture in SUBMISSION.md | "One datapack on YugabyteDB over Meko's MCP endpoint: memory, conversations, knowledge base, artifacts, self-learning and decision traces — all six context layers, shared by three agents." |
| 1:00–1:45 | Terminal: handle() ticket 1 (live Meko) | "First time we see this login ticket, triage misses and escalates. The resolver fixes it and stores the resolution once, versioned, in the datapack." Show memory_add + Meko portal memory appearing. |
| 1:45–2:45 | Terminal: same issue, different wording, triage-2 | "Now the same problem, worded differently, handled by a different agent. Meko recalls the fix semantically; our precision gate confirms the overlap, and triage answers instantly — no resolver, no re-solving." |
| 2:45–3:15 | Terminal: unrelated ticket | "An unrelated ticket still misses and escalates. Shared memory must never mean confident wrong answers." |
| 3:15–3:50 | audit() output + portal traces, then feedback() | "The auditor replays miss, learn, reuse in order, publishes the report as a hash-verified artifact, and self-learning shows what searches still miss. A human can reject a reuse — that correction is traced and versions over the bad fix. Credentials are redacted before storage." |
| 3:50–4:30 | eval.py + repo | "On our synthetic benchmark, twelve of twelve paraphrased repeats recalled, zero false positives. Code is public, standard library only, tests include a mock-Meko contract. If one agent fixed it yesterday, every agent knows it today." |

Fallback if live Meko is down at record time: record local demo, say so
on camera, and re-record the 1:00–2:45 segment against live Meko before
submitting — judges score Use of Meko at 30%, a local-only video forfeits it.
