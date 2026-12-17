"""MCP Part B (15 Dec): school_profile, schools_in_area, aggregate, list_layers, describe_layer, pcbs_indicator,
search_documents — direct calls and through a real MCP client (in-process and stdio)."""
import asyncio
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from src import config
from mcp import Client, StdioServerParameters
from mcp_server import server as srv
from mcp_server.responses import ERROR_CODES
from mcp_server.tools import library_tools as L
from mcp_server.tools import school_tools as S

pytestmark = [pytest.mark.data,
              pytest.mark.skipif(not (config.GAZETTEER_PATH.exists() and config.SCHOOLS_PRIMARY_PATH.exists()),
                                 reason="gazetteer or school layer not on this machine")]
needs_pcbs = pytest.mark.skipif(not config.PCBS_INDICATORS_PATH.exists(), reason="PCBS files not built")
needs_rag = pytest.mark.skipif(not (config.ROOT / "rag" / "index" / "chunks.jsonl").exists(), reason="RAG index missing")
SCREEN = str(config.RESULTS / "school_screening_nablus_{}.csv")
ON_14_DEC = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)          # no run for 15 Dec
NABLUS = {"type": "governorate", "pcode": "PSE.001.004"}


def screening(run):
    return pd.read_csv(SCREEN.format(run), encoding="utf-8-sig").set_index("school_id")


def walk_keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from walk_keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_keys(v)


def no_combined_score(r):
    keys = {k.lower() for k in walk_keys(r["simple"])}
    assert not any(w in k for k in keys for w in ("score", "risk", "probability", "safe")), keys


# ------------------------------------------------------------------------------------------- school_profile
def test_profile_two_parts_reproduce_the_qgis_reference_and_the_screening_table():
    r = S.school_profile("NBL-1145", rain_mode="scenario", scenario_mm=80)
    assert r["ok"]
    p1, p2 = r["simple"]["part1_static_susceptibility"], r["simple"]["part2_modelled_runoff"]
    assert (p1["fhi"], p1["fhi_class"]) == (6.99, 5)
    assert p2["runoff_display"] == "25.289 mm" and p2["status"] == "runoff_at_school"
    t = screening("TEST_uniform80").loc["NBL-1145"]
    rep = r["technical"]["cell_report"]
    assert rep["Q_mm"] == pytest.approx(t["Q_mm"], abs=1e-6) and rep["runoff_status"] == t["runoff_status"]
    assert rep["i2_500"]["pct_cells_with_runoff"] == pytest.approx(t["pct_runoff_500"], abs=0.05)
    assert "shown_separately_en" in r["simple"]
    no_combined_score(r)


def test_profile_accepts_id_place_id_code_and_name():
    ids = {S.school_profile(x, rain_mode="none")["simple"]["school_id"]
           for x in ("NBL-1145", "nbl-1145", "sch:12111217", "12111217", "ibn elhayatham basic for boys")}
    assert ids == {"NBL-1145"}


@needs_pcbs
def test_profile_identity_and_pcbs_locality():
    r = S.school_profile("NBL-1145", rain_mode="none")
    loc = r["simple"]["pcbs_locality"]
    assert loc["pcbs_code"] == "11150920" and loc["name_ar"] == "نابلس"
    assert "pcbs_localities" in [s["key"] for s in r["sources"]]
    assert r["simple"]["part2_modelled_runoff"] is None and r["simple"]["part2_note_en"]


@pytest.mark.parametrize("school, code", [
    ("NBL-9999", "unknown_place"), ("sch:10111007", "outside_coverage"),    # a Jenin school of the Ministry list
    ("masqat secondary boys school", "ambiguous_place"), ("", "invalid_input"), ("x" * 101, "invalid_input"),
])
def test_profile_errors(school, code):
    r = S.school_profile(school, rain_mode="none")
    assert r["ok"] is False and r["error"]["code"] == code
    if code == "ambiguous_place":
        assert len(r["error"]["candidates"]) == 2


def test_profile_never_presents_an_archive_as_tomorrow():
    r = S.school_profile("NBL-1145", now=ON_14_DEC)
    assert r["ok"] is False and r["error"]["code"] == "no_forecast"
    r = S.school_profile("NBL-1145", forecast_date="2026-12-12", now=ON_14_DEC)
    assert r["ok"] and r["simple"]["rain_source"]["is_tomorrow"] is False and "forecast_archived" in r["warnings"]


# ------------------------------------------------------------------------------------------- schools_in_area
def test_in_area_archived_forecast_equals_the_screening_table_for_all_schools():
    run = "ecmwf_ifs_2026121106_for20261212"
    r = S.schools_in_area(NABLUS, forecast_date="2026-12-12", limit=323, now=ON_14_DEC)
    assert r["ok"] and r["simple"]["group"]["schools_found"] == 323 and not r["simple"]["group"]["truncated"]
    t = screening(run)
    got = {x["school_id"]: x["modelled_runoff"]["status"] for x in r["simple"]["schools"]}
    assert got == t["runoff_status"].to_dict()
    fhi = {x["school_id"]: x["static_susceptibility"]["fhi_class"] for x in r["simple"]["schools"]}
    assert fhi == t["fhi_class"].astype(int).to_dict()


def test_in_area_circle_equals_schools_near():
    from mcp_server.tools.schools_near import schools_near
    a = S.schools_in_area({"type": "place", "place_id": "loc:151215", "radius_m": 3000}, rain_mode="none", limit=100)
    n = schools_near({"place_id": "loc:151215"}, radius_m=3000, rain_mode="none", limit=100)
    assert {x["school_id"] for x in a["simple"]["schools"]} == {x["school_id"] for x in n["simple"]["schools"]}


def test_in_area_sorting_t14():
    r = S.schools_in_area(NABLUS, rain_mode="scenario", scenario_mm=80, sort_by="pct_runoff_500", limit=323)
    assert r["simple"]["sorting"]["applied"] and "not a risk ranking" in r["simple"]["sorting"]["message_en"]
    rows = r["simple"]["schools"]
    keys = [(-x["sort_value"], -(x["static_susceptibility"]["fhi"] or -1), x["school_id"]) for x in rows]
    assert keys == sorted(keys)
    f = S.schools_in_area(NABLUS, rain_mode="none", sort_by="fhi", limit=323)["simple"]["schools"]
    vals = [x["static_susceptibility"]["fhi"] for x in f if x["static_susceptibility"]["fhi"] is not None]
    assert vals == sorted(vals, reverse=True)


def test_in_area_no_runoff_is_not_sorted_and_fhi_is_offered():
    r = S.schools_in_area(NABLUS, forecast_date="2026-12-13", sort_by="Q", limit=10, now=ON_14_DEC)
    s = r["simple"]["sorting"]
    assert s["applied"] is False and s["offer"] == "fhi" and "sort_not_applied_no_runoff" in r["warnings"]
    ids = [x["school_id"] for x in r["simple"]["schools"]]
    assert ids == sorted(ids) and all("sort_value" not in x for x in r["simple"]["schools"])


def test_in_area_counts_scope_and_truncation():
    r = S.schools_in_area(NABLUS, rain_mode="scenario", scenario_mm=50, limit=5)
    g = r["simple"]["group"]
    assert g["truncated"] and "more_results_not_shown" in r["warnings"] and g["schools_shown"] == 5
    assert sum(g["all_results_summary"]["by_runoff_status"].values()) == 323
    assert sum(g["displayed_results_summary"]["by_runoff_status"].values()) == 5
    no_combined_score(r)


@pytest.mark.parametrize("kwargs, code", [
    (dict(area={"type": "governorate", "name": "Hebron"}, rain_mode="none"), "no_results"),
    (dict(area=NABLUS, sort_by="danger"), "invalid_input"),
    (dict(area=NABLUS, rain_mode="none", sort_by="Q"), "invalid_input"),
    (dict(area=NABLUS, rain_mode="none", limit=0), "invalid_input"),
    (dict(area={"type": "name", "name": "Beita", "radius_m": 1000}, rain_mode="none"), "ambiguous_place"),
    (dict(area={"type": "place", "place_id": "loc:151215"}, rain_mode="none"), "needs_radius"),
])
def test_in_area_errors(kwargs, code):
    r = S.schools_in_area(**kwargs)
    assert r["ok"] is False and r["error"]["code"] == code


# ------------------------------------------------------------------------------------------- aggregate
def test_aggregate_by_fhi_class_and_status_match_the_screening_table():
    t = screening("TEST_uniform80")
    r = S.aggregate("fhi_class", rain_mode="scenario", scenario_mm=80)
    assert {g["group"]: g["n_schools"] for g in r["simple"]["groups"]} == t["fhi_class"].astype(int).value_counts().to_dict()
    r = S.aggregate("runoff_status", rain_mode="scenario", scenario_mm=80)
    assert {g["group"]: g["n_schools"] for g in r["simple"]["groups"]} == t["runoff_status"].value_counts().to_dict()
    no_combined_score(r)


@needs_pcbs
def test_aggregate_by_pcbs_locality():
    r = S.aggregate("locality", rain_mode="none")
    groups = r["simple"]["groups"]
    assert sum(g["n_schools"] for g in groups) == 323 and all(len(g["group"]) == 8 for g in groups)
    assert "pcbs_localities" in [s["key"] for s in r["sources"]]
    assert "PCBS polygon" in r["technical"]["locality_rule"]


def test_aggregate_in_an_area_and_errors():
    r = S.aggregate("directorate", area={"type": "place", "place_id": "loc:151215", "radius_m": 3000}, rain_mode="none")
    n = S.schools_in_area({"type": "place", "place_id": "loc:151215", "radius_m": 3000}, rain_mode="none")
    assert r["simple"]["n_schools"] == n["simple"]["group"]["schools_found"]
    assert S.aggregate("danger")["error"]["code"] == "invalid_input"
    assert S.aggregate("runoff_status", rain_mode="none")["error"]["code"] == "invalid_input"


# ------------------------------------------------------------------------------------------- catalogue
def test_list_and_describe_layers_include_the_gazetteer():
    r = L.list_layers()
    ids = [x["id"] for x in r["simple"]["layers"]]
    assert "gazetteer" in ids and len(ids) == len(set(ids))
    d = L.describe_layer("gazetteer")
    assert d["ok"] and d["simple"]["on_this_machine"]["available"] is True
    assert "pcbs_polygon_representative_point" in d["simple"]["layer"]["fields"]["location_method"]
    u = L.describe_layer("rivers")
    assert u["error"]["code"] == "invalid_input" and "fhi" in u["error"]["details"]["available"]


def test_describe_forecast_layer_lists_runs_with_freshness():
    d = L.describe_layer("rain_forecast", now=ON_14_DEC)
    runs = d["simple"]["forecast_runs"]
    assert runs and all(x["freshness_status"] != "tomorrow" for x in runs)      # nothing for 15 Dec
    assert {"2026-12-12", "2026-12-13"} <= {x["forecast_day"] for x in runs}


# ------------------------------------------------------------------------------------------- pcbs_indicator
@needs_pcbs
def test_pcbs_values_at_their_published_level():
    lst = L.pcbs_indicator()
    assert len(lst["simple"]["indicators"]) == 8
    r = L.pcbs_indicator("schools_all_authorities", "نابلس")
    assert r["simple"]["value"] == 347 and r["simple"]["period"] == "2024/2025" and r["sources"][0]["url"]
    assert L.pcbs_indicator("schools_all_authorities", "1115", "2014/2015")["simple"]["value"] == 303
    for g in ("loc:151215", "بيتا", "11151215"):
        assert L.pcbs_indicator("population_census", g)["simple"]["value"] == 11682
    assert "pcbs_published_level" in [x["key"] for x in r["limitations"]]


@needs_pcbs
@pytest.mark.parametrize("kwargs, code", [
    (dict(indicator="schools_all_authorities", geography="loc:151215"), "incompatible_geography"),
    (dict(indicator="schools_all_authorities", geography={"type": "Polygon", "coordinates": []}), "incompatible_geography"),
    (dict(indicator="schools_all_authorities", geography="1115", period="1990"), "no_results"),
    (dict(indicator="rainfall", geography="1115"), "invalid_input"),
    (dict(indicator="schools_all_authorities", geography="Atlantis"), "unknown_place"),
    (dict(indicator="schools_all_authorities"), "invalid_input"),
])
def test_pcbs_errors(kwargs, code):
    r = L.pcbs_indicator(**kwargs)
    assert r["ok"] is False and r["error"]["code"] == code and code in ERROR_CODES


@needs_pcbs
def test_pcbs_ambiguous_name_returns_candidates():
    from src import pcbs
    cw = pcbs.load_crosswalk()
    loc = cw[cw.geography_level == "locality"]
    dup = loc[loc.pcbs_name_ar.duplicated(keep=False)].pcbs_name_ar
    if dup.empty:
        pytest.skip("no duplicated locality name")
    r = L.pcbs_indicator("population_census", dup.iloc[0])
    assert r["error"]["code"] == "ambiguous_place" and len(r["error"]["candidates"]) >= 2


# ------------------------------------------------------------------------------------------- search_documents
@needs_rag
def test_documents_answer_with_page_citations_in_arabic_and_english():
    r = L.search_documents("ما هي طريقة رقم المنحنى لحساب الجريان؟", 3)
    assert r["ok"] and r["simple"]["passages"]
    assert all(("PDF p." in p["cite"]) or ("section" in p["cite"]) for p in r["simple"]["passages"])
    assert {p["doc_id"] for p in r["technical"]["passages"]} & {"shadeed_2019", "shadeed_2023", "nrcs_neh630_ch10"}  # NEH 630 ch. 10 (the CN source) added 17 Dec
    assert all(s["licence"] for s in r["sources"])
    e = L.search_documents("How should schools prepare for floods and evacuate students?", 3)
    assert e["ok"] and e["simple"]["n_passages"] >= 1


@needs_rag
def test_documents_no_match_is_not_a_weak_citation():
    r = L.search_documents("best pizza recipe in Rome", 3)
    assert r["ok"] is False and r["error"]["code"] == "no_results"
    assert r["error"]["details"]["best_score"] < r["error"]["details"]["threshold"]


@pytest.mark.parametrize("kwargs", [dict(query=""), dict(query="x" * 501), dict(query="flood", k=0),
                                    dict(query="flood", k=11), dict(query="flood", k=True)])
def test_documents_invalid_input(kwargs):
    assert L.search_documents(**kwargs)["error"]["code"] == "invalid_input"


def test_missing_data_and_model_become_data_unavailable(monkeypatch):
    from src import pcbs, rag

    def missing(*a, **k):
        raise FileNotFoundError(2, "No such file", str(config.PCBS_INDICATORS_PATH))

    monkeypatch.setattr(pcbs, "indicator", missing)
    r = srv.pcbs_indicator("schools_all_authorities", "1115")
    assert r["error"]["code"] == "data_unavailable" and "data/processed/pcbs" in r["error"]["message_en"]
    assert str(config.ROOT) not in r["error"]["message_en"]

    def no_model(*a, **k):
        raise ImportError("fastembed")

    monkeypatch.setattr(rag, "search_documents", no_model)
    monkeypatch.setattr(rag, "INDEX_DIR", config.ROOT / "rag" / "index")
    if (rag.INDEX_DIR / "chunks.jsonl").exists():
        r = srv.search_documents("flood")
        assert r["error"]["code"] == "data_unavailable" and "embedding model" in r["error"]["message_en"]


# ------------------------------------------------------------------------------------------- protocol
PART_B_CALLS = {
    "school_profile": {"school": "NBL-1145", "rain_mode": "scenario", "scenario_mm": 80},
    "schools_in_area": {"area": NABLUS, "rain_mode": "scenario", "scenario_mm": 80, "sort_by": "Q", "limit": 3},
    "aggregate": {"group_by": "fhi_class", "rain_mode": "none"},
    "list_layers": {},
    "describe_layer": {"layer_id": "fhi"},
}
if config.PCBS_INDICATORS_PATH.exists():
    PART_B_CALLS["pcbs_indicator"] = {"indicator": "schools_all_authorities", "geography": "1115"}
if (config.ROOT / "rag" / "index" / "chunks.jsonl").exists():
    PART_B_CALLS["search_documents"] = {"query": "SCS curve number runoff equation", "k": 2}


async def _session(target, calls):
    async with Client(target) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
        return tools, {n: await c.call_tool(n, a) for n, a in calls.items()}


def _check(out):
    for name, r in out.items():
        assert r.is_error is False, (name, r.content)
        s = r.structured_content
        assert s["ok"] is True and s["tool"] == name and s["disclaimer"]["ar"], name
    p = out["school_profile"].structured_content["simple"]
    assert p["part2_modelled_runoff"]["runoff_display"] == "25.289 mm"


def test_thirteen_tools_in_process():
    tools, out = asyncio.run(_session(srv.server, PART_B_CALLS))
    assert len(tools) == 13 == len(srv.TOOL_NAMES) and set(tools) == set(srv.TOOL_NAMES)
    for t in tools.values():
        assert t.annotations.read_only_hint is True and t.output_schema
    _check(out)


def test_part_b_over_stdio_subprocess():
    """Real stdio client following the production contract: the cache folder resolved HERE is forwarded
    explicitly (AUD2-F01 follow-up); the subprocess never relies on its own platform default."""
    from src.model_cache import client_env
    params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.server"], cwd=str(config.ROOT),
                                   env=client_env())
    tools, out = asyncio.run(asyncio.wait_for(_session(params, PART_B_CALLS), timeout=180))
    assert set(tools) == set(srv.TOOL_NAMES)
    _check(out)


# ---------------------------------------------------------------- AUD2-F01: model cache in a subprocess
def _stdio(env, calls):
    params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.server"], cwd=str(config.ROOT),
                                   env=env)
    return asyncio.run(asyncio.wait_for(_session(params, calls), timeout=180))


def test_model_cache_is_resolved_explicitly_in_a_fixed_order(tmp_path):
    """Deterministic: explicit environments only, nothing depends on this machine's user folder."""
    from src.model_cache import platform_default, resolve_cache_dir
    a, b = tmp_path / "a", tmp_path / "b"
    assert resolve_cache_dir({"SFR_MODEL_CACHE": str(a), "FASTEMBED_CACHE_PATH": str(b)}) == (a, "SFR_MODEL_CACHE")
    assert resolve_cache_dir({"FASTEMBED_CACHE_PATH": str(b)}) == (b, "FASTEMBED_CACHE_PATH")
    assert resolve_cache_dir({"SFR_MODEL_CACHE": "  "}) == (platform_default(), "platform_default")
    default = platform_default()
    assert default.is_absolute() and default.name == "fastembed_cache"
    assert "zaina" not in (config.ROOT / "src" / "model_cache.py").read_text(encoding="utf-8").lower()


def test_platform_default_comes_from_platformdirs_not_from_a_user_name(monkeypatch, tmp_path):
    import platformdirs
    from src import model_cache
    calls = []

    def fake(appname, appauthor=None, opinion=True):
        calls.append((appname, appauthor, opinion))
        return str(tmp_path / "os_cache" / appname)
    monkeypatch.setattr(platformdirs, "user_cache_dir", fake)
    assert model_cache.platform_default() == tmp_path / "os_cache" / "fastembed_cache"
    assert calls == [("fastembed_cache", False, False)]
    assert model_cache.resolve_cache_dir({}) == (tmp_path / "os_cache" / "fastembed_cache", "platform_default")


def test_client_env_forwards_the_folder_resolved_in_the_parent(monkeypatch, tmp_path):
    """The production MCP client contract: SFR_MODEL_CACHE = the PARENT's resolved folder, downloads off."""
    import platformdirs
    from src.model_cache import client_env
    monkeypatch.setattr(platformdirs, "user_cache_dir", lambda *a, **k: str(tmp_path / "parent_default"))
    assert client_env(environ={}) == {"SFR_MODEL_CACHE": str(tmp_path / "parent_default"), "HF_HUB_OFFLINE": "1"}
    assert client_env(environ={"FASTEMBED_CACHE_PATH": str(tmp_path / "f")})["SFR_MODEL_CACHE"] == str(tmp_path / "f")
    assert client_env(environ={"SFR_MODEL_CACHE": str(tmp_path / "s"), "FASTEMBED_CACHE_PATH": "x"},
                      base={"PATH": "p"}, offline=False) == {"PATH": "p", "SFR_MODEL_CACHE": str(tmp_path / "s")}


def test_load_embedder_passes_the_resolved_folder_and_never_downloads_for_a_search(monkeypatch, tmp_path):
    import fastembed
    from src import rag
    from src.model_cache import ModelUnavailable
    seen = {}

    class Fake:
        def __init__(self, model, cache_dir=None, local_files_only=None):
            seen.update(model=model, cache_dir=cache_dir, local_files_only=local_files_only)
    monkeypatch.setattr(fastembed, "TextEmbedding", Fake)
    rag.load_embedder(environ={"SFR_MODEL_CACHE": str(tmp_path / "m")})
    assert seen == {"model": rag.MODEL, "cache_dir": str(tmp_path / "m"), "local_files_only": True}

    class Missing:
        def __init__(self, *a, **k):
            raise ValueError("model files not found")
    monkeypatch.setattr(fastembed, "TextEmbedding", Missing)
    with pytest.raises(ModelUnavailable) as e:
        rag.load_embedder(environ={"SFR_MODEL_CACHE": str(tmp_path / "m")})
    assert "$SFR_MODEL_CACHE" in str(e.value) and str(tmp_path) not in str(e.value)


def _model_at_platform_default() -> str | None:
    """None if the model loads offline from the platform default folder, else why not (deployment prerequisite)."""
    from src import rag
    from src.model_cache import ModelUnavailable
    try:
        rag.load_embedder(environ={})
        return None
    except ModelUnavailable as exc:
        return str(exc)


@needs_rag
@pytest.mark.deployment
def test_deployment_check_zero_config_subprocess_finds_a_model_at_the_platform_default():
    """DEPLOYMENT CHECK, not part of the production contract: a client that forwards NOTHING still works
    when the model was provisioned at the platform default of the account running the server. If that
    prerequisite is absent (e.g. a sandbox whose platform default is another folder) the check is not run
    and the reason is reported; the contract tests above and below still run."""
    why = _model_at_platform_default()
    if why:
        pytest.skip(f"DEPLOYMENT PREREQUISITE ABSENT: no model at the platform default ({why})")
    from mcp.client.stdio import get_default_environment
    env = {"HF_HUB_OFFLINE": "1"}
    assert not {"SFR_MODEL_CACHE", "FASTEMBED_CACHE_PATH"} & set(get_default_environment() | env)
    _, out = _stdio(env, {"search_documents": {"query": "SCS curve number runoff equation", "k": 2}})
    s = out["search_documents"].structured_content
    assert s["ok"] is True and s["simple"]["n_passages"] >= 1 and s["simple"]["passages"][0]["cite"]


@needs_rag
def test_cache_folder_resolved_in_the_parent_is_forwarded_and_retrieval_works_offline():
    """Real offline stdio retrieval with the provisioned model, through the production contract (client_env)."""
    from src.model_cache import client_env, resolve_cache_dir
    env = client_env()
    assert env["SFR_MODEL_CACHE"] == str(resolve_cache_dir()[0]) and env["HF_HUB_OFFLINE"] == "1"
    _, out = _stdio(env, {"search_documents": {"query": "SCS curve number runoff equation", "k": 2}})
    s = out["search_documents"].structured_content
    assert s["ok"] is True and s["simple"]["n_passages"] >= 1 and s["simple"]["passages"][0]["cite"]


@needs_rag
def test_empty_cache_folder_gives_a_structured_error_and_nothing_is_downloaded(tmp_path):
    empty = tmp_path / "empty_model_cache"
    empty.mkdir()
    env = {"SFR_MODEL_CACHE": str(empty), "HF_HUB_OFFLINE": "1"}
    _, out = _stdio(env, {"search_documents": {"query": "SCS curve number runoff equation", "k": 2},
                          "list_layers": {}})
    r = out["search_documents"]
    s = r.structured_content
    assert s["ok"] is False and s["error"]["code"] == "data_unavailable"
    text = str(s)
    assert "SFR_MODEL_CACHE" in text and "provision_rag_model.py" in text
    assert str(tmp_path) not in text and str(config.ROOT) not in text           # no local paths to the client
    assert out["list_layers"].structured_content["ok"] is True                   # other tools unaffected
    assert not [p for p in empty.rglob("*") if p.is_file() and p.stat().st_size > 1_000_000]   # no model copy


_REDIRECTED_SERVER = ("import sys, platformdirs, runpy; d = sys.argv[1]; "
                      "platformdirs.user_cache_dir = lambda *a, **k: d; "
                      "sys.argv = sys.argv[:1]; runpy.run_module('mcp_server.server', run_name='__main__')")


@needs_rag
def test_forwarding_works_even_when_the_subprocess_platform_default_is_another_empty_folder(tmp_path):
    """Codex's sandbox, reproduced: the server's own platform default is an empty folder (another account or
    sandbox). With the parent's folder forwarded (client_env) retrieval still works offline; without it the
    answer is a structured data_unavailable, never a crash or a download."""
    from src.model_cache import client_env
    empty = tmp_path / "other_account_cache"
    empty.mkdir()
    call = {"search_documents": {"query": "SCS curve number runoff equation", "k": 1}}

    def through(env):
        params = StdioServerParameters(command=sys.executable, args=["-c", _REDIRECTED_SERVER, str(empty)],
                                       cwd=str(config.ROOT), env=env)
        return asyncio.run(asyncio.wait_for(_session(params, call), timeout=180))[1]["search_documents"]
    assert through(client_env()).structured_content["ok"] is True
    s = through({"HF_HUB_OFFLINE": "1"}).structured_content
    assert s["ok"] is False and s["error"]["code"] == "data_unavailable"
    assert not [p for p in empty.rglob("*") if p.is_file() and p.stat().st_size > 1_000_000]
