# H9 — Assistant ↔ interface contract (proposal)

Proposal: Basmala, 14 Dec 2026. To confirm with Zaina before connecting 9.1 and 9.2 (Wed 16).
Code: `app/contract.py` (`validate_response`, `normalize_response`). The interface (`app/streamlit_app.py`)
already runs against a mock assistant (`app/mock_agent.py`) that follows this contract with real project data.

## The one call

```python
answer(messages, selection=None, context=None) -> dict
```

| Argument | Meaning |
|---|---|
| `messages` | `[{"role": "user" \| "assistant", "content": str}, ...]`, oldest first; the last one is the new question |
| `selection` | what the user picked on the map for **this** question, or `None` (see below) |
| `context` | the `context` dict of the previous response, passed back unchanged; `None` on the first question |

The UI sends a map selection with one question only. Follow-ups ("غيّر إلى 800 م", "اعرضها بالدونم") rely on
`context`, which the assistant fills with whatever it needs to keep: study area, radius, run, last place.

### Selection

```json
{"type": "point",   "lon": 35.2544, "lat": 32.2211}
{"type": "polygon", "geometry": {"type": "Polygon", "coordinates": [[[35.24, 32.21], ...]]}}
{"type": "school",  "school_id": "NBL-1001"}
```

Coordinates are lon/lat (EPSG:4326) because that is what Leaflet gives. The assistant converts to EPSG:28191
before any distance or area.
How the user makes each one: click on the map → point; Draw tool marker → point; Draw polygon or rectangle →
polygon; click on a school marker → school; a typed place name is just text in `messages`.

## Response

| Key | Type | Notes |
|---|---|---|
| `status` | `"ok"` \| `"clarify"` \| `"error"` | `clarify` = one focused question before answering (ambiguous place or distance method) |
| `text` | str | Arabic answer, Markdown allowed; for `clarify` the question itself |
| `options` | list[str] | suggested short replies shown as buttons (for `clarify`); may be empty |
| `layers` | list | map layers, see below |
| `table` | dict or `null` | `{"title_ar", "columns": [...], "rows": [[...]], "units": {column: unit}}`; the UI shows it with a CSV download |
| `sources` | list | `{"title", "url", "date"}` for every dataset or document used |
| `limitations` | list[str] | short Arabic sentences the UI shows as warnings (e.g. "عدم وجود جريان في النموذج ليس ضماناً للسلامة") |
| `technical` | dict | CRS, units, run, `window_local_date`, distance/area method, … (Technical Details view) |
| `trace` | list | tool calls in order: `{"tool", "arguments", "result_summary", "status", "duration_ms"}` |
| `context` | dict | passed back on the next call |

### Layers

```json
{"id": "schools", "title_ar": "المدارس", "kind": "schools",
 "geojson": {"type": "FeatureCollection", "features": [...]},
 "style": {"color": "#7c3aed", "fill_color": "#7c3aed", "radius": 6, "weight": 2},
 "popup_fields": ["school_id", "name_ar", "runoff_status"]}
```

- `kind`: `study_area`, `schools`, `points`, `polygons`, `lines`.
- GeoJSON in **EPSG:4326** (the UI checks that coordinates look like lon/lat and reports it if not).
- The FHI class raster is not sent in responses: the UI always has it as an image overlay
  (`scripts/make_ui_overlays.py`, built on first run).
- The map zooms to the returned layers.

## Two views

Agreed with Zaina: **Simple View** shows `text`, the map, `table` and `sources`; the tool trace is in a closed
expander under each answer. **Technical Details** (sidebar toggle) adds `technical`, any contract problems and
the raw JSON.

## Plan 9.1 key names

Plan 9.1 says `{answer_text, map_layers, table, tool_trace}`. `normalize_response` accepts those names too
(`answer_text`→`text`, `map_layers`→`layers`, `tool_trace`→`trace`) and fills missing keys, so either spelling
works. If the agent raises an exception or returns something that is not a dict, the UI shows an error message
and keeps running.

## Connecting the real assistant

When `assistant/agent.py` defines `answer(messages, selection, context)`, the sidebar shows
"المساعد الحقيقي" and uses it by default; the mock stays available for testing.

## Open points for Zaina

1. Is `context` enough for follow-ups, or does the agent keep its own state between calls?
2. Should the agent return the selected point/polygon as a layer (the mock does), or should the UI always draw it?
3. Clarifying questions: is one `options` list enough (e.g. "خط مستقيم" / "على الطريق")?
4. Max rows in `table` before the agent should summarise (the UI can show a few thousand).
