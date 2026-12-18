# Remaining tasks

**Status:** draft, 18 December 2026. **Written for:** Zaina and Basmala. Discussion: Sunday 20 December.
Order: review → pgvector → freeze → acceptance and blind questions → report and slides.

## Done on 18 December (not committed, waits for Zaina's review)

- Questions about a flood happening get no "yes" or "no" any more (`docs/AGENT_ARCHITECTURE.md`, section 3.3).
- `pcbs_indicator` can read PostgreSQL. All 8,221 values equal the CSV file, which stays the default and the named fallback (`docs/DATABASE.md`).
- The 11 spatial references were calculated a third time, without QGIS and without project code: all equal. Two need a decision by eye (Q09, Q16).
- Zaina reports that Basmala sent the independent checksum and her Windows results for pgvector.

## Zaina

- [ ] Review the changes and drafts, then approve a commit.
- [ ] pgvector: compare Basmala's checksum with the value in `docs/PGVECTOR_INSTALL_PROCEDURE.md`, section 0.1. All 64 characters must agree. If not, stop.
- [ ] Write the result of this comparison, and how she sent the value, into that file.
- [ ] Install pgvector (administrator window and the `postgres` password; section 0).
- [ ] Confirm the QGIS references by hand, above all Q09 and Q16.
- [ ] Restart Windows once and check that the refresh, PostgreSQL and Ollama start by themselves.
- [ ] Approve the freeze, then the acceptance and blind runs.
- [ ] Rehearse the demonstration.

## Basmala

- [x] Checksum of `vector.dll` and Windows results (reported by Zaina on 18 December).
- [ ] Add the Windows results to the repository: PostgreSQL version, commands, output. On 18 December her branch did not have them yet.
- [ ] Decide the word "تعرّض" in the interface title: the project calculates no exposure.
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
