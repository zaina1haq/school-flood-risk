# H9 — Assistant ↔ interface contract (final)

**Status:** final. Basmala's proposal of 14 Dec (`a524aaf`) with Zaina's additions of 15 Dec
(`docs/PRE_AGENT_STABILIZATION.md` §5), **accepted by Basmala on 16 Dec**. Zaina's §5 is the reference for the
MCP side; this file is the interface side.
**Code:** `app/contract.py` (`validate_response`, `normalize_response`, the limits below). The interface
(`app/streamlit_app.py`) runs on the test assistant `app/mock_agent.py`, which follows this contract and gets
every number from the 13 MCP tools, until `assistant/agent.py` (Step 9.1) exists.

## 1. The call

```python
answer(messages, selection=None, context=None) -> dict
```

| Argument | Meaning |
|---|---|
| `messages` | `[{"role": "user" \| "assistant", "content": str}, ...]`, oldest first; the last one is the new question |
| `selection` | what the user picked on the map for **this** question, or `None` |
| `context` | the `context` of the previous response, passed back unchanged; `None` on the first question |

Selections (lon/lat, EPSG:4326, as Leaflet gives them; the tools convert to EPSG:28191):

```json
{"type": "point",   "lon": 35.2544, "lat": 32.2211}
{"type": "polygon", "geometry": {"type": "Polygon", "coordinates": [[[35.24, 32.21], ...]]}}
{"type": "school",  "school_id": "NBL-1001"}
```

Click on the map → point; Draw marker → point; Draw polygon or rectangle → polygon; click on a school → school;
a typed place name is text in `messages`. A selection goes with one question; follow-ups use `context`.

## 2. The response

| Key | Type | Rule |
|---|---|---|
| `status` | `ok` / `clarify` / `error` | mapping of MCP codes in §3 |
| `text` | str | Arabic, Markdown; for `clarify` the one question |
| `options` | list[str] | at most **4** suggested replies (buttons) |
| `layers` | list | GeoJSON FeatureCollections in **EPSG:4326**; the selected point / polygon comes back as a `study_area` layer; the FHI raster stays an interface overlay |
| `table` | dict or `null` | `{title_ar, columns, rows, units}`, at most **323** rows (one per school); larger results are counts |
| `sources` | list | `{title, url, date}` of every dataset or document used |
| `limitations` | list[str] | Arabic sentences; mandatory ones in §4 |
| `technical` | dict | `crs`, `forecast` or `scenario` (§5), `limitation_keys` (parallel to `limitations`), `warnings` (MCP codes), anything else for the Technical Details view |
| `trace` | list | one entry per MCP call: `{tool, arguments, status (ok or the error code), result_summary, duration_ms}`; MCP warnings go into `result_summary` |
| `context` | dict | `place_id`, `area`, `radius_m`, `rain_mode`, `run_id`, `scenario_mm`, `last_tool` (+ what the agent needs); the agent keeps no other state |

Plan 9.1 key names (`answer_text`, `map_layers`, `tool_trace`) are still accepted (`normalize_response`).

## 3. MCP result → `status`

| MCP result | `status` | What the answer does |
|---|---|---|
| `ok` | `ok` | answer, with the limitations and the disclaimer |
| `ambiguous_place` | `clarify` | `options` = candidate labels |
| `needs_radius` | `clarify` | `options` such as "ضمن 250 م" / "ضمن 500 م" / "ضمن 1 كم"; the assistant never picks a distance |
| `invalid_input` | `clarify` (user can fix) or `error` | one focused question |
| `unknown_place`, `no_results`, `outside_coverage`, `no_data` | `ok` | said plainly; never "no flood" / "safe" |
| `no_forecast` | `ok` | "no forecast for tomorrow is published"; the archived day named only as archived; `options`: a hypothetical scenario, and the latest archived run only if one exists (Zaina §5, AUD3-F04 table) |
| `incompatible_geography` | `ok` | the levels at which PCBS publishes it; never divided or moved |
| `too_large` | `clarify` | ask for a smaller area |
| `data_unavailable`, `internal_error` | `error` | technical message only; never "no flood" |

## 4. Mandatory sentences (`limitations`, keys in `technical.limitation_keys`)

- whenever `no_modelled_runoff` appears: "عدم وجود جريان في النموذج ليس ضماناً للسلامة" (key `no_runoff_not_safe`);
- FHI and runoff together: the `static_vs_forecast` sentence;
- an archived run (`freshness_status` = `past`): `archived_forecast`. A run for today or a later day is not tomorrow's forecast but is not archived either; it is named by its badge and the `forecast_today` / `forecast_later` warning (rule changed 17 Dec, H9-3, at Zaina's request);
- `provider_run_unverified`: its sentence.

The interface shows these as warnings and the other limitations in a closed "حدود النتائج" list.
`validate_response` reports a missing one.

## 5. Rain: forecast or scenario

- **Forecast:** `technical.forecast` = `rain_mode`, `run_id`, `forecast_day`, `targets_tomorrow`,
  `freshness_status`, `model_run_utc`, `published_utc`, `model_age_hours`, `provider` {status, latest_run_utc,
  checked_utc}, `last_successful_refresh`, `refresh_status`, `provenance_schema` (copied from the MCP
  `technical.rain.forecast_freshness`).
- **Scenario:** `technical.forecast = null`, `technical.scenario = {"rain_mode": "scenario", "scenario_mm": x}`;
  the text and the map say "سيناريو افتراضي — ليس توقعاً".
- **The interface never selects forecast files** (AUD2-F10): the base map shows only static layers (FHI overlay,
  schools coloured by FHI class, boundary); every rain result, its day and its freshness come from the answer.
  The line above the map repeats the rain of the layers shown. Warnings `forecast_newer_model_run_exists`,
  `forecast_newer_local_run_exists`, `forecast_archived`, `forecast_today`, `forecast_later` and `postgis_unavailable_files_used` and `pgvector_unavailable_files_used` are shown as notes under the answer.
- **Which store selected the schools:** `technical.results[*].technical.school_selection` (`used`: `postgis` or `files`, the spatial predicate, the reason of a fallback) is shown as one line under "خطوات التحليل" (17 Dec). The same for the documents: `technical.results[*].technical.index.store` (pgvector or the index files).
- A new question uses tomorrow's forecast unless it names a scenario or a date; only a follow-up reuses the rain
  of the previous answer.

## 6. Never combined

FHI class (static susceptibility) and runoff are separate columns, separate parts of a school card (shown side by
side) and separate map styles. No combined score, colour or rank.

## 7. Two views

**Simple View:** text, rain line, options, notes, mandatory sentences, table (CSV download), sources, tool steps
(closed). **Technical Details** (sidebar toggle): `technical` (incl. the MCP technical block), contract problems
and the raw JSON.

## 8. Connecting the real assistant

When `assistant/agent.py` defines `answer(messages, selection, context)`, the sidebar shows "المساعد الحقيقي"
and uses it by default; the test assistant stays available. The agent starts the MCP server over stdio with
`env=src.model_cache.client_env()` (Zaina §5 item 13). The interface runs the test assistant in-process, so it
needs the RAG model cache of `docs/SETUP_GUIDE.md` (`SFR_MODEL_CACHE` or the platform default).
