"""Where `pcbs_indicator` reads the PCBS values: the CSV file or PostgreSQL (docs/DATABASE.md).

Only the rows come from here. Every rule (published levels, periods, ambiguous names, "not available") stays in `src.pcbs`,
which gets the rows as a table, so both stores are judged by the same code.

Settings (environment), separate from the school store:
  SFR_PCBS_BACKEND    "files" (default) or "postgres"
  SFR_PCBS_FALLBACK   "files" (default): if the database cannot be used, the CSV answers AND the answer says so;
                      "none": the tool returns data_unavailable instead

The connection, its time limits and the refusal of a role that can write are those of `mcp_server.vector_store`. The
checksum of the CSV stored at the import must equal the file on this computer, so an old copy is never used.
Names of the geographies are not stored with the values; they come from the PCBS crosswalk that also finds the place.
"""
from __future__ import annotations

import os

import pandas as pd

from src import config, pcbs
from mcp_server import data
from mcp_server import vector_store as V

BACKENDS = ("files", "postgres")
COLUMNS = ["indicator", "indicator_label_en", "indicator_label_ar", "geography_level", "geography_code", "period", "value", "unit",
           "data_type", "source_title", "source_url", "accessed", "note"]
SQL_READY = "SELECT (SELECT sha256 FROM sfr.import_file WHERE file_key = 'pcbs_indicators'), (SELECT count(*) FROM sfr.indicator)"
SQL_ROWS = ("SELECT v.indicator, i.label_en, i.label_ar, v.geography_level, v.geography_code, v.period, v.value, i.unit, v.data_type, "
            "v.source_title, v.source_url, v.accessed::text, v.note FROM sfr.indicator_value v JOIN sfr.indicator i USING (indicator) "
            "WHERE %(indicator)s::text IS NULL OR v.indicator = %(indicator)s ORDER BY v.indicator, v.geography_code, v.period")


def _settings() -> tuple[str, str]:
    backend = os.environ.get("SFR_PCBS_BACKEND", "files").strip().lower() or "files"
    fallback = os.environ.get("SFR_PCBS_FALLBACK", "files").strip().lower() or "files"
    if backend not in BACKENDS or fallback not in ("files", "none"):
        raise data.DataUnavailable("SFR_PCBS_BACKEND must be files or postgres, and SFR_PCBS_FALLBACK files or none")
    return backend, fallback


def _names() -> tuple[dict, dict]:
    cw = pcbs.load_crosswalk()
    ar, en = dict(zip(cw["pcbs_code"], cw["pcbs_name_ar"])), dict(zip(cw["pcbs_code"], cw["pcbs_name_en"]))
    for code, (_, name_ar, name_en) in pcbs.REGIONS.items():
        ar[code], en[code] = name_ar, name_en
    return ar, en


def _from_database(indicator: str | None) -> pd.DataFrame:
    from src.postgis_load import fingerprint
    sha, n = V.POSTGIS.query(SQL_READY, {})[0]
    if not n or not sha:
        raise V.StoreUnavailable("pcbs_tables_are_empty")
    if sha != fingerprint(config.PCBS_INDICATORS_PATH):
        raise V.StoreUnavailable("database_copy_is_out_of_date")
    rows = V.POSTGIS.query(SQL_ROWS, {"indicator": indicator})
    if not rows:                                            # an unknown indicator: the answer lists the known ones
        rows = V.POSTGIS.query(SQL_ROWS, {"indicator": None})
    t = pd.DataFrame(rows, columns=COLUMNS)
    t["value"] = t["value"].astype("float64")               # NULL -> NaN = not available, never 0
    ar, en = _names()
    t["geography_name_ar"], t["geography_name_en"] = t["geography_code"].map(ar), t["geography_code"].map(en)
    return t


def table(indicator: str | None = None) -> tuple[pd.DataFrame | None, dict]:
    """(rows for `src.pcbs`, what was used). None = `src.pcbs` reads its CSV file as before."""
    backend, fallback = _settings()
    info = {"requested": backend, "used": backend, "fallback_reason": None}
    if backend == "postgres":
        try:
            return _from_database(indicator), info
        except V.StoreUnavailable as exc:
            if fallback == "none":
                raise data.DataUnavailable(f"the PostgreSQL database cannot be used ({exc.reason}) and SFR_PCBS_FALLBACK is none") from None
            info.update(used="files", fallback_reason=exc.reason)
    return None, info
