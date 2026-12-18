# Remaining tasks

**Status:** draft, 18 December 2026. **Written for:** Zaina and Basmala. Discussion: Sunday 20 December.
Order: review → pgvector → freeze → acceptance and blind questions → report and slides.

## Done on 18 December

Reviewed and committed (`802dd4c`):

- Questions about a flood happening get no "yes" or "no" any more (`docs/AGENT_ARCHITECTURE.md`, section 3.3).
- `pcbs_indicator` can read PostgreSQL. All 8,221 values equal the CSV file, which stays the default and the named fallback (`docs/DATABASE.md`).
- The 11 spatial references were calculated a third time, without QGIS and without project code: all equal. Two need a decision by eye (Q09, Q16).

After that commit, waiting for Zaina's review:

- Basmala's checksum equals the file on Zaina's laptop; her Windows results are recorded as hers (`docs/PGVECTOR_INSTALL_PROCEDURE.md`, 0.1).
- New database backup, package unpacked and checked again.
- The hourly refresh renews the list of forecast runs in PostgreSQL (`docs/FORECAST_REFRESH.md`, 1.1).

## Zaina

- [ ] Install pgvector: steps 0.4 and 0.5 of `docs/PGVECTOR_INSTALL_PROCEDURE.md` (administrator window, then the `postgres` password in pgAdmin).
- [ ] Decide about taking over Basmala's commit `2b01a49` (project name Sayl, her pgvector results).
- [ ] Review the integration report, then approve a commit.
- [ ] Confirm the QGIS references by hand, above all Q09 and Q16.
- [ ] Restart Windows once and check that the refresh, PostgreSQL and Ollama start by themselves.
- [ ] Approve the freeze, then the acceptance and blind runs.
- [ ] Rehearse the demonstration.

## Basmala

- [x] Checksum of `vector.dll` and Windows results (reported by Zaina on 18 December).
- [x] Windows results in the repository, and the new title without "تعرّض": on her branch (`2b01a49`), not merged yet.
- [ ] Optional: one line under "خطوات التحليل" for the PCBS store (`technical.statistics_store`), like the one for the schools.
- [ ] Check the documents and PCBS parts of the requirements table and the setup guide.
- [ ] Say whether the data package (corpus, index, PCBS files) for submission is complete.
- [ ] Review citations in the acceptance run.

## Claude (only after approval)

- [ ] Commit the reviewed changes by file name.
- [ ] After the installation: load the documents into pgvector, run `--check` and the 7 waiting tests, then the full tests with all stores in PostgreSQL.
- [ ] Freeze: record commit, model, index and data checksums.
- [ ] Run the 30 public acceptance questions, then the blind questions. No tuning afterwards.
- [ ] Write the acceptance report with failures included.
- [ ] Put the final results into the requirements table, README and slides.

**If pgvector is not ready by Saturday noon:** freeze with local document files and present pgvector as planned. Nothing else depends on it.
