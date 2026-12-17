# Step 1 report, 17 December 2026: answers without a forecast

**Written for:** Zaina. **State:** finished and tested, waits for your review. Not committed (last commit `096c8c9`).

## Result

- Details of the correction: `docs/AGENT_ARCHITECTURE.md` section 3.1. Changed code: `assistant/agent.py`, `evidence.py`, `guard.py`, `prompt.py`, `mcp_server/tools/point_query.py`. New tests: `tests/test_no_forecast.py`.
- **Causes:** the argument check deleted `rain_mode = "none"` as if it were empty; after `no_forecast` the agent tried nothing else.
- **Tests:** 968 of 968 with the files, 968 of 968 with PostGIS without fallback.
- **Live check with Qwen, no forecast for 18 December:** the 13 affected development questions pass the automatic score (before: 3 of 13). Two small changes followed (the sentence about rankings; facts are no longer repeated when only a rain sentence was removed). They were checked with new questions, not with the 13 again.
- **To approve:** the `no_forecast` error of `point_query` now also holds the susceptibility of the place.

## Remaining work (times of people are rough guesses)

| Task | Claude | People |
| --- | --- | --- |
| Review of step 1; correct K02 and K07 | 15 min | Zaina 20 min |
| pgvector: compiler (3 to 7 GB) and build | 20 min + download | Zaina 20 min, administrator |
| pgvector: tables, loading, search, tests | 40 min | Basmala 30 min |
| Embedding evaluation, MiniLM and e5-base | – | Basmala 2 to 4 h |
| PCBS data into the database | 10 min | Basmala 15 min to agree |
| PCBS age, housing and enrolment data | 15 min to check | Basmala 2 to 4 h |
| Forecast refresh and daily schedule | 10 min | Zaina 10 min |
| H9 rule, merge, connect the interface | 45 min | both 1 h |
| PostGIS on Basmala's laptop | 10 min | Basmala 1 h |
| README and setup guide | 15 min | both 20 min |
| Confirm the QGIS evidence | – | Zaina 30 min |
| Freeze and final development run | 40 min | – |
| 30 acceptance and 12 blind questions | 20 min | both 2 h |

The time for pgvector is not decided; if it belongs to the final system it must come before the freeze. The 12 blind questions are ready and stay confidential until then.

**Without Basmala:** K02 and K07, compiler and pgvector build, forecast refresh and schedule, drafts of README and setup guide, check of the QGIS evidence.
**With Basmala** (latest commit `e7a4e48`, not merged): H9 rule, merge and interface, agreement on PCBS and document tables, embedding choice and retrieval, missing PCBS tables, code 12410000, PostgreSQL on Basmala's laptop.
