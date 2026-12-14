# MCP Part B — implementation and verification (16 Dec 2026)

**Branch:** `integration-2026-12-15`. Authorised by Zaina (overnight authorisation, §6). Contracts: `docs/MCP_TOOLS.md` §3B.
**Not done here, per §8 of the authorisation:** the AI agent (Step 9.1) and Basmala's UI commit `a524aaf`.

## 1. What was added

| Tool | Module | Reuses | Requirement |
| --- | --- | --- | --- |
| `school_profile` | `mcp_server/tools/school_tools.py` | `cell_report` (`src.schools`, `src.screening`), `src.pcbs.school_locality` | M2d, G7, T13 |
| `schools_in_area` | same | `areas.resolve`, `cell_report` | M2f (2), T14 |
| `aggregate` | same | `cell_report`, `src.pcbs.school_locality` | M2h, G4 |
| `list_layers`, `describe_layer` | `mcp_server/tools/library_tools.py` | `src.catalogue`, `mcp_server.data.available_runs` | M2b |
| `pcbs_indicator` | same | `src.pcbs.indicator`, `list_indicators` | M5 |
| `search_documents` | same | `src.rag.search_documents` | M2i, M6 |

**Registration and shared code:**
- **Server:** all 7 tools are registered in `mcp_server/server.py` with the `@guarded` wrapper and read-only annotations. `TOOL_NAMES` now has 13 entries; the server instructions gain items 8–10 (schools, PCBS, documents).
- **`mcp_server/responses.py`:** new error code `incompatible_geography`; new limitation keys `pcbs_published_level` and `documents_limited`.
- **`catalogue/layers.yaml`:** new `gazetteer` entry (15 layers).

**Rules kept:**
- Two parts side by side, never combined.
- No score, risk or probability fields (tested).
- T14 sorting only by a stated forecast indicator; if no school has modelled runoff, the list is not sorted and `fhi` is offered as a static ordering.
- PCBS values only at their published level.
- RAG answers only with passages above the calibrated threshold.
- Read-only; nothing is written.

**No change to Basmala's modules.** The only shared-code changes in this branch (Step 8.2) are listed in `docs/FORECAST_REFRESH.md` §4.

## 2. Tests

- `tests/test_mcp_part_b.py`: 43 tests, all passed. Among them:
  - `schools_in_area` over Nablus with the archived 12 Dec forecast gives the **same `runoff_status` and FHI class as the Step 5.1 screening table for all 323 schools**;
  - `school_profile` NBL-1145 at 80 mm = QGIS reference (FHI 6.99, class 5, Q 25.289 mm) = the screening table;
  - `aggregate` by FHI class and by runoff status = the counts of the screening table;
  - the circle rule gives the same schools as `schools_near`;
  - T14 order and tie rule; the no-runoff case (archived 13 Dec run, dry) is not sorted;
  - PCBS: 347 / 303 schools (Nablus, 2024/25 and 2014/15), Beita census 11,682 by three spellings; incompatible, ambiguous, unknown and period errors;
  - RAG: Arabic question → Shadeed passages with PDF pages; off-topic → `no_results` below the threshold;
  - missing PCBS file / embedding model → `data_unavailable` without the home path;
  - 13 tools listed and the Part B tools called through a real MCP client, in-process and over stdio.
- **Full suite** (16 Dec, with Basmala's data and the real refreshed forecast on disk): **512 passed, 0 failed, 0 skipped**.

## 3. Real server through the MCP Inspector CLI

- **Command:** `npx -y @modelcontextprotocol/inspector@2 --cli <.venv python> -m mcp_server.server` (non-interactive).
- **`tools/list`:** 13 tools.
- **`tools/call`:** 22 Part B cases. The protocol layer returned `isError: false` on all of them; tool errors came back in the envelope:
  - `school_profile`: NBL-1145 at 80 mm → FHI 6.99 / class 5 / 25.289 mm; by English name → resolved; ambiguous name → `ambiguous_place`; a Jenin school → `outside_coverage`; NBL-9999 → `unknown_place`; default forecast → "current forecast for tomorrow (2026-12-16)", runoff 0 mm.
  - `schools_in_area`: Nablus at 80 mm sorted by Q → 323 found, 3 listed; Hebron → `no_results`; ambiguous area → `ambiguous_place`; a runoff `sort_by` without rain → `invalid_input`.
  - `aggregate`: by locality; by runoff status for tomorrow.
  - `list_layers`: 15 layers. `describe_layer`: `gazetteer`; unknown id → `invalid_input`.
  - `pcbs_indicator`: نابلس schools → 347; `loc:151215` census → 11,682; schools for a locality → `incompatible_geography`; list mode.
  - `search_documents`: Arabic question → 2 passages; pizza → `no_results`; k = 0 → `invalid_input`.
- **The graphical (web) Inspector was not opened.** Only the CLI mode was used.

## 4. Interface notes for Basmala (UI, `a524aaf` not integrated)

- **New fields to render:**
  - `school_profile.simple.part1_static_susceptibility` and `part2_modelled_runoff` (show them side by side);
  - `schools_in_area.simple.sorting` (show `message_*` whenever a list is sorted or the sort was not applied);
  - `aggregate.simple.groups[]`;
  - `pcbs_indicator.simple.source_url` (always show the source);
  - `search_documents.simple.passages[].cite`.
- **New error code:** `incompatible_geography` (show `details.published_levels`).
- **Part A field renames** from Stage 4 (`docs/MCP_PART_A_FIXES.md` §6) still apply.

## 5. Limitations

- The school tools cover the 323 Ministry schools of Nablus Governorate (T6). Other Ministry schools are found by `search_places` but get `outside_coverage` here.
- `aggregate` by `locality` uses the PCBS polygon that contains the school point. School NBL-1071 is flagged in Basmala's file because its polygon locality differs from its Ministry code.
- Document search depends on Basmala's index (slightly stale for the project documents; `docs/STAGE5_VALIDATION_2026-12-16.md` §1.4) and on the local model cache. The no-match threshold was not re-tuned.
- PCBS hub layers have no stated licence: cited, not redistributed.
