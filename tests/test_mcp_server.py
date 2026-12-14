"""Tests for MCP Part A step A7: the six tools through a real MCP client (protocol level).

1. in-process: `mcp.Client(server)` (the same protocol messages, without a subprocess);
2. stdio: the server is started as a separate process (`python -m mcp_server.server`), exactly as
   an agent or MCP Inspector would start it, and every tool is called once.
"""
import asyncio
import sys

import pytest

from src import config
from mcp import Client, StdioServerParameters
from mcp_server.server import TOOL_NAMES, server

pytestmark = [pytest.mark.data,
              pytest.mark.skipif(not config.GAZETTEER_PATH.exists(), reason="gazetteer not built")]

CALLS = {
    "search_places": {"query": "بيت فوريك"},
    "resolve_study_area": {"area": {"type": "governorate", "name": "Nablus"}},
    "point_query": {"location": {"name": "NBL-1145"}, "rain_mode": "scenario", "scenario_mm": 80},
    "runoff_scenario": {"area": {"type": "governorate", "pcode": "PSE.001.004"}, "rain_mode": "scenario", "scenario_mm": 80},
    "area_by_class": {"area": {"type": "governorate", "pcode": "PSE.001.004"}},
    "schools_near": {"location": {"name": "NBL-1145"}, "radius_m": 500, "rain_mode": "scenario", "scenario_mm": 80},
}


def check(name, r):
    assert r.is_error is False, (name, r.content)
    s = r.structured_content
    assert s["ok"] is True and s["tool"] == name and s["disclaimer"]["ar"]
    if name == "search_places":
        assert s["simple"]["resolution"] == "resolved"
    if name == "resolve_study_area":
        assert s["technical"]["cells"] == 60507
    if name == "point_query":
        assert round(s["technical"]["Q_mm"], 6) == 25.289474         # exact value kept (F07, 15 Dec)
        assert s["simple"]["modelled_runoff"]["runoff_display"] == "25.289 mm"
    if name == "runoff_scenario":
        assert round(s["technical"]["summary"]["mean_Q_mm_exact"], 3) == 6.566
    if name == "area_by_class":
        assert [c["cells"] for c in s["technical"]["fhi_classes"]["classes"]] == [0, 1505, 14380, 34777, 9845]
    if name == "schools_near":
        assert s["simple"]["schools"][0]["school_id"] == "NBL-1145"


async def _session(target, calls):
    async with Client(target) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
        out = {name: await c.call_tool(name, args) for name, args in calls.items()}
        return tools, out


def test_tool_list_and_schemas():
    tools, _ = asyncio.run(_session(server, {}))
    assert set(tools) == set(TOOL_NAMES)
    for t in tools.values():
        assert t.description and t.input_schema["type"] == "object" and t.output_schema
        assert t.annotations.read_only_hint is True and t.annotations.destructive_hint is False
    assert tools["resolve_study_area"].input_schema["required"] == ["area"]
    assert "radius_m" in tools["schools_near"].input_schema["properties"]


def test_all_tools_in_process():
    calls = dict(CALLS)
    calls["resolve_study_area"] = {"area": {"type": "governorate", "pcode": "PSE.001.004"}}
    _, out = asyncio.run(_session(server, calls))
    for name, r in out.items():
        check(name, r)


def test_tool_level_errors_keep_the_envelope():
    calls = {"resolve_study_area": {"area": {"type": "name", "name": "Nablus", "radius_m": 500}},
             "schools_near": {"location": {"name": "NBL-1145"}, "rain_mode": "none"}}
    _, out = asyncio.run(_session(server, calls))
    assert out["resolve_study_area"].structured_content["error"]["code"] == "ambiguous_place"
    assert out["schools_near"].structured_content["error"]["code"] == "needs_radius"


def test_wrong_types_are_rejected_by_the_protocol_layer():
    _, out = asyncio.run(_session(server, {"schools_near": {"location": {"name": "NBL-1145"}, "radius_m": "far"}}))
    assert out["schools_near"].is_error is True


def test_all_tools_over_stdio_subprocess():
    params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.server"], cwd=str(config.ROOT))
    calls = dict(CALLS)
    calls["resolve_study_area"] = {"area": {"type": "governorate", "pcode": "PSE.001.004"}}
    tools, out = asyncio.run(asyncio.wait_for(_session(params, calls), timeout=120))
    assert set(tools) == set(TOOL_NAMES)
    for name, r in out.items():
        check(name, r)
