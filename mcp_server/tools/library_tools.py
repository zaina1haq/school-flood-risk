"""MCP lookup tools: `list_layers`, `describe_layer`, `pcbs_indicator`, `search_documents` (15 Dec).

They wrap the tested modules without changing their rules:
- `src.catalogue`  catalogue/layers.yaml: what layers exist, source, licence, CRS, fields, what can be
                   asked. `describe_layer` adds whether the files are on this machine and, for the forecast layers,
                   which runs exist and their freshness (an archived run is labelled, never "tomorrow").
- `src.pcbs`       PCBS indicators: a value only at the geography and period PCBS published it for;
                   never divided, summed or moved to another geography. Ambiguous names return the candidates;
                   a drawn area or an unpublished level returns `incompatible_geography`.
- `src.rag`        document retrieval: passages with document + page (or section) citations; below
                   the calibrated score the answer is "no matching passage" (`no_results`), never a weak citation.
"""
from __future__ import annotations

import json
import re

from src import config
from mcp_server import data
from mcp_server.responses import error, ok, public_path

MAX_QUERY = 500
MAX_K = 10
FORECAST_LAYERS = ("rain_forecast", "runoff_q", "school_screening")


# ---------------------------------------------------------------------------------------------------- catalogue
def _catalogue():
    from src import catalogue
    if not catalogue.CATALOGUE_PATH.exists():
        raise data.DataUnavailable(f"missing dataset: {public_path(catalogue.CATALOGUE_PATH)}")
    return catalogue


def _local_files(path_text: str) -> dict:
    """Is the layer on this machine? A path with <placeholders> is matched as a pattern."""
    first = str(path_text).split(" (")[0].split(";")[0].strip()
    if "<" in first:
        pattern = re.sub(r"<[^>]+>", "*", first)
        hits = sorted(config.ROOT.glob(pattern))
        return {"pattern": pattern, "available": bool(hits), "n_files": len(hits),
                "files": [public_path(h) for h in hits[:20]]}
    p = config.ROOT / first
    return {"path": first, "available": p.exists()}


def list_layers() -> dict:
    tool = "list_layers"
    cat = _catalogue()
    layers = cat.list_layers()
    meta = cat.load()
    simple = {"n_layers": len(layers), "layers": layers, "catalogue_version": meta.get("catalogue_version"),
              "message_en": f"{len(layers)} layers. Use describe_layer(layer_id) for the source, licence, fields and "
                            "what can be asked of one layer.",
              "message_ar": f"{len(layers)} طبقة. استخدم describe_layer لمعرفة مصدر الطبقة وترخيصها وحقولها."}
    return ok(tool, {}, simple, {"crs_note": meta.get("crs_note"), "query_types": sorted(cat.QUERY_TYPES)},
              limitations=["not_validated"], sources=[])


def describe_layer(layer_id: str, now=None) -> dict:
    tool = "describe_layer"
    q = {"layer_id": layer_id}
    if not isinstance(layer_id, str) or not layer_id.strip():
        return error(tool, "invalid_input", "layer_id is required (see list_layers).", "حدّد رمز الطبقة.", query=q)
    cat = _catalogue()
    r = cat.describe_layer(layer_id.strip())
    if r["status"] != "ok":
        return error(tool, "invalid_input", f"Unknown layer {layer_id!r}.", "الطبقة غير معروفة.", query=q,
                     details={"available": r["available"]})
    entry = {k: v for k, v in r.items() if k != "status"}
    local = _local_files(entry["path"])
    warnings = [] if local["available"] else ["layer_files_not_on_this_machine"]
    runs = None
    if entry["id"] in FORECAST_LAYERS:
        av = data.available_runs(now)
        runs = [data.run_summary(run, fresh) for run, fresh in av["runs"]]
    simple = {"layer": entry, "on_this_machine": local, "forecast_runs": runs}
    if runs is not None:
        simple["forecast_runs_note_en"] = ("Only a run whose freshness_status is 'tomorrow' is tomorrow's forecast; "
                                           "the others are archived or for other days.")
        simple["forecast_runs_note_ar"] = "التشغيل الذي حالته 'tomorrow' فقط هو توقع الغد؛ الباقي مؤرشف أو لأيام أخرى."
        st, problem = data.read_refresh_status()          # last refresh attempt / success / provider check
        keys = ("last_attempt_utc", "last_attempt_status", "last_attempt_reason", "last_success_utc",
                "last_success_run_id", "provider_checked_utc", "provider_latest_run_utc", "provider_last_error_utc")
        simple["refresh_status"] = ({k: st.get(k) for k in keys} if st else {"available": False, "problem": problem})
    return ok(tool, q, simple, {"catalogue_entry": entry, "local_files": local}, warnings=warnings, sources=[])


# ---------------------------------------------------------------------------------------------------- PCBS
def _pcbs_source(r: dict) -> dict:
    return {"key": "pcbs", "name": r.get("source_title") or "Palestinian Central Bureau of Statistics (PCBS)",
            "licence": "PCBS: cite the source; the hub layers state no licence (used for course work, not redistributed)",
            "date": r.get("accessed"), "url": r.get("source_url")}


def _geo_key(geography):
    """Accept the gazetteer ids of `search_places`: loc:<MoE 6-digit> -> MoE locality code; gov:<COD-AB pcode> -> pcode;
    pcbs:<PCBS locality code> (camps, 16 Dec) -> that code."""
    if isinstance(geography, str):
        g = geography.strip()
        if g.lower().startswith("loc:"):
            return g[4:]
        if g.lower().startswith("gov:"):
            return g[4:]
        if g.lower().startswith("pcbs:"):
            return g[5:]
        return g
    return geography


def pcbs_indicator(indicator: str | None = None, geography=None, period: str | None = None) -> dict:
    tool = "pcbs_indicator"
    q = {"indicator": indicator, "geography": geography, "period": period}
    from src import pcbs
    from mcp_server import pcbs_store
    try:
        rows_db, store = pcbs_store.table(indicator if isinstance(indicator, str) else None)     # None = the CSV file
        store_warnings = [pcbs_store.V.FALLBACK_WARNING] if store["fallback_reason"] else []
        if indicator is None:
            t = pcbs.list_indicators(rows_db)
            rows = [{"indicator": r.indicator, "label_en": r.label_en, "label_ar": r.label_ar, "unit": r.unit,
                     "data_type": r.data_type, "published_levels": list(r.levels), "periods": list(r.periods),
                     "source_title": r.source_title, "source_url": r.source_url} for r in t.itertuples()]
            return ok(tool, q, {"indicators": [{k: x[k] for k in ("indicator", "label_en", "label_ar", "unit",
                                                                    "published_levels")} for x in rows],
                                "message_en": f"{len(rows)} PCBS indicators. Each is available only at its published "
                                              "levels and periods.",
                                "message_ar": f"{len(rows)} مؤشرًا من الجهاز المركزي للإحصاء، كل منها متوفر فقط على "
                                              "المستويات والفترات المنشورة."},
                      {"indicators": rows, "statistics_store": store}, warnings=store_warnings, limitations=["pcbs_published_level"],
                      sources=[_pcbs_source({})])
        if geography is None or (isinstance(geography, str) and not geography.strip()):
            return error(tool, "invalid_input", "geography is required (a PCBS / COD-AB / MoE code or a name).",
                         "حدّد المنطقة (رمزًا أو اسمًا).", query=q)
        if period is not None and not isinstance(period, str):
            period = str(period)
        r = pcbs.indicator(indicator, _geo_key(geography), period, table=rows_db)
    except FileNotFoundError as exc:
        raise data.DataUnavailable(f"missing dataset: {public_path(exc.filename or 'data/processed/pcbs')}") from None
    st = r["status"]
    if st == "unknown_indicator":
        return error(tool, "invalid_input", f"Unknown PCBS indicator {indicator!r}.", "المؤشر غير معروف.", query=q,
                     details={"available": r["available"], "statistics_store": store})
    if st == "unknown_geography":
        return error(tool, "unknown_place", f"No PCBS geography matches {geography!r}.",
                     "لا توجد وحدة إحصائية بهذا الاسم أو الرمز.", query=q, details={"statistics_store": store})
    if st == "ambiguous_geography":
        return error(tool, "ambiguous_place", f"Several PCBS geographies match {geography!r}; choose one (by code).",
                     "يوجد أكثر من وحدة إحصائية بهذا الاسم؛ اختر واحدة.", query=q, candidates=r["candidates"],
                     details={"statistics_store": store})
    if st == "incompatible_geography":
        return error(tool, "incompatible_geography",
                     r.get("message_en") or f"PCBS does not publish {indicator} for this geography.",
                     r.get("message_ar") or "لا ينشر الجهاز المركزي للإحصاء هذا المؤشر لهذه الوحدة.", query=q,
                     details={**{k: r[k] for k in ("published_levels", "geography", "parent") if k in r}, "statistics_store": store})
    if st == "unavailable_period":
        return error(tool, "no_results", f"No PCBS value of {indicator} for this geography and period.",
                     "لا توجد قيمة منشورة لهذه الفترة.", query=q,
                     details={"available_periods": r.get("available_periods", []), "geography": r.get("geography"), "statistics_store": store})
    value_ok = st == "ok"
    # One Arabic name can be a governorate and a city (Nablus): the text names the level of the published value.
    name_ar = r["geography_name_ar"]
    label_ar = {"governorate": f"محافظة {name_ar}", "locality": f"{name_ar} (تجمع سكاني)"}.get(r["geography_level"], name_ar)
    scope_ar = {"governorate": " هذه القيمة للمحافظة كلها، وليست لمدينة أو بلدة تحمل الاسم نفسه.",
                "locality": " هذه القيمة للمدينة أو البلدة نفسها فقط، وليست للمحافظة."}.get(r["geography_level"], "")
    simple = {"indicator": r["indicator"], "label_en": r["label_en"], "label_ar": r["label_ar"],
              "geography_level": r["geography_level"], "geography_code": r["geography_code"],
              "geography_name_ar": name_ar, "geography_name_en": r["geography_name_en"],
              "geography_label_ar": label_ar, "period": r["period"], "value": r["value"], "unit": r["unit"], "data_type": r["data_type"],
              "status": st, "source_title": r["source_title"], "source_url": r["source_url"], "note": r["note"] or None,
              "message_en": (f"{r['label_en']}, {r['geography_name_en']} ({r['geography_level']}), {r['period']}: "
                             f"{r['value']:g} {r['unit']} (PCBS)." if value_ok else
                             f"PCBS marks this value as not available ('..') for {r['geography_name_en']}, {r['period']}."),
              "message_ar": (f"{r['label_ar']}، {label_ar}، {r['period']}: {r['value']:g} (الجهاز المركزي للإحصاء).{scope_ar}"
                             if value_ok else "القيمة غير متوفرة ('..') في جدول الجهاز المركزي للإحصاء.")}
    return ok(tool, q, simple, {**r, "statistics_store": store}, units={"value": r["unit"]},
              warnings=store_warnings + ([] if value_ok else ["value_not_available_in_source"]),
              limitations=["pcbs_published_level"], sources=[_pcbs_source(r)])


# ---------------------------------------------------------------------------------------------------- documents
def _doc_sources(passages: list) -> list:
    try:
        from src import rag
        man = {d["id"]: d for d in json.loads((rag.CORPUS_DIR / "manifest.json").read_text(encoding="utf-8"))["documents"]}
    except (OSError, ValueError, KeyError):
        man = {}
    out, seen = [], set()
    for p in passages:
        if p["doc_id"] in seen:
            continue
        seen.add(p["doc_id"])
        d = man.get(p["doc_id"], {})
        out.append({"key": f"document:{p['doc_id']}", "name": p["citation"], "licence": d.get("licence"),
                    "date": None, "url": p.get("url")})
    return out


def search_documents(query: str, k: int = 5) -> dict:
    tool = "search_documents"
    q = {"query": query, "k": k}
    if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY:
        return error(tool, "invalid_input", f"query must be a question of 1-{MAX_QUERY} characters.",
                     "اكتب سؤالًا قصيرًا.", query=q)
    if isinstance(k, bool) or not isinstance(k, int) or not 1 <= k <= MAX_K:
        return error(tool, "invalid_input", f"k must be an integer from 1 to {MAX_K}.", f"k بين 1 و{MAX_K}.", query=q)
    from src import rag, rag_store
    from src.model_cache import ModelUnavailable
    if not (rag.INDEX_DIR / "chunks.jsonl").exists():
        raise data.DataUnavailable(f"missing dataset: {public_path(rag.INDEX_DIR)} (RAG index)")
    try:
        r = rag.search_documents(query, k)
    except ModelUnavailable as exc:
        # the model is not provisioned in the resolved cache folder (message names the variable,
        # never the home path); the server never downloads during a request
        raise data.DataUnavailable(str(exc)) from None
    except rag_store.StoreUnavailable as exc:      # SFR_RAG_FALLBACK=none and pgvector cannot be used
        raise data.DataUnavailable(f"the document store in PostgreSQL (pgvector) cannot be used now ({exc.reason})") from None
    except ValueError as exc:                      # wrong SFR_RAG_BACKEND / SFR_RAG_FALLBACK: an error, never a guess
        raise data.DataUnavailable(str(exc)) from None
    except (ImportError, OSError) as exc:
        raise data.DataUnavailable(f"document search cannot run ({exc.__class__.__name__}: the embedding model library "
                                   "(fastembed) or the index files could not be loaded)") from None
    index = r.get("index") or {}           # build time + whether the corpus changed since
    if r["status"] == "no_matching_passage":
        return error(tool, "no_results", r.get("message_en", "No passage answers this question well enough to cite."),
                     r.get("message_ar", "لا يوجد مقطع مناسب للاستشهاد."), query=q,
                     details={"best_score": r.get("best_score"), "threshold": rag.NO_MATCH_SCORE, "index": index})
    passages = r["passages"]
    simple = {"n_passages": len(passages),
              "passages": [{"cite": p["cite"], "title": p["title"], "page": p["page"], "page_label": p["page_label"] or None,
                            "section": p["section"] or None, "passage": p["passage"], "url": p["url"]} for p in passages],
              "message_en": f"{len(passages)} passage(s) from the indexed documents. Quote them with their citation; "
                            "do not add facts that are not in the passages.",
              "message_ar": f"{len(passages)} مقطعًا من الوثائق المفهرسة. استشهد بها مع مصدرها ولا تضف معلومات غير موجودة فيها."}
    technical = {"passages": [{k2: p[k2] for k2 in ("doc_id", "chunk_id", "page", "page_label", "section", "score",
                                                    "cosine")} for p in passages],
                 "scoring": f"cosine (best 90-word window) + {rag.BM25_WEIGHT} x normalised BM25; no-match below "
                            f"{rag.NO_MATCH_SCORE} or cosine below {rag.MIN_COSINE}",
                 "model": rag.MODEL, "index": index}
    warnings = ["documents_index_outdated"] if index.get("corpus_changed") else []
    if (index.get("store") or {}).get("fallback_reason"):
        warnings.append(rag_store.FALLBACK_WARNING)             # pgvector was asked for; the files answered (reason in technical.index.store)
    return ok(tool, q, simple, technical, warnings=warnings, limitations=["documents_limited"],
              sources=_doc_sources(passages))
