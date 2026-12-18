# Remaining tasks

**Status:** draft, 18 December 2026. **Written for:** Zaina and Basmala. Discussion: Sunday 20 December.
Order: review of the integration → freeze → acceptance and blind questions → report and slides.

## Done on 18 December

Reviewed and committed (`802dd4c`):

- Questions about a flood happening get no "yes" or "no" any more (`docs/AGENT_ARCHITECTURE.md`, section 3.3).
- `pcbs_indicator` can read PostgreSQL. All 8,221 values equal the CSV file, which stays the default and the named fallback (`docs/DATABASE.md`).
- The 11 spatial references were calculated a third time, without QGIS and without project code: all equal. Two need a decision by eye (Q09, Q16).

Committed and pushed (`4bc111e`):

- Basmala's checksum equals the file on Zaina's laptop; her Windows results are recorded as hers (`docs/PGVECTOR_INSTALL_PROCEDURE.md`, 0.1).
- New database backup; pgvector installed by Zaina, loaded and checked: same answers as the files (same document, 0.7).
- Basmala's commit `2b01a49` (project name Sayl) merged on this laptop.
- PostGIS, PCBS and pgvector tested together, without fallback, in all tests, the MCP server and the interface.
- Two faults found in the live check and corrected (`docs/AGENT_ARCHITECTURE.md`, 3.3): a scenario carried into a question about tomorrow, and "water will inundate schools".
- The hourly refresh renews the list of forecast runs in PostgreSQL (`docs/FORECAST_REFRESH.md`, 1.1).

Pre-freeze corrections, waiting for Zaina's review (not committed):

- Fixed answers for flood, safety, probability, arriving water and closing schools; stricter sentence check; definition of runoff (`docs/AGENT_ARCHITECTURE.md`, 3.4; `docs/SCIENCE_SUMMARY.md`, 3).
- Requirements table: technical requirements, template examples, scope limitations and open points are now separate.

## Zaina

- [x] Install pgvector.
- [x] Review the integration; commit and push `4bc111e`.
- [ ] Review and approve the pre-freeze corrections.
- [ ] Confirm the QGIS references by hand, above all Q09 and Q16.
- [ ] Restart Windows once and check that the refresh, PostgreSQL and Ollama start by themselves.
- [ ] Approve the freeze, then the acceptance and blind runs.
- [ ] Rehearse the demonstration.

## Basmala

- [x] Checksum of `vector.dll` and Windows results (reported by Zaina on 18 December).
- [x] Windows results in the repository, and the new title without "تعرّض": on her branch (`2b01a49`), merged.
- [ ] Optional: one line under "خطوات التحليل" for the PCBS store (`technical.statistics_store`), like the one for the schools.
- [ ] Check the documents and PCBS parts of the requirements table and the setup guide.
- [ ] Say whether the data package (corpus, index, PCBS files) for submission is complete.
- [ ] Review citations in the acceptance run.
- [ ] New website (branch `basmala`, `52658f9`, not merged): change the sentences that say water *reaches* a school and the labels "dry" and "danger"; then tests and a live check. Streamlit stays the interface for the demonstration and the evaluation.

## Claude (only after approval)

- [ ] Commit the reviewed changes by file name.
- [ ] Freeze: record commit, model, index and data checksums.
- [ ] Run the 30 public acceptance questions, then the blind questions. No tuning afterwards.
- [ ] Write the acceptance report with failures included.
- [ ] Put the final results into the requirements table, README and slides.

