# Official integration (18 December 2026, night)

**Written for:** Zaina and Basmala, and the discussion on 20 December. Approved by Zaina on 17 December.

## 1. Checkpoints

| Commit | What |
| --- | --- |
| `ea60da0` | answers without a forecast, support checks, MiniLM decision (approved checkpoint) |
| `bf5c71e` | three scientific corrections: Ia = 0.2 S, channel vs surface runoff, exposure (`docs/STEP3_CORRECTIONS_2026-12-17.md`) |
| this merge | Basmala's branch `basmala` at `8b8d6e0`: real assistant in the interface, PCBS tables in PostGIS, pgvector store, new index of 253 passages, 30 public acceptance questions |

Branches `main`, `zaina`, `basmala` and the backup branches were not changed.

## 2. Merge review

| Part | Result |
| --- | --- |
| Conflicts | none; `docs/MCP_TOOLS.md` and `docs/REQUIREMENTS_TRACEABILITY.md` joined automatically |
| H9 | the interface validates every answer against `app/contract.py`; the assistant and interface tests pass with it |
| Real assistant UI | default in the sidebar; the test assistant is labelled; which store answered is shown under "خطوات التحليل" |
| PCBS schema | `indicator_level` + foreign key (only published levels), period and value checks; loader compares every value |
| pgvector | schema `rag`, loader with bit-for-bit check, `SFR_RAG_BACKEND` / `SFR_RAG_FALLBACK`, read-only role, never a silent fallback (`pgvector_unavailable_files_used`, or `data_unavailable` with fallback `none`) |
| RAG retrieval | `src/rag.py` gives `cosines` from pgvector or NumPy; thresholds 0.62 / 0.25 and BM25 0.35 unchanged; corpus checksums in the index |
| PostGIS | unchanged; schools store and fallback rules as before |
| Privacy | home folders of Windows, Linux and macOS are hidden in answers (Basmala's finding; fixed in `assistant/agent.py`, test added). The interface was run on 127.0.0.1 only |
| Scientific constraints | the METHODOLOGY paragraph "no modelled runoff does not mean safe" was added by Basmala; it is part of the new index |

**For Basmala (not changed by the merge):** the interface title and README say "تعرّض المدارس" / "exposure screening".
In the strict terms the assistant now keeps apart, the project screens the schools (the exposed elements) for flood
susceptibility and modelled runoff; it does not calculate exposure. Please decide whether to change the wording.

## 3. Acceptance questions

`tests/acceptance/` (30 questions with reference answers) is now on the integration branch. It is **public and not a
blind evaluation** (note at the top of its README). The 28 frozen questions and the 12 blind questions stay outside Git.

## 4. Database and index

| Step | Result |
| --- | --- |
| Backup before the change | `pg_dump` custom format, 10.5 MB, SHA-256 recorded, 11 tables listed, the 323 schools read back from it; kept in a local folder outside OneDrive and outside the repository |
| PCBS load | `load_postgis.py --rebuild --pcbs`: one transaction; every loader check `ok` |
| Independent comparison | 8,221 of 8,221 values equal to `data/processed/pcbs/pcbs_indicators.csv`, level included; 56 NULL in both, none stored as 0 and no number as NULL |
| Constraints tried (rolled back) | schools value at locality level → refused (foreign key); period `2024-25` → refused; negative value → refused; unknown indicator → refused |
| Jerusalem J1 `12410000` | 10 population estimates (2017-2026), no polygon, as intended |
| Reader role | can read `indicator_value` and `indicator_level`, cannot write |
| RAG index | the old index (188 passages) kept in the same local backup folder; Basmala's package installed after every file matched its SHA-256; `index_status`: 253 passages, corpus unchanged; MiniLM, 384 dimensions, thresholds as in the code |

## 5. pgvector

Not installed. Basmala's DLL is used only after its SHA-256 is confirmed by her over another channel
(`b7893d5c05660957479181d6d538304db55036676550f505a1ec51c2916ab0fb`). Steps: `docs/PGVECTOR_INSTALL_PROCEDURE.md`,
section 0. Administrator rights are needed to copy the files into `C:\Program Files\PostgreSQL\17`; the `postgres`
password is needed once for `CREATE EXTENSION vector;`. Then `load_rag_pgvector.py` and `--check`. The 7 tests that need
it are skipped until then.

## 6. Forecast and schedule

Published on 17 Dec, 23:11 local: forecast for **18 December** (ECMWF IFS run 17 Dec 12 UTC); 9 of 9 files equal their
checksums in the completion manifest; physical checks pass; 323 schools screened (rain 0-0.6 mm, no modelled runoff).
A second refresh started during it was refused (`busy`); a third one stopped in 2.6 s (`up_to_date`), without a download.

Task `\SchoolFloodRisk\SchoolFloodRisk-ForecastRefresh`: every hour at minute 20 from 18 Dec 00:20, and 5 minutes
after logon; normal user rights; no overlap (`IgnoreNew` and the refresh lock); 30 minutes at most; does not wake the
laptop; runs a missed start once.

**Hourly or daily?** ECMWF IFS has four runs a day, and "tomorrow" changes at midnight. A daily task would leave a gap
after midnight and miss newer runs. An hourly check costs one small metadata request when nothing is new; it downloads
and builds only when a newer run exists or tomorrow has no forecast yet (at most about four times a day, about 2 minutes
each). Every bundle is kept (about 6 MB each).
