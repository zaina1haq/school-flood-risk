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
