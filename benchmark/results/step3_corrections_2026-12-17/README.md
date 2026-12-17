# Live development answers after the three scientific corrections (17 December 2026)

Real model Qwen3.5-4B (Ollama), MCP server over stdio, Basmala's index of 253 passages in a test copy, files store.
Questions: development questions only (E, A, R, V and the known K, D, N questions). They were used to find and check the
corrections, so they are **not an independent test**. No acceptance question and no blind question was used.

| File | When | Questions |
| --- | --- | --- |
| `live_round1.jsonl` | after the first version of the rules | E1-E5, A1-A3 |
| `live_round2.jsonl` | after the citation, excerpt and definition rules | 16 questions |
| `live_round3.jsonl` | after the last two rules (direct runoff, concept in the quoted sentence) | R3, E5, R1, E3 |

Each line: question, final text, status, `answers_question`, removed sentences with the reason, seconds.
What they show is summarised in `docs/AGENT_ARCHITECTURE.md` section 3.2 and in the integration report.
