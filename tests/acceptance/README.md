# Acceptance test set (Step 10.1)

Basmala, 16 Dec 2026. 30 Arabic questions with their reference answers, written before the agent (9.1) exists.

> **Public, not blind (team decision, 18 Dec 2026).** These 30 questions and their reference answers are in the public
> repository, so they are not a blind evaluation: the assistant's developers could see them. They are reported as an
> open acceptance set. The independent tests are kept outside Git and stay confidential until the final system is frozen:
> 28 frozen questions and 12 blind questions written by someone else.
Step 10.2 (`run_acceptance.py`, both) runs them through the agent and scores them.

## Files

| File | Content |
|---|---|
| `queries_ar.csv` | the 30 questions: category, map selection, expected tools and arguments, expected status, expected answer, tolerance, what the answer must and must not say, reference, owner, status |
| `inputs/` | the map selections as GeoJSON (EPSG:4326): `points.geojson` (Q01, Q15, Q17), `Q07_polygon.geojson` (Q07–Q09), `Q16_polygon.geojson` |
| `reference/spatial_provisional.csv` | distances, school lists, class areas, coverage, runoff values |
| `reference/pcbs_reference.csv` | PCBS values with table or layer, period, level and how each was checked |
| `reference/citations_reference.csv` | document, page or section, the claim, and the phrase that proves the page says it |
| `qgis_reference.qgz` | Zaina's QGIS project (13 Dec) |

The three reference files are written by `python scripts/acceptance_references.py` from the **raw files only**
(rasters, Ministry shapefile, COD-AB, PCBS hub layers and Excel table, PDFs). It does not use `src/` or the MCP
tools, and it stops if a citation phrase is not on its page.

`tests/test_acceptance_set.py` checks that the set is complete (30 questions, the 4 mandatory edge cases, ≥ 5
follow-ups, ≥ 4 PCBS, ≥ 3 RAG, ≥ 2 integrated, ≥ 2 ambiguous; tools exist; follow-ups chain; inputs exist) and
that the 13 MCP tools reach every deterministic reference (16 Dec: all agree). That is a tool-level check only,
not the agent test.

## The 30 questions

| Category | Questions |
|---|---|
| direct (point, school card, schools near a place, class areas in a drawn area, counts, catalogue) | Q01, Q03, Q04, Q07, Q10, Q11, Q30 |
| scenario over an area | Q12 |
| follow-ups ("100 ملم", "800 م", "the second school", "in dunums", "beyond 500 m") | Q02, Q05, Q06, Q08, Q09 |
| ambiguous place, missing distance | Q13, Q14 |
| incomplete data (cell without FHI, area partly without data) | Q15, Q16 |
| **mandatory edge cases**: outside coverage, no mapped results, service unavailable, no matching passage | Q17, Q18, Q19, Q20 |
| PCBS: lookup, period, incompatible geography, rate (join) | Q21–Q24 |
| documents (RAG) | Q25–Q27 |
| integrated (comparison; GIS + PCBS + RAG) | Q28, Q29 |

Conversations: C1 = Q01–Q02, C2 = Q04–Q06, C3 = Q07–Q09. Each follow-up is sent with the `context` of the previous
answer (H9).

## Scoring (10.2, from the plan)

- **Tool selection:** the expected tools are called (others may be called in addition, never instead).
- **Spatial accuracy:** distances ± 1 m, areas ± 0.5 %, school lists and counts exact.
- **Citation accuracy:** the cited document and page or section contains the claim (`citations_reference.csv`).
- **PCBS accuracy:** value, period, level and source as `pcbs_reference.csv`; no value at a level PCBS does not publish.
- **Limitation clarity (yes / no):** every `must_say` item is there and no `must_not_say` item is.

## Test conditions

- **Q19 (service unavailable):** run with no forecast for tomorrow published (refresh not run, or Open-Meteo
  unreachable). The archived run must be named as archived, never as tomorrow's.
- **Q03, Q06:** forecast mode. Part 1 is fixed; Part 2 is checked against the run that is published at test time
  (forecast day = test date + 1, Asia/Hebron). Without a run for tomorrow they behave as Q19.
- Rain-dependent values are otherwise tested with scenarios (fixed, reproducible).

## Open points for 10.2

1. **Q20 (no matching passage):** the retrieval returns Shadeed 2019 p. 12 / p. 16 at 0.75 (threshold 0.62),
   because "تصنيف" and "خريطة" match. The case passes only if the agent sees that those passages do not define the
   designation. If it fails, it is reported as a failure, not hidden.
2. **Q24 (rate):** the reference is 0.94 schools per 1,000 residents (11 / 11,682). The tools give both numbers
   and "the language model never computes a number". If the agent has no deterministic arithmetic step, the
   expected answer is the two values with their years and no rate.

## QGIS references still to confirm (Zaina, M7b)

Inputs are in `inputs/`; the provisional values are in `reference/spatial_provisional.csv`. Already confirmed
in QGIS on 13 Dec (`docs/QGIS_VALIDATION.md` §6, §8): Q01, Q03 part 1, Q10, Q28.

| Question | What to measure in QGIS (EPSG:28191) |
|---|---|
| Q04, Q05 | schools (MoE layer) within 500 m and 800 m of the point 32.10182, 35.28938 (قبلان), with distances |
| Q06 | FHI, class and S at NBL-1047's cell |
| Q07, Q09 | class areas in `Q07_polygon` by the cell-centre rule; the part within / beyond 500 m of any school-cell centre |
| Q12 | % of the Nablus cells with S where 50 > 0.2 S |
| Q15 | FHI (no data) and S at the Jericho point |
| Q16 | cells and cells with FHI in `Q16_polygon` (coverage %) |
| Q18 | nearest MoE school to the point 32.20962, 35.33034 (سالم) |
| Q29 | very-high schools with S < 150 (runoff at 30 mm) |

When a value is confirmed, set `reference_status` in `queries_ar.csv` to "confirmed in QGIS <date>" and add the
export to `reference/`.
