# Final integration: state and plan (17 December 2026, evening)

**Written for:** Zaina and Basmala. **Superseded on 18 Dec by `docs/INTEGRATION_2026-12-18.md`** (steps 1-3 and 6 done).

## 1. State

| Part | State |
| --- | --- |
| Zaina's branch `integration-2026-12-15` | `ea60da0`, pushed |
| Basmala's branch `basmala` | `8b8d6e0`; contains everything up to `096c8c9`, so only the new checkpoint is missing |
| Conflicts | **none** (trial merge without changing any branch). Two documents were changed by both and join automatically |
| Combined tests | 1049 passed, 7 skipped (they need pgvector) |
| New RAG index | verified (section 2) |
| pgvector package | verified, not installed (`docs/PGVECTOR_INSTALL_PROCEDURE.md`, section 0) |
| Forecast | newest is for 17 December, published on 16 December at 14:12. **None for 18 December** |
| Daily schedule | **not installed.** No project task exists in the Windows Task Scheduler. The script is ready: every hour at minute 20 |

**Her branch is ready to be taken over.** H9-3, the interface with the real assistant, the PCBS tables and the pgvector loader are in it.

## 2. RAG index package

`rag_index_2026-12-17_253.zip`, SHA-256 `e0c40dc81bcea38473dfbf42327a34244c48666509fc584ceb0bf754e85203a2`: intact, safe paths, 7 of 7 checksums agree.

- 10 documents, 253 passages, 1,223 windows, 384 dimensions; BM25 weight 0.35, limits 0.62 and 0.25. This equals the committed code.
- All 10 documents have the same content as in her branch. An index built separately from her code gives the same 253 passages and, up to rounding, the same vectors.
- **Gap:** the model revision is not written in the package. The equal vectors show that it is the same model (`faf4aa42…`).
- The index belongs to her branch. Copy it into `rag/index/` **together with** the merge, not before. The old index (188 passages) is still in place.

## 3. Exposure (التعرض)

**The definition is already in the corpus. No new source is needed.**

| | |
| --- | --- |
| Source | UNISDR (2009), *Terminology on Disaster Risk Reduction*, PDF page 19; official Arabic edition, PDF page 16 |
| English | "People, property, systems, or other elements present in hazard zones that are thereby subject to potential losses." |
| Arabic | «تواجد السكان والممتلكات والأنظمة والعناصر الأخرى في منطقة المخاطر، وتعرضهم بالتالي لحدوث خسائر محتملة» |

The UN published a newer wording in 2017. It is not needed, and it would put two definitions next to each other.

**Why the assistant missed it.** The search finds the page for "exposure". But the assistant adds its own search "exposure definition", and that one does not find it. Over 14 terms of the same document, the form with "definition" finds the right page for 11, both forms together for 13.

**Trial in the test copy:** with both forms the assistant explains exposure correctly, and separates it from vulnerability and risk (3 of 3 questions). Still wrong: it sometimes writes "exposure (FHI)", or that exposure is calculated when it rains.

**Wording for the project** (for both of you to confirm): *FHI is the susceptibility of the place. Runoff is the modelled response to rain. Exposure means that the school stands in such a place. The project does not calculate vulnerability or risk.* If this goes into `METHODOLOGY.md`, the index has to be built again, because that document is part of it.

## 4. Two errors still in the assistant

Found while checking; not corrected yet, because it was outside the order for today.

1. **"ISa = 0.2".** The equation check lets this pass because it looks like a plain value. The source is garbled there; right is Ia = 0.2 S.
2. **"Surface runoff is usually negligible in flood hydrographs".** The handbook says this about runoff that falls directly into channels, one sentence before surface runoff. The check compares the sentence but not its subject.

Both matter, because the questions behind them are likely in the discussion.

## 5. What changes in the database

| Change | How | Data at risk |
| --- | --- | --- |
| PCBS: new table `indicator_level` and stricter rules | `load_postgis.py --pcbs --rebuild` (dry run: 8 indicators, 16 levels, 8,221 values, no problems) | the schema `sfr` is replaced in one step by a fresh copy of the files; if something fails, the old one stays. A backup first |
| pgvector | `CREATE EXTENSION vector;` as `postgres` | none |
| Documents | `load_rag_pgvector.py` creates the schema `rag` | none |

## 6. Plan

| # | Step | Who | Minutes |
| --- | --- | --- | --- |
| 1 | Correct the two errors and the exposure search; tests | Zaina's side | 30 |
| 2 | Take over Basmala's branch into integration, with the new index and the three interface packages; all tests | Zaina's side, after approval | 20 |
| 3 | Backup, load the PCBS tables, check | Zaina's side, after approval | 10 |
| 4 | Install pgvector (section 0 of the procedure) | **Zaina at the laptop** | 10 |
| 5 | Load the documents, check, all tests with pgvector and PostGIS | Zaina's side | 15 |
| 6 | Refresh the forecast; install the schedule | after approval | 10 |
| 7 | Try the complete interface; memory once more | both | 25 |
| 8 | README and setup guide, requirements table | both | 30 |
| 9 | Freeze | both | 10 |
| 10 | 30 acceptance questions, then the 12 blind ones, and the report | both | 90 |
| | **Together** | | **about 4 hours** |

Steps 1 to 3 do not need anyone at the laptop. A problem found in step 7 or 10 would add time.

## 7. Decisions needed

1. **Acceptance questions.** Her branch contains the 30 questions with reference values in `tests/acceptance/`. They are already public there. Taking the branch over puts them on the integration branch as well. Either accept this and say openly that they are not secret, or leave this folder out.
2. **Forecast and schedule.** The notes contain no approval for either. Please confirm both.
3. **PCBS:** age, housing and enrolment data are still missing.
