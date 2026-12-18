# Open points for Basmala

**From:** the integration side, 16 December 2026. Nothing in your branch was changed. Your branch was read at `e7a4e48`.

## 1. H9: one rule in your checker (please change or answer)

The agent now passes your final `validate_response` for every type of answer, with one exception. Your rule asks for `archived_forecast` whenever `targets_tomorrow` is false. A forecast for **today** is not archived, and your own interface already shows it as "توقع لليوم (ليس الغد)". Your test assistant would fail the same rule for today.

Proposal, one line in `app/contract.py`:

```python
if fc.get("freshness_status") == "past" and "archived_forecast" not in (keys or []):
```

## 2. Interface

- `limitations` now has all sentences, the ones that must be read first, and `technical.limitation_keys` is parallel. Your split into warnings and "حدود النتائج" works with it.
- New optional warning code for `WARNINGS_AR`: `postgis_unavailable_files_used`, for example "قاعدة البيانات غير متاحة الآن؛ استُخدمت الملفات المحلية بالقواعد نفسها."
- `technical.school_selection` says whether PostGIS or the files selected the schools.

## 3. PCBS tables in the database

Please check `sfr.indicator` and `sfr.indicator_value` in `db/schema_sfr.sql`. They hold your 8,221 values exactly as published, with empty values as NULL. They are **empty** until you agree; then `load_postgis.py --pcbs --rebuild` fills them. Nobody changes your import or your files.

Your code 12410000 ("Jerusalem J1", 10 population values) has no locality polygon and no crosswalk row. Is that intended?

## 4. Documents and vectors

- Please agree to the `rag` tables (`docs/POSTGIS_DESIGN.md` section 4.2) or change them.
- pgvector needs a compiler on one of the two laptops (`docs/PGVECTOR_PLAN.md`). Which PostgreSQL version do you have?
- Your part stays: the comparison of the embedding models, the corpus, the limits for "nothing found", the citations.

## 5. Later merge

`mcp_server/tools/library_tools.py` merges without conflict. `docs/SETUP_GUIDE.md` has one conflict in section 8.2: your text is the right one. `requirements.txt` gets lines from both sides: keep all of them.

---

# Answers from Basmala (17 December 2026)

Branch `basmala`: `b3503bf` merges `integration-2026-12-15` (`096c8c9`); the answers below are in the commit after it.

## 1. H9

Changed as proposed: only `freshness_status == "past"` needs `archived_forecast` (`app/contract.py`). New test `test_only_a_past_day_is_an_archived_forecast` (past, today, later, tomorrow). `docs/INTERFACE_CONTRACT.md` §4 and §5 updated. Your `H9_3` exception in `tests/test_assistant_agent.py` can go once this is merged.

## 2. Interface

- `postgis_unavailable_files_used` is in `WARNINGS_AR` with your sentence.
- `technical.school_selection` is shown as one line under "خطوات التحليل" (agent: `technical.results[*].technical.school_selection`; test assistant: `mcp_technical`), e.g. "اختيار المدارس: قاعدة البيانات PostGIS (ST_DWithin)", or the files and the reason of the fallback.
- The real assistant is now the default in the sidebar. Without Ollama it shows its own error message; the headless app test switches to the test assistant.
- **Checked on a Linux copy** (PostgreSQL 16, PostGIS 3.4, your `create_database.py` and `load_postgis.py` unchanged; all 24 checks passed): full suite with the files 903 passed, with `SFR_VECTOR_BACKEND=postgis` and `SFR_VECTOR_FALLBACK=none` 917 passed. The same 12 tests fail in both runs because they need your local data: the forecast runs of 16/17 December (`NOW` in `test_assistant_agent.py` is 16 Dec 15:00, so they ask for 17 Dec) and the GeoNames snapshot of 13 December.
- One of the 12 is real, off Windows only: `_private()` in `assistant/agent.py` removes `C:\Users\<name>` but not `/home/<name>`, `/Users/<name>` or `/root` (`test_no_private_paths_in_answers`). Not a problem for the demo on Windows; replacing `str(Path.home())` as well would close it.

## 3. PCBS tables

**Agreed, with three additions** (tried on the Linux copy, in a transaction):

```sql
CREATE TABLE sfr.indicator_level (                 -- the levels at which PCBS publishes each indicator (16 rows)
  indicator       text NOT NULL REFERENCES sfr.indicator,
  geography_level text NOT NULL CHECK (geography_level IN ('country','region','governorate','locality')),
  PRIMARY KEY (indicator, geography_level));
ALTER TABLE sfr.indicator_value
  ADD FOREIGN KEY (indicator, geography_level) REFERENCES sfr.indicator_level,
  ADD CHECK (period ~ '^\d{4}(/\d{4})?$'),
  ADD CHECK (value IS NULL OR value >= 0);
```

- With `indicator_level`, the database itself refuses a value at a level PCBS does not publish: a school count for a locality and a census value for a governorate were both refused. This is the "never distribute values" rule of `pcbs_indicator`, now also in the data model. The rows come from the data: school counts at country, region and governorate; the four population indicators at locality.
- `load_postgis.py --pcbs --rebuild` loaded 8 + 8,221 rows. I compared every value with the CSV (exact float comparison): **0 differences**, 56 NULL. Suggestion: let `--check` compare the values too; now it counts the NULLs only.
- **12410000 "Jerusalem J1": intended.** PCBS divides Jerusalem Governorate into J1 (the part annexed by Israel in 1967) and J2, and publishes J1 as one row in the estimates. It has no locality polygon, so no crosswalk row. Keep the 10 values; your `NO_POLYGON` handling is right. Now in `docs/DATA_DICTIONARY.md`, with the decimals of Khallet al Maiyya (13503115), which PCBS published that way.

You can fill the tables with `--pcbs` once the three additions are in.

## 4. Documents and vectors

**Agreed:** builds side by side with `is_active`, exact search without HNSW or IVFFlat, BM25 in Python, your order (store the current index and prove the same results, then change the model). Changes:

- Counts now: **253 passages, 1,223 windows** (181 / 946 after the merge in the morning; three documents added later the same day, section 6). The first rebuild was needed because `docs/TEAM_DECISIONS_2026-12-11.md` changed (the LLM row); the freshness check reported it, as designed.
- `index_build`: add `model_revision` (Hugging Face snapshot), `model_file` (the ONNX file), `max_tokens`, `window_words`, `window_step`. The same model name can give other vectors without them.
- `passage.page`: `int` (PDF page), NULL for the project documents, and `CHECK (page IS NOT NULL OR section <> '')`: every passage can be cited.
- `passage_window.input_text`: the exact text that was embedded (title, section, window, and `passage: ` for E5), so that a vector can be checked from the database alone.
- `document`: add `licence` and `language` (from `rag/corpus/manifest.json`).
- Import checks: `vector_dims(embedding)` = `dimensions` of the build, length 1 ± 1e-4. Equality test: same passages, same order, scores within 1e-6 of NumPy, for the benchmark and the acceptance questions.

## 5. PostgreSQL on my laptop

- **PostgreSQL 17.11, 64-bit**, "compiled by msvc-19.44.35229", the same build as yours. PostGIS 3.6.2. `include\server\postgres.h` and `lib\postgres.lib` are there. No pgvector yet.
- **Visual Studio 2022 Community is already installed on my laptop**, with the C++ tools (MSVC 14.44.35207) and Windows SDK 10.0.26100. Proposal: build pgvector on my laptop (no Build Tools download on yours), then copy `vector.dll`, `vector.control` and the `vector--*.sql` files to yours with their SHA-256.
- The database is not created on my laptop yet. I will run `create_database.py` and `load_postgis.py` myself.

## 6. My part, status

| Item | Status |
| --- | --- |
| H9 rule, warning, store line, agent as default | done (this commit) |
| PCBS schema review and load check | done; **the three additions are in** (later the same day, in your `db/schema_sfr.sql` and `src/postgis_load.py`: table `indicator_level`, the foreign key and the two checks, and a `--check` row that compares all 8,221 values exactly). Loaded with `--pcbs --rebuild` on the Linux copy: every check passes; a school count for a locality and a malformed period are refused; `tests/test_postgis.py` and `tests/test_pcbs.py` pass. Please look at the diff before you merge |
| rag schema review | done (section 4) |
| Embedding comparison MiniLM vs multilingual-e5-base | **done (later the same day): keep MiniLM**, `docs/EMBEDDING_COMPARISON.md`. 65 new held-out questions (not the benchmark, not the blind questions); e5-base through fastembed as a custom ONNX model from the official repository (revision `d1287505`), no PyTorch. No significant difference; e5 better in English, not in Arabic, and no clear "nothing found" limit |
| Concept coverage and new sources | **done**: UNISDR 2009 terminology (English + official Arabic edition) and NRCS NEH 630 Ch. 10; nine Arabic glossary terms; METHODOLOGY §5 paragraph. Index rebuilt: **253 passages, 1,223 windows** (new zip). Benchmark 9 / 10 (reason in the report), off-topic 4 / 4 |
| RAG index rebuilt after the merge | done; replaced the same day by the 253-passage index (new zip); your agent evaluation used the old 188-passage index |
| One line in your test | `tests/test_mcp_part_b.py::test_documents_answer_with_page_citations_in_arabic_and_english` expected Shadeed 2019 / 2023 for "ما هي طريقة رقم المنحنى لحساب الجريان؟"; the top 3 are now NEH 630 Ch. 10, the source of the method. I added `nrcs_neh630_ch10` to the accepted documents; nothing else changed |
| rag tables in pgvector | **done** (`db/schema_rag.sql`, `src/rag_store.py`, `scripts/load_rag_pgvector.py`, 13 tests; `docs/PGVECTOR_PLAN.md` §5). On a Linux copy: copy = files bit for bit; 79 of 79 questions give the same passages in the same order; full suite 934 passed with files and with pgvector + PostGIS and no fallback. `SFR_RAG_BACKEND=pgvector` switches the search, with the same fallback rules as yours |
| pgvector on Windows | `scripts/windows/build_pgvector.bat` (run as administrator on my laptop); then the three files and `SHA256.txt` for yours |

## 7. From Basmala, 18 December 2026

**pgvector on Windows (your question).** Run on my laptop on 18 Dec, 14:19:

| Check | Result |
| --- | --- |
| `certutil -hashfile "C:\Program Files\PostgreSQL\17\lib\vector.dll" SHA256` | `b7893d5c05660957479181d6d538304db55036676550f505a1ec51c2916ab0fb` (same as in `SHA256.txt` and in the zip) |
| `SELECT version();` | PostgreSQL 17.11 on x86_64-windows, compiled by msvc-19.44.35229, 64-bit |
| `SELECT extversion FROM pg_extension WHERE extname = 'vector';` | 1.0.0 |
| `SELECT '[1,2,3]'::vector <=> '[1,2,4]'::vector;` | 0.00853986601633272 (the exact cosine distance) |
| `rag.passage_window` | 1,223 vectors of 384 dimensions; `load_rag_pgvector.py --check` all ok, 79 of 79 questions give the same answers as the files |

The database on my laptop was created with `create_database.py` and loaded with `load_postgis.py --pcbs` the day
before (every check ok, PCBS 8,221 values exact).

**The word "exposure" (section 2 of `docs/INTEGRATION_2026-12-18.md`).** Decided: the project is called
**Sayl · سَيل** (Arabic for a flash flood), with the plain subtitle "flood screening for Nablus schools /
فحص مدارس نابلس لخطر الفيضان". Changed in this commit: the interface title and page title, the README, the
`OUTSIDE` answer of the assistant (it said "فحص تعرّض المدارس للفيضان"; your test compares with the constant, so it
still passes), the MCP server title and the module docstrings of `mcp_server` and `src`.

Not changed, on purpose:

- the indexed documents (`docs/METHODOLOGY.md`, `docs/TEAM_DECISIONS_2026-12-11.md`, `docs/DATA_SOURCES.md`, the
  titles in `rag/corpus/manifest.json`): changing them changes the corpus checksums and needs a new index and a new
  pgvector load on the day of the freeze. They can follow after the discussion;
- the decision record T10 and `docs/PLAN.md`, which keep the wording they were approved with.

The name is not a claim about the model: runoff is still computed cell by cell, without routing (T15).
