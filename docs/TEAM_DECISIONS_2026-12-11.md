# Team decisions

**Decided by:** Zaina and Basmala, 11 December 2026; final scope decisions added 12 December 2026 (T9 amended, T13–T15).
**Basis:** the professors' decisions (`docs/MEETING_2026-12-11_DECISIONS.md`, meeting of Sunday 6 Dec 2026), the evidence review (`docs/DECISION_REVIEW_2026-12-11.md`) and the official course brief (the two course PDFs, currently in the repository root; to be moved to `docs/course/` in Step 0.1).
**Plan:** `docs/PLAN.md`.

The professors did **not** make the decisions in this file. They are the team's own decisions, each based on the evidence cited.

## Status of the project

| Item | Decision |
| --- | --- |
| Scope | **Confirmed.** Nablus School Flood Exposure Screening is the project the professor suggested. The Ramallah land-use questions in the course documents are only examples. Not a blocker. |
| Course requirements | All requirements of the course brief apply to our domain: layer catalogue, read-only MCP server, PCBS indicator tool with a geography crosswalk, RAG with page citations, Arabic chat-and-map interface, 20–30 verified Arabic test queries, and the six deliverables. |
| LLM | **Changed on 16 Dec 2026: the model must run locally with Ollama** (the professor's oral requirement, reported by Zaina; it is not in the written brief). No cloud or paid model is used; a cloud comparison needs the professor's permission first. Model choice: `docs/MODEL_EVALUATION.md`. *Original decision of 11 Dec, no longer valid: free choice, paid API acceptable, chosen at Step 9.1.* Criteria: Arabic understanding, reliable tool calling and MCP integration, structured output, cost, ease of implementation, and reliability during the demo. |
| Discussion date | **Sunday 20 December 2026** (booked). Each of us works about 8–10 h a day until then. |
| Roadmap | Approved (`docs/PLAN.md`). We work step by step, and each step is validated before dependent steps start. |

## Professor decisions (repeated for reference)

| ID | Decision |
| --- | --- |
| P1 | S is spatially distributed. Never use an average S or an average CN as a runoff input. |
| P2 | Scope = Spatial Variation of S. Each cell keeps its own S, gets its own R, and Q is computed per cell. |
| P3 | S is constant in time. No AMC or soil-moisture modification. Temporal Variation = future research. |

## Team decisions

| ID | Decision | Evidence / reason |
| --- | --- | --- |
| T1 | Use the original `wb_S.tif`. Runoff is computed per cell from that cell's own R and S. The CN analysis stays as data understanding. The dry → average soil experiment stays, labelled exploratory. | P1–P3 |
| T2 | **FHI classes: 3.77 / 4.63 / 5.13 / 5.65.** FHI is rounded to 2 decimals first. A value equal to a break goes to the **lower** class (the ArcMap convention). | Shadeed (2019) used Jenks natural breaks in ArcMap but did not publish the numbers. Jenks on all 562,026 cells gives exactly these breaks, and they reproduce his Table 4 district areas (mean difference 0.9 percentage points). FHI is stored as float32 with noise of ≤ 9 × 10⁻⁷ around 2-decimal values (for example, "5.65" is stored as 5.6499996, 5.6500001 and 5.6500006), so it must be rounded before comparing. |
| T3 | School analysis: **I1** = the school's own cell (R, S, Q, FHI value and class). **I2** = cells whose centres lie within **250 m and 500 m** (21 and 81 cells): `Q_mean`, `Q_max`, `pct_runoff`, `n_valid`, `pct_valid`, `status`. No routing, flow accumulation or DEM. | With I1 alone, 175 of 323 schools tie under uniform rain. I2 separates them. Wording: "runoff **generated within** X m", never "reaching the school". |
| T4 | Ia = 0.2·S and Dr. Shadeed's equation, unchanged. Reuse and test the existing function. | Professor equation |
| T5 | NoData is kept: never filled or interpolated, and never treated as zero runoff. I2 reports coverage. | Nablus has 0 missing cells. Across the West Bank, the missing cells are the Dead Sea (199.6 km²), border strips (37.5 km²) and one 1.7 km² hole south of Hebron. |
| T6 | Schools: **MoE/UNICEF 2015 is primary**, OSM 2026 is for comparison and verification. Records are never merged automatically. No GeoMOLG token. | MoE has official codes. It dates from 2015 and under-represents private schools (5 listed vs 50 in PCBS 2024/25). The GeoMOLG school layer needs a token and has no codes. |
| T7 | Rainfall: Open-Meteo `models=ecmwf_ifs` (ECMWF IFS HRES, about 9 km). Never `best_match`. One ICON-EU comparison is optional. | IFS is the most widely verified global model, but there is no proof it is the most accurate for Palestine. `best_match` silently switches between models. |
| T8 | Master grid = `wb_S.tif` (EPSG:28191, 100 m, 653 × 1338). Each cell gets the rainfall of its nearest model grid point, and the values are preserved. S is never resampled. The window is configurable, default 24 h. | Repeating a 9 km value over 100 m cells does **not** create 100 m rainfall information. |
| T9 | ~~Keep Basmala's COD-AB download (5 Dec), unless the 8 Dec version changes the geometry materially.~~ **Updated 11 Dec (Basmala, switch agreed with Zaina), confirmed 12 Dec (Zaina's checks):** the boundary of record is the **current HDX COD-AB**, downloaded 11 Dec (the 8 Dec version; version 1, valid from 2023-10-19), received by Zaina in H2. Nablus = `adm2_pcode` **`PSE.001.004`** (old code `PS0115` in `adm2_srcid`). `pse_admin2` has 17 features: 16 governorates + "Latrun No Man's Land" (`XJL`), which loops over governorates skip. | The 5 Dec files are no longer available, so the planned symmetric-difference comparison (Step 1.3) cannot be run. Instead: same version number and valid-from date, the same Nablus area (605.0 km² in EPSG:28191) and the same 323 MoE school codes, closest school 164 m from the boundary (`results/codab_version_check.csv`, Basmala); it reproduces Shadeed (2019) Table 4 district shares within 0.91 percentage points on average (`results/fhi_class_check_table4.csv`, Zaina). Only the codes changed (`PS0115` → `PSE.001.004`; the old code is kept in `adm2_srcid`). |
| T10 | FHI and runoff stay **separate indicators**, shown side by side. There is no invented score, threshold, risk class or warning. The tool is a **School Flood Exposure Screening and Decision Support tool**. | Nothing has been validated against observed floods |
| T11 | **Rainfall window = tomorrow's local calendar day** (`Asia/Hebron`, 00:00 → next 00:00), converted to UTC with the official rules (23 h / 25 h on daylight-saving days). Preceding-hour precipitation convention: stamps start+1 h … end. One pinned model run; new archive and output files, never overwritten. Replaces A1. (Decided 11 Dec, D1.) | The objective is tomorrow's expected rainfall at schools; SCS-CN uses event (daily) depths. |
| T12 | **Ia = 0.2 S is reported with R and Q** wherever they are reported (I1 gets `Ia_mm`; summaries report how far R is from Ia). (Decided 11 Dec, D2.) | Ia is the equation's own runoff-onset point, so it explains a zero or non-zero Q without inventing a threshold. |
| T13 | **Two-part school assessment** (D3, decided 12 Dec). Part 1, static susceptibility: FHI value and class. Part 2, tomorrow's modelled conditions: R, S, Ia, Q at the school cell (I1), I2 at 250 / 500 m, and a factual **`runoff_status`**: `runoff_at_school` / `runoff_nearby` / `no_modelled_runoff` / `insufficient_data`. Rules, first match wins: (1) school cell NoData → `insufficient_data`; (2) Q > 0 at the school cell → `runoff_at_school` (also when nearby cells have runoff); (3) 500 m coverage `insufficient` (A4) → `insufficient_data`; (4) any valid cell within 500 m has Q > 0 → `runoff_nearby`; (5) otherwise `no_modelled_runoff`. Code: `src/screening.py` `runoff_status` (tested). The two parts are shown side by side, never combined. | The only boundary is Q > 0 (R > Ia), the onset point of the professors' equation, so nothing is invented. No published method gives validated hazard levels from our data (`docs/HAZARD_METHODOLOGY_PROPOSAL.md` §2). The status describes the model result; it is **not** a warning, hazard level or risk class, so T10 stands. A zero-runoff answer always adds "not a guarantee of safety" and the limitations. |
| T14 | **Optional sorting** of schools by one stated forecast indicator: `Q` at the school cell, or I2 `Q_mean` / `Q_max` / `pct_runoff` at 250 or 500 m. Ties are broken by FHI value, then `school_id`. Every sorted answer names its criterion. If no school has modelled runoff, the answer says so and does not imply an order of danger; sorting by FHI value is then offered as a separate, static ordering. (Decided 12 Dec.) | Sorting is relative and needs no threshold; it answers "which schools to look at first" without inventing classes. |
| T15 | **I3 (routing, upstream accumulation): Option A, not implemented.** No DEM, flow direction or upstream accumulation in this project. I3 and the option B design are documented as future work (`docs/HAZARD_METHODOLOGY_PROPOSAL.md` §4). (Decided 12 Dec; consistent with the original T3 and Q3.) | Keeps the project at the professor's workflow (S → R → Q → schools → FHI context). FHI already contains terrain factors (flow accumulation, slope, distance to drainage). Stated limitation: water generated upslope, in wadis or streets is not included. |

## Implementation assumptions (team choices, documented as such)

| ID | Assumption |
| --- | --- |
| A1 | ~~Rainfall window: next 24 h~~ **Superseded by T11** (11 Dec). |
| A2 | FHI is rounded to 2 decimals before it is classified. |
| A3 | I2 neighbourhood = cells whose centre is within the radius of the school's cell centre. |
| A4 | I2 coverage: ≥ 80 % valid → `ok`; 50–80 % → `partial`; < 50 % → `insufficient` (no statistics reported). |
| A5 | School authority is inferred from the MoE code: prefix 40 = UNRWA; "خاصة" in the name = private; otherwise government. It is labelled "inferred". |
| A6 | The rainfall request lattice is about 3 km, then de-duplicated by the returned model grid point. |
| A7 | School location = the MoE point, not a building footprint. |

## Other decisions of 11–12 Dec

- **D3:** decided 12 Dec as **T13 + T14** (above), from the literature review in `docs/HAZARD_METHODOLOGY_PROPOSAL.md`. T10 stands unchanged.
- **D4 (rejected):** student population counts are outside the project scope and are not requested.
- **Scenarios:** the uniform 50 / 80 / 100 mm rasters stay, for testing and demonstration, always labelled "scenario, not a forecast".
- **Archived heavy-rain forecasts:** not added at this stage.
- **Forecast freshness:** a forecast is "current" only if its local day is tomorrow (`src/rain.py` `forecast_freshness`). Older runs are kept and reported as **archived examples**, never as tomorrow's forecast.
- **No new datasets or features** unless an agreed requirement needs them.

## Optional (only after all essential work passes its tests)

- ICON-EU comparison.
- `pct_S90` in I2.
- Live forecast refresh button.
- West Bank-wide extension.
- OSM "possible new schools" list.

## Future research

- Temporal variation of S (`docs/FUTURE_RESEARCH_TEMPORAL_VARIATION.md`).
- Runoff routing and DEM hydrology (I3; option B design in `docs/HAZARD_METHODOLOGY_PROPOSAL.md` §4).
- Parcel lookup, neighbourhood boundaries and routing (from the course brief).
- Validation against observed floods.
- Forecast verification for West Bank rainfall.

## Remaining uncertainties

| ID | Uncertainty | Effect |
| --- | --- | --- |
| U1 | Dr. Shadeed's exact ArcMap breaks (ArcMap may have sampled) | Low: our breaks reproduce his published areas |
| U2 | Cause of the 1.7 km² NoData hole south of Hebron | None in Nablus |
| U3 | Forecast accuracy for West Bank rainfall (no peer-reviewed comparison found) | Stated as a limitation |
| U4 | How current MoE 2015 is; private schools under-represented | Stated as a limitation |
| U5 | Where the Open-Meteo forecast initialisation time comes from | Resolved in Step 3.1 (model `meta.json`) |
| U6 | MoE 2015 `Arabic_sch` holds English text for many schools (229 of 323 in Nablus; 248 in the West Bank) | School search by name must check `name_ar` and `name_en`; Arabic answers may show an English school name |
