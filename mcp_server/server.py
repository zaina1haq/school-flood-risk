"""MCP server: Sayl, flood screening for Nablus schools — Part A and Part B tools (read-only, local data).

Run (stdio transport, for an MCP client such as the agent of Step 9 or MCP Inspector):

    .venv\\Scripts\\python -m mcp_server.server

Thirteen tools (docs/MCP_TOOLS.md). Part A: search_places, resolve_study_area, point_query, runoff_scenario,
area_by_class, schools_near. Part B (15 Dec): school_profile, schools_in_area, aggregate, list_layers,
describe_layer, pcbs_indicator, search_documents. Every tool is deterministic: the numbers come from the validated
project code, never from the language model. Every answer uses one format (mcp_server/responses.py).
"""
from __future__ import annotations

import src  # noqa: F401  (environment fix before rasterio / pyproj, see src/__init__.py)

import functools
import logging
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations
from pydantic import Field

from mcp_server.data import DataUnavailable
from mcp_server.gazetteer import GazetteerMissing
from mcp_server.responses import error as _error
from mcp_server.tools.area_tools import area_by_class as _area_by_class
from mcp_server.tools.area_tools import runoff_scenario as _runoff_scenario
from mcp_server.tools import library_tools as _lib
from mcp_server.tools import school_tools as _sch
from mcp_server.tools.point_query import point_query as _point_query
from mcp_server.tools.schools_near import schools_near as _schools_near
from mcp_server.tools.search_places import search_places as _search_places
from mcp_server.tools.study_area import resolve_study_area as _resolve_study_area

INSTRUCTIONS = """\
Screening tools for flood susceptibility and modelled runoff in the West Bank (school layer: Nablus
Governorate). Read-only, local data, deterministic results.
How to use them:
1. A place name -> call search_places first. Use a place only when `resolution` is "resolved";
   for "ambiguous" or "needs_confirmation" ask the user to choose one of the results.
2. A named point (city, village, school) has no boundary: area tools need an explicit radius_m.
   If a tool returns needs_radius, ask the user for a distance; never choose one yourself.
3. Rain: rain_mode "forecast" = tomorrow's forecast only (Asia/Hebron day). If no_forecast is returned,
   say so; use an archived day only if the user asks for that date. rain_mode "scenario" needs
   scenario_mm and is hypothetical (not a forecast).
4. Show flood susceptibility (FHI class) and modelled runoff side by side; never combine them, never
   call a place safe, never present results as an official warning. Repeat the disclaimer and the
   relevant limitations from the result. Use the `simple` block for non-experts and `technical` for details.
5. Percentages name their base: `pct_of_valid_area_*` = share of the cells WITH data; `pct_of_whole_area_*` =
   share of all the area's cells. Cells without data are unknown, never "no runoff" or "safe". Read
   `data_coverage_pct`, `fhi_coverage_pct` and `soil_coverage_pct` before summarising an area.
6. schools_near: `all_results_summary` describes every school found; `displayed_results_summary` only the
   listed ones. Never present displayed counts as totals.
7. Errors: no_data = the needed layer has no values there (unknown, not zero); outside_coverage = outside
   the West Bank data; data_unavailable = a local file is missing; internal_error = a software failure.
   None of them means "no flood risk".
8. Schools: school_profile gives the two-part card of ONE school (part 1 susceptibility, part 2 modelled runoff);
   schools_in_area lists the schools inside an area; aggregate counts schools per group. A sorted list names its
   criterion and is a relative order of model values, not a risk ranking; if sorting is not applied (no runoff),
   say so.
9. PCBS statistics (pcbs_indicator): give a value only for the geography and period returned, with its source.
   incompatible_geography = PCBS does not publish it there (never estimate, divide or move values); for an
   ambiguous name ask the user to choose a candidate.
10. Documents (search_documents): quote passages with their `cite`; no_results = no passage is good enough to
    cite, so say that the documents do not cover it. Layers: list_layers / describe_layer.
"""

server = MCPServer(name="school-flood-screening", title="Sayl: flood screening for Nablus schools",
                   instructions=INSTRUCTIONS, version="0.1.0")
log = logging.getLogger("mcp_server")


def guarded(tool: str):
    """Turn an unexpected exception into a structured error (finding F10.12, approved 15 Dec).

    A missing local dataset -> `data_unavailable` (file named relative to the project folder);
    anything else -> `internal_error` with a generic message: no traceback, no exception text and
    no local path reach the client (they go to the server log on stderr). The tools already return
    their expected errors (invalid_input, no_data, ...) as results; this is only the last guard.
    """
    def wrap(fn):
        @functools.wraps(fn)
        def inner(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except (DataUnavailable, GazetteerMissing) as exc:
                log.warning("%s: data unavailable: %s", tool, exc)
                return _error(tool, "data_unavailable", f"A required local dataset is missing on this machine ({exc}).",
                              "مجموعة بيانات محلية مطلوبة غير موجودة على هذا الجهاز.")
            except Exception:                                   # noqa: BLE001 (last guard, logged)
                log.exception("%s: unexpected failure", tool)
                return _error(tool, "internal_error", "The tool failed unexpectedly and produced no result. This is a "
                              "software problem, not a data gap and not a sign that there is no flood risk. Please try "
                              "again or report it.",
                              "تعطلت الأداة بشكل غير متوقع ولم تُنتج نتيجة. هذه مشكلة برمجية، وليست نقصًا في البيانات "
                              "ولا تعني عدم وجود خطر فيضان. الرجاء المحاولة مرة أخرى أو الإبلاغ عنها.")
        return inner
    return wrap


READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

AreaArg = Annotated[dict[str, Any], Field(description=(
    "Area descriptor. One of: {\"type\":\"governorate\",\"name\":\"Nablus\"} | {\"type\":\"governorate\",\"pcode\":\"PSE.001.004\"} | "
    "{\"type\":\"name\",\"name\":\"بيت فوريك\",\"radius_m\":1000} | {\"type\":\"place\",\"place_id\":\"gn:284339\",\"radius_m\":1000} | "
    "{\"type\":\"point\",\"lat\":32.22,\"lon\":35.26,\"radius_m\":500} (or x/y in EPSG:28191) | "
    "{\"type\":\"polygon\",\"geojson\":{...Polygon...},\"crs\":\"EPSG:4326\"} | {\"type\":\"study_area\"}. "
    "Named points and points need radius_m (metres, 0 < r <= 20000); never invent one. A point uses lat/lon OR x/y, "
    "not both. crs: EPSG:4326 (default; OGC:CRS84 accepted) or EPSG:28191."))]
LocationArg = Annotated[dict[str, Any], Field(description=(
    "Exactly ONE location form (several forms -> invalid_input): {\"lat\":32.22,\"lon\":35.26} | {\"x\":174211,\"y\":180788} "
    "(EPSG:28191) | {\"place_id\":\"sch:12111217\"} (from search_places) | {\"name\":\"NBL-1145\"} (must resolve to exactly "
    "one place). Not an area descriptor."))]
RainMode = Annotated[Literal["forecast", "scenario"], Field(description=(
    "forecast = tomorrow's ECMWF IFS forecast (Asia/Hebron day); scenario = the same rain scenario_mm on every cell (hypothetical)."))]
ScenarioMM = Annotated[float | None, Field(description="Rain in mm for rain_mode='scenario' (0-500). Not used with forecast.")]
ForecastDate = Annotated[str | None, Field(description=(
    "Only when the user explicitly asks for another day (YYYY-MM-DD, a real calendar date); the answer is then labelled "
    "archived/not tomorrow."))]
RunId = Annotated[str | None, Field(description=(
    "Only for an explicit model run id (technical use). If forecast_date is also given, both must name the same day, "
    "otherwise invalid_input."))]
SchoolDistance = Annotated[float | None, Field(description=(
    "Optional: split the result into the part within / beyond this distance (m, 0 < d <= 5000) of any school "
    "(Nablus school layer). Only when the user asks; never assumed."))]


@server.tool(name="search_places", title="Search places (Arabic / English)", annotations=READ_ONLY, structured_output=True,
             description=("Find governorates, cities, towns, villages, localities (PCBS codes), refugee camps, schools, "
                          "university campuses and landmarks by name in Arabic or English, using a local gazetteer "
                          "(COD-AB, Ministry of Education 2015, PCBS, GeoNames, OpenStreetMap). "
                          "Returns resolution 'resolved' (one certain place), 'ambiguous' (several places share the name: ask "
                          "the user), 'needs_confirmation' (only similar spellings: ask the user) or 'suggestions' "
                          "(mode='autocomplete'). Each result says whether it is an area with a boundary or a point, and its "
                          "match_quality (exact | variant | approximate). Counts: n_exact, n_variant, n_approximate, "
                          "n_candidates, n_displayed, truncated; when a place is resolved only exact matches are listed and "
                          "the others are counted in n_not_displayed_lower_quality (not 'more results')."))
@guarded("search_places")
def search_places(
    query: Annotated[str, Field(description="Place name as the user wrote it (Arabic or English), max 100 characters.")],
    kinds: Annotated[list[Literal["governorate", "locality", "school", "populated_place", "refugee_camp",
                                  "university", "landmark"]] | None,
                     Field(description="Optional filter on the kind of place.")] = None,
    governorate: Annotated[str | None, Field(description="Optional governorate name or pcode to narrow the search.")] = None,
    mode: Annotated[Literal["search", "autocomplete"], Field(description="'autocomplete' = prefix suggestions while typing.")] = "search",
    limit: Annotated[int, Field(description="Maximum results (1-50).")] = 10,
) -> dict[str, Any]:
    return _search_places(query, kinds=kinds, governorate=governorate, mode=mode, limit=limit)


@server.tool(name="resolve_study_area", title="Check a study area", annotations=READ_ONLY, structured_output=True,
             description=("Turn a governorate, a place + distance, a point + distance, a drawn polygon or the whole study "
                          "area into one checked area: size (km², dunums), data coverage, governorates touched and its "
                          "outline (GeoJSON, EPSG:4326), with the coverage of each layer (FHI and soil storage S). Returns "
                          "area_normalized for reuse in runoff_scenario and area_by_class (not schools_near). Errors: "
                          "needs_radius, ambiguous_place (with candidates), unknown_place, outside_coverage, invalid_input."))
@guarded("resolve_study_area")
def resolve_study_area(area: AreaArg) -> dict[str, Any]:
    return _resolve_study_area(area)


@server.tool(name="point_query", title="What the data say at one place", annotations=READ_ONLY, structured_output=True,
             description=("For one point, school or named place: the flood susceptibility class of its 100 m cell (static, "
                          "FHI) and, separately, the modelled runoff for tomorrow's forecast or a scenario (rain, Ia, Q, "
                          "runoff within 250 m / 500 m, runoff status). Never a combined score."))
@guarded("point_query")
def point_query(location: LocationArg, rain_mode: RainMode = "forecast", scenario_mm: ScenarioMM = None,
                forecast_date: ForecastDate = None, run_id: RunId = None) -> dict[str, Any]:
    return _point_query(location, rain_mode=rain_mode, scenario_mm=scenario_mm, forecast_date=forecast_date, run_id=run_id)


@server.tool(name="runoff_scenario", title="Modelled runoff over an area", annotations=READ_ONLY, structured_output=True,
             description=("Modelled runoff over an area for tomorrow's forecast or a hypothetical uniform rain, over the cells "
                          "with rain, soil and runoff data: pct_of_valid_area_with_runoff (of cells with data), "
                          "pct_of_whole_area_with_runoff (of all cells), pct_of_area_with_data, area with runoff, mean / max "
                          "rain and runoff (mm), total volume (m³). Needs soil storage S only (not FHI): an area without S "
                          "returns no_data. Optional split within / beyond a distance from schools, optional map of runoff "
                          "cells."))
@guarded("runoff_scenario")
def runoff_scenario(area: AreaArg, rain_mode: RainMode = "forecast", scenario_mm: ScenarioMM = None,
                    forecast_date: ForecastDate = None, run_id: RunId = None,
                    school_distance_m: SchoolDistance = None,
                    include_runoff_cells: Annotated[bool, Field(description="Add polygons of the cells with runoff (size-limited).")] = False,
                    ) -> dict[str, Any]:
    return _runoff_scenario(area, rain_mode=rain_mode, scenario_mm=scenario_mm, forecast_date=forecast_date, run_id=run_id,
                            school_distance_m=school_distance_m, include_runoff_cells=include_runoff_cells)


@server.tool(name="area_by_class", title="Area per flood susceptibility class", annotations=READ_ONLY, structured_output=True,
             description=("How much of an area lies in each flood susceptibility (FHI) class 1-5 (km², dunums, % of the "
                          "cells with FHI data) and how much has no FHI data. Static: no rain involved. Needs FHI only: an "
                          "area without FHI returns no_data. Optional split within / beyond a distance from schools, optional "
                          "class polygons for the map (size-limited: too_large for very big areas)."))
@guarded("area_by_class")
def area_by_class(area: AreaArg, school_distance_m: SchoolDistance = None,
                  include_geometry: Annotated[bool, Field(description="Add class polygons for the map (size-limited).")] = False,
                  ) -> dict[str, Any]:
    return _area_by_class(area, school_distance_m=school_distance_m, include_geometry=include_geometry)


@server.tool(name="schools_near", title="Schools near a place", annotations=READ_ONLY, structured_output=True,
             description=("Schools (Ministry of Education 2015, Nablus Governorate) within radius_m of ONE location (point, "
                          "school, place_id or name; not an area descriptor), nearest first, each with its susceptibility "
                          "class and, unless rain_mode='none', its modelled runoff and runoff status. Counts per class / "
                          "status for ALL schools found (all_results_summary) and for the listed ones only "
                          "(displayed_results_summary). Distance = query point to the school's MoE point; the school's values "
                          "are those of the 100 m cell containing it. radius_m is required."))
@guarded("schools_near")
def schools_near(location: LocationArg,
                 radius_m: Annotated[float | None, Field(description="Search distance in metres (required, 0 < r <= 20000).")] = None,
                 rain_mode: Annotated[Literal["forecast", "scenario", "none"],
                                      Field(description="'none' = susceptibility only (no rain needed).")] = "forecast",
                 scenario_mm: ScenarioMM = None, forecast_date: ForecastDate = None, run_id: RunId = None,
                 limit: Annotated[int, Field(description="Maximum schools listed (1-100).")] = 20) -> dict[str, Any]:
    return _schools_near(location, radius_m=radius_m, rain_mode=rain_mode, scenario_mm=scenario_mm,
                         forecast_date=forecast_date, run_id=run_id, limit=limit)


SchoolArg = Annotated[str, Field(description=(
    "ONE school: its id (NBL-1145), its place_id from search_places (sch:12111217), its Ministry code (12111217) or its "
    "name in Arabic or English (must resolve to exactly one school; otherwise ambiguous_place with candidates)."))]
SchoolRainMode = Annotated[Literal["forecast", "scenario", "none"], Field(description=(
    "forecast = tomorrow's forecast; scenario = scenario_mm on every cell (hypothetical); none = susceptibility only."))]


@server.tool(name="school_profile", title="Two-part card of one school", annotations=READ_ONLY, structured_output=True,
             description=("The assessment card of ONE school of the Ministry list (2015, Nablus Governorate): identity "
                          "(names, authority, directorate, PCBS locality), part 1 static flood susceptibility (FHI value and "
                          "class of its 100 m cell) and, separately, part 2 modelled runoff for tomorrow's forecast or a "
                          "scenario (rain, Ia, Q at the school cell, runoff within 250 m / 500 m, runoff_status). The two "
                          "parts are never combined. A school of the Ministry list outside Nablus -> outside_coverage."))
@guarded("school_profile")
def school_profile(school: SchoolArg, rain_mode: SchoolRainMode = "forecast", scenario_mm: ScenarioMM = None,
                   forecast_date: ForecastDate = None, run_id: RunId = None) -> dict[str, Any]:
    return _sch.school_profile(school, rain_mode=rain_mode, scenario_mm=scenario_mm, forecast_date=forecast_date,
                               run_id=run_id)


@server.tool(name="schools_in_area", title="Schools inside an area", annotations=READ_ONLY, structured_output=True,
             description=("The schools (Ministry list 2015, Nablus Governorate) inside a study area (same area descriptors "
                          "as resolve_study_area), each with its susceptibility class and, unless rain_mode='none', its "
                          "modelled runoff and runoff status; counts for ALL schools found and for the listed ones. "
                          "Optional sort_by one forecast indicator (Q, Q_mean_250, Q_max_250, pct_runoff_250, Q_mean_500, "
                          "Q_max_500, pct_runoff_500; largest first) or 'fhi' (static). Without any modelled runoff the list "
                          "is not sorted by a runoff indicator (sorting.applied = false)."))
@guarded("schools_in_area")
def schools_in_area(area: AreaArg, rain_mode: SchoolRainMode = "forecast", scenario_mm: ScenarioMM = None,
                    forecast_date: ForecastDate = None, run_id: RunId = None,
                    sort_by: Annotated[Literal["Q", "Q_mean_250", "Q_max_250", "pct_runoff_250", "Q_mean_500",
                                               "Q_max_500", "pct_runoff_500", "fhi"] | None,
                                       Field(description="Optional sorting criterion (T14); only when the user asks.")] = None,
                    limit: Annotated[int, Field(description="Maximum schools listed (1-323).")] = 50) -> dict[str, Any]:
    return _sch.schools_in_area(area, rain_mode=rain_mode, scenario_mm=scenario_mm, forecast_date=forecast_date,
                                run_id=run_id, sort_by=sort_by, limit=limit)


@server.tool(name="aggregate", title="Count schools per group", annotations=READ_ONLY, structured_output=True,
             description=("Counts of the schools (Ministry list 2015, Nablus Governorate), optionally inside an area, per "
                          "group: fhi_class, runoff_status, directorate, authority or locality (PCBS locality polygon). "
                          "Per group: number of schools, schools per susceptibility class, schools per runoff status, "
                          "schools with runoff at their cell, mean and max runoff at the school cells. Counts only: no "
                          "score, no ranking by risk."))
@guarded("aggregate")
def aggregate(group_by: Annotated[Literal["fhi_class", "runoff_status", "directorate", "authority", "locality"],
                                  Field(description="How to group the schools.")],
              area: Annotated[dict[str, Any] | None, Field(description=(
                  "Optional area descriptor (as resolve_study_area); default: all 323 schools."))] = None,
              rain_mode: SchoolRainMode = "forecast", scenario_mm: ScenarioMM = None,
              forecast_date: ForecastDate = None, run_id: RunId = None) -> dict[str, Any]:
    return _sch.aggregate(group_by, area=area, rain_mode=rain_mode, scenario_mm=scenario_mm,
                          forecast_date=forecast_date, run_id=run_id)


@server.tool(name="list_layers", title="List the data layers", annotations=READ_ONLY, structured_output=True,
             description="The catalogue of the project's layers: id, Arabic / English name, kind, what can be asked, date.")
@guarded("list_layers")
def list_layers() -> dict[str, Any]:
    return _lib.list_layers()


@server.tool(name="describe_layer", title="Describe one data layer", annotations=READ_ONLY, structured_output=True,
             description=("One layer of the catalogue: source, licence, coverage, CRS, resolution, fields and units, date, "
                          "what can be asked, limits; whether its files are on this machine; for forecast layers the "
                          "available runs with their freshness (only 'tomorrow' is tomorrow's forecast)."))
@guarded("describe_layer")
def describe_layer(layer_id: Annotated[str, Field(description="Layer id from list_layers, e.g. 'fhi'.")]) -> dict[str, Any]:
    return _lib.describe_layer(layer_id)


@server.tool(name="pcbs_indicator", title="PCBS statistic", annotations=READ_ONLY, structured_output=True,
             description=("A Palestinian Central Bureau of Statistics value (schools by authority, population census 2017, "
                          "population estimates) for one geography and period, with unit, data type and source link. "
                          "Without `indicator`: the list of indicators and their published levels. Values exist only at "
                          "their published level (country / region / governorate / locality): a drawn area or another "
                          "level -> incompatible_geography (never estimated or divided). Ambiguous names -> ambiguous_place."))
@guarded("pcbs_indicator")
def pcbs_indicator(indicator: Annotated[str | None, Field(description=(
                       "Indicator id, e.g. schools_all_authorities, population_census; empty = list them."))] = None,
                   geography: Annotated[str | None, Field(description=(
                       "PCBS code (1115, 11151215), PS / WB / GS, COD-AB pcode (PSE.001.004), MoE locality code, a "
                       "search_places id (gov:..., loc:...) or a name in Arabic / English."))] = None,
                   period: Annotated[str | None, Field(description=(
                       "Optional period (e.g. 2017, 2024/2025, 2024); default = the latest published."))] = None,
                   ) -> dict[str, Any]:
    return _lib.pcbs_indicator(indicator, geography, period)


@server.tool(name="search_documents", title="Search the project documents", annotations=READ_ONLY, structured_output=True,
             description=("Passages from the indexed documents (Shadeed 2019 / 2023, FEMA P-424 Ch. 5, GADRRRES CSSF, the "
                          "project's methodology, decisions and data sources) that answer a question in Arabic or English, "
                          "each with a citation (document + PDF page or section). no_results = no passage is good enough "
                          "to cite."))
@guarded("search_documents")
def search_documents(query: Annotated[str, Field(description="The question (Arabic or English), max 500 characters.")],
                     k: Annotated[int, Field(description="Maximum passages (1-10).")] = 5) -> dict[str, Any]:
    return _lib.search_documents(query, k)


TOOL_NAMES = ("search_places", "resolve_study_area", "point_query", "runoff_scenario", "area_by_class", "schools_near",
              "school_profile", "schools_in_area", "aggregate", "list_layers", "describe_layer", "pcbs_indicator",
              "search_documents")


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
