"""MCP server: School Flood Exposure Screening — Part A tools (read-only, local data).

Run (stdio transport, for an MCP client such as the agent of Step 9 or MCP Inspector):

    .venv\\Scripts\\python -m mcp_server.server

Six tools (docs/MCP_TOOLS.md): search_places, resolve_study_area, point_query, runoff_scenario,
area_by_class, schools_near. Every tool is deterministic: the numbers come from the validated
project code, never from the language model. Every answer uses one format (mcp_server/responses.py).
"""
from __future__ import annotations

import src  # noqa: F401  (environment fix before rasterio / pyproj, see src/__init__.py)

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations
from pydantic import Field

from mcp_server.tools.area_tools import area_by_class as _area_by_class
from mcp_server.tools.area_tools import runoff_scenario as _runoff_scenario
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
"""

server = MCPServer(name="school-flood-screening", title="School Flood Exposure Screening (Part A)",
                   instructions=INSTRUCTIONS, version="0.1.0")
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

AreaArg = Annotated[dict[str, Any], Field(description=(
    "Area descriptor. One of: {\"type\":\"governorate\",\"name\":\"Nablus\"} | {\"type\":\"governorate\",\"pcode\":\"PSE.001.004\"} | "
    "{\"type\":\"name\",\"name\":\"بيت فوريك\",\"radius_m\":1000} | {\"type\":\"place\",\"place_id\":\"gn:284339\",\"radius_m\":1000} | "
    "{\"type\":\"point\",\"lat\":32.22,\"lon\":35.26,\"radius_m\":500} (or x/y in EPSG:28191) | "
    "{\"type\":\"polygon\",\"geojson\":{...Polygon...},\"crs\":\"EPSG:4326\"} | {\"type\":\"study_area\"}. "
    "Named points and points need radius_m (metres, 0 < r <= 20000); never invent one."))]
LocationArg = Annotated[dict[str, Any], Field(description=(
    "One location: {\"lat\":32.22,\"lon\":35.26} | {\"x\":174211,\"y\":180788} (EPSG:28191) | "
    "{\"place_id\":\"sch:12111217\"} (from search_places) | {\"name\":\"NBL-1145\"} (must resolve to exactly one place)."))]
RainMode = Annotated[Literal["forecast", "scenario"], Field(description=(
    "forecast = tomorrow's ECMWF IFS forecast (Asia/Hebron day); scenario = the same rain scenario_mm on every cell (hypothetical)."))]
ScenarioMM = Annotated[float | None, Field(description="Rain in mm for rain_mode='scenario' (0-500). Not used with forecast.")]
ForecastDate = Annotated[str | None, Field(description=(
    "Only when the user explicitly asks for another day (YYYY-MM-DD); the answer is then labelled archived/not tomorrow."))]
RunId = Annotated[str | None, Field(description="Only for an explicit model run id (technical use).")]
SchoolDistance = Annotated[float | None, Field(description=(
    "Optional: split the result into the part within / beyond this distance (m, 0 < d <= 5000) of any school "
    "(Nablus school layer). Only when the user asks; never assumed."))]


@server.tool(name="search_places", title="Search places (Arabic / English)", annotations=READ_ONLY, structured_output=True,
             description=("Find governorates, cities, towns, villages, localities (PCBS codes) and schools by name in "
                          "Arabic or English, using a local gazetteer (COD-AB, Ministry of Education 2015, GeoNames). "
                          "Returns resolution 'resolved' (one certain place), 'ambiguous' (several places share the name: ask "
                          "the user), 'needs_confirmation' (only similar spellings: ask the user) or 'suggestions' "
                          "(mode='autocomplete'). Each result says whether it is an area with a boundary or a point."))
def search_places(
    query: Annotated[str, Field(description="Place name as the user wrote it (Arabic or English), max 100 characters.")],
    kinds: Annotated[list[Literal["governorate", "locality", "school", "populated_place"]] | None,
                     Field(description="Optional filter on the kind of place.")] = None,
    governorate: Annotated[str | None, Field(description="Optional governorate name or pcode to narrow the search.")] = None,
    mode: Annotated[Literal["search", "autocomplete"], Field(description="'autocomplete' = prefix suggestions while typing.")] = "search",
    limit: Annotated[int, Field(description="Maximum results (1-50).")] = 10,
) -> dict[str, Any]:
    return _search_places(query, kinds=kinds, governorate=governorate, mode=mode, limit=limit)


@server.tool(name="resolve_study_area", title="Check a study area", annotations=READ_ONLY, structured_output=True,
             description=("Turn a governorate, a place + distance, a point + distance, a drawn polygon or the whole study "
                          "area into one checked area: size (km², dunums), data coverage, governorates touched and its "
                          "outline (GeoJSON, EPSG:4326). Returns area_normalized for reuse in the other area tools. Errors: "
                          "needs_radius, ambiguous_place (with candidates), unknown_place, outside_coverage, invalid_input."))
def resolve_study_area(area: AreaArg) -> dict[str, Any]:
    return _resolve_study_area(area)


@server.tool(name="point_query", title="What the data say at one place", annotations=READ_ONLY, structured_output=True,
             description=("For one point, school or named place: the flood susceptibility class of its 100 m cell (static, "
                          "FHI) and, separately, the modelled runoff for tomorrow's forecast or a scenario (rain, Ia, Q, "
                          "runoff within 250 m / 500 m, runoff status). Never a combined score."))
def point_query(location: LocationArg, rain_mode: RainMode = "forecast", scenario_mm: ScenarioMM = None,
                forecast_date: ForecastDate = None, run_id: RunId = None) -> dict[str, Any]:
    return _point_query(location, rain_mode=rain_mode, scenario_mm=scenario_mm, forecast_date=forecast_date, run_id=run_id)


@server.tool(name="runoff_scenario", title="Modelled runoff over an area", annotations=READ_ONLY, structured_output=True,
             description=("Modelled runoff over an area for tomorrow's forecast or a hypothetical uniform rain: share and "
                          "area with runoff, mean / max rain and runoff (mm), total volume (m³). Optional split within / "
                          "beyond a distance from schools, optional map of runoff cells."))
def runoff_scenario(area: AreaArg, rain_mode: RainMode = "forecast", scenario_mm: ScenarioMM = None,
                    forecast_date: ForecastDate = None, run_id: RunId = None,
                    school_distance_m: SchoolDistance = None,
                    include_runoff_cells: Annotated[bool, Field(description="Add polygons of the cells with runoff (size-limited).")] = False,
                    ) -> dict[str, Any]:
    return _runoff_scenario(area, rain_mode=rain_mode, scenario_mm=scenario_mm, forecast_date=forecast_date, run_id=run_id,
                            school_distance_m=school_distance_m, include_runoff_cells=include_runoff_cells)


@server.tool(name="area_by_class", title="Area per flood susceptibility class", annotations=READ_ONLY, structured_output=True,
             description=("How much of an area lies in each flood susceptibility (FHI) class 1-5 (km², dunums, %). Static: no "
                          "rain involved. Optional split within / beyond a distance from schools, optional class polygons "
                          "for the map (size-limited: too_large for very big areas)."))
def area_by_class(area: AreaArg, school_distance_m: SchoolDistance = None,
                  include_geometry: Annotated[bool, Field(description="Add class polygons for the map (size-limited).")] = False,
                  ) -> dict[str, Any]:
    return _area_by_class(area, school_distance_m=school_distance_m, include_geometry=include_geometry)


@server.tool(name="schools_near", title="Schools near a place", annotations=READ_ONLY, structured_output=True,
             description=("Schools (Ministry of Education 2015, Nablus Governorate) within radius_m of a place, nearest first, "
                          "each with its susceptibility class and, unless rain_mode='none', its modelled runoff and runoff "
                          "status; plus counts per class / status. radius_m is required."))
def schools_near(location: LocationArg,
                 radius_m: Annotated[float | None, Field(description="Search distance in metres (required, 0 < r <= 20000).")] = None,
                 rain_mode: Annotated[Literal["forecast", "scenario", "none"],
                                      Field(description="'none' = susceptibility only (no rain needed).")] = "forecast",
                 scenario_mm: ScenarioMM = None, forecast_date: ForecastDate = None, run_id: RunId = None,
                 limit: Annotated[int, Field(description="Maximum schools listed (1-100).")] = 20) -> dict[str, Any]:
    return _schools_near(location, radius_m=radius_m, rain_mode=rain_mode, scenario_mm=scenario_mm,
                         forecast_date=forecast_date, run_id=run_id, limit=limit)


TOOL_NAMES = ("search_places", "resolve_study_area", "point_query", "runoff_scenario", "area_by_class", "schools_near")


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
