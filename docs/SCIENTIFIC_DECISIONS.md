# Scientific decisions

This document records the scientific decisions, assumptions and known uncertainties of the School Flood Exposure Screening tool for Nablus, each with its supporting evidence. `docs/METHODOLOGY.md` gives the full method. The identifiers (P, T, A, U) are cited by the MCP tools in their technical output.

## Supervisors' guidance

Given by the course supervisors.

| ID | Guidance |
| --- | --- |
| P1 | S is spatially distributed. Never use an average S or an average CN as a runoff input. |
| P2 | Scope = Spatial Variation of S. Each cell keeps its own S, gets its own R, and Q is computed per cell. |
| P3 | S is constant in time. No AMC or soil-moisture modification. Temporal variation of S is outside the scope of the project. |

## Decisions

| ID | Decision | Evidence / reason |
| --- | --- | --- |
| T1 | Use the original `wb_S.tif`. Runoff is computed per cell from that cell's own R and S. | P1–P3 |
| T2 | **FHI classes: 3.77 / 4.63 / 5.13 / 5.65.** FHI is rounded to 2 decimals first. A value equal to a break goes to the **lower** class (the ArcMap convention). | Shadeed (2019) published the method (five classes by Jenks natural breaks in ArcMap) but not the numerical breaks. Jenks on all 562,026 valid cells of the supplied raster gives exactly these breaks, and they reproduce his Table 4 district areas (mean difference 0.9 percentage points). FHI is stored as float32 with noise of ≤ 9 × 10⁻⁷ around 2-decimal values (for example, "5.65" is stored as 5.6499996, 5.6500001 and 5.6500006), so it must be rounded before comparing. |
| T3 | School analysis: **I1** = the school's own cell (R, S, Q, FHI value and class). **I2** = cells whose centres lie within **250 m and 500 m** (21 and 81 cells): `Q_mean`, `Q_max`, `pct_runoff`, `n_valid`, `pct_valid`, coverage status. No routing, flow accumulation or DEM. | With I1 alone, 175 of 323 schools tie under uniform rain. I2 separates them. Wording: "runoff **generated within** X m", never "reaching the school". |
| T4 | Ia = 0.2·S and Dr. Shadeed's equation, unchanged. | The SCS-CN equation as given by the supervisors (NRCS NEH 630, Ch. 10) |
| T5 | NoData is kept: never filled or interpolated, and never treated as zero runoff. I2 reports coverage. | Nablus has 0 missing cells. Across the West Bank, the missing cells are the Dead Sea (199.6 km²), border strips (37.5 km²) and one 1.7 km² hole south of Hebron. |
| T6 | Schools: **MoE/UNICEF 2015 is primary**, OSM 2026 is for comparison and verification. Records are never merged automatically. | MoE has official codes. It dates from 2015 and under-represents private schools (5 listed vs 50 in PCBS 2024/25). The GeoMOLG school layer needs an access token and has no codes, so it is not used. |
| T7 | Rainfall: Open-Meteo `models=ecmwf_ifs` (ECMWF IFS HRES, about 9 km). Never `best_match`. | IFS is the most widely verified global model, but there is no proof that it is the most accurate for Palestine. `best_match` silently switches between models. |
| T8 | Master grid = `wb_S.tif` (EPSG:28191, 100 m, 653 × 1338). Each cell gets the rainfall of its nearest model grid point, and the values are preserved. S is never resampled. | Repeating a 9 km value over 100 m cells does **not** create 100 m rainfall information. |
| T9 | The boundary of record is the **current HDX COD-AB** (version 1, valid from 2023-10-19; downloaded 2026-12-11). Nablus = `adm2_pcode` **`PSE.001.004`** (old code `PS0115` in `adm2_srcid`). `pse_admin2` has 17 features: 16 governorates + "Latrun No Man's Land" (`XJL`), which loops over governorates skip. | Nablus area 605.0 km² in EPSG:28191; the same 323 MoE school codes inside it, closest school 164 m from the boundary (`results/codab_version_check.csv`); it reproduces Shadeed (2019) Table 4 district shares within 0.91 percentage points on average (`results/fhi_class_check_table4.csv`). |
| T10 | FHI and runoff stay **separate indicators**, shown side by side. There is no invented score, threshold, risk class or warning. The tool is a **School Flood Exposure Screening and Decision Support tool**. | Nothing has been validated against observed floods (see "Why the screening has no hazard levels" below). |
| T11 | **Rainfall window = tomorrow's local calendar day** (`Asia/Hebron`, 00:00 → next 00:00), converted to UTC with the official rules (23 h / 25 h on daylight-saving days). Preceding-hour precipitation convention: stamps start+1 h … end. One pinned model run; new archive and output files, never overwritten. | The objective is tomorrow's expected rainfall at schools; SCS-CN uses event (daily) depths. |
| T12 | **Ia = 0.2 S is reported with R and Q** wherever they are reported (I1 gets `Ia_mm`; summaries report how far R is from Ia). | Ia is the equation's own runoff-onset point, so it explains a zero or non-zero Q without inventing a threshold. |
| T13 | **Two-part school assessment.** Part 1, static susceptibility: FHI value and class. Part 2, tomorrow's modelled conditions: R, S, Ia, Q at the school cell (I1), I2 at 250 / 500 m, and a factual **`runoff_status`**: `runoff_at_school` / `runoff_nearby` / `no_modelled_runoff` / `insufficient_data`. Rules, first match wins: (1) school cell NoData → `insufficient_data`; (2) Q > 0 at the school cell → `runoff_at_school` (also when nearby cells have runoff); (3) 500 m coverage `insufficient` (A4) → `insufficient_data`; (4) any valid cell within 500 m has Q > 0 → `runoff_nearby`; (5) otherwise `no_modelled_runoff`. Code: `src/screening.py` `runoff_status` (tested). The two parts are shown side by side, never combined. | The only boundary is Q > 0 (R > Ia), the onset point of the SCS-CN equation, so nothing is invented. No published method gives validated hazard levels from these data (see below). The status describes the model result; it is **not** a warning, hazard level or risk class, so T10 stands. A zero-runoff answer always adds "not a guarantee of safety" and the limitations. |
| T14 | **Optional sorting** of schools by one stated forecast indicator: `Q` at the school cell, or I2 `Q_mean` / `Q_max` / `pct_runoff` at 250 or 500 m. Ties are broken by FHI value, then `school_id`. Every sorted answer names its criterion. If no school has modelled runoff, the answer says so and does not imply an order of danger; sorting by FHI value is then offered as a separate, static ordering. | Sorting is relative and needs no threshold; it answers "which schools to look at first" without inventing classes. |
| T15 | **I3 (routing, upstream accumulation) is not implemented.** No DEM, flow direction or upstream accumulation is used. | The method follows the supervisors' workflow (S → R → Q → schools → FHI context). FHI already contains terrain factors (flow accumulation, slope, distance to drainage). Stated limitation: water generated upslope, in wadis or streets is not included. |

### Scope and labelling rules

- **Student numbers** are outside the project scope and are not used.
- **Scenarios:** the uniform 50 / 80 / 100 mm rasters are used for testing and demonstration, always labelled "scenario, not a forecast".
- **Forecast freshness:** a forecast is "current" only if its local day is tomorrow (`src/rain.py` `forecast_freshness`). Older runs are kept and reported as **archived examples**, never as tomorrow's forecast.

## Why the screening has no hazard levels

| Approach in the literature | What it needs | Available here? | Consequence |
| --- | --- | --- | --- |
| Hazard to people from depth × velocity (Defra / Environment Agency 2006, FD2320/FD2321: HR = d (v + 0.5) + DF) | Flood depth and velocity from a hydraulic model | No: SCS-CN gives a runoff depth per cell, not water depth or velocity at a school | No "danger to people" classes |
| Impact-based warning matrices (WMO 2015, No. 1150: likelihood × impact) | Calibrated likelihood (ensembles) and impact data, issued by the national weather service | No: one deterministic run, no impact data, no warning mandate | No warnings or colour-coded alert levels |
| Operational flash-flood indicators (Alfieri & Thielen 2015; EFAS ERIC) | Forecast runoff or rain accumulated over the upstream area and compared with return-period thresholds from a long model climatology | No runoff climatology and no routing (T15) | No hazard levels |
| School overlays on susceptibility maps | A susceptibility map and school points | Yes: FHI + MoE schools | Part 1 of the assessment (static) |
| Shadeed (2019) FHI classes | Jenks on the FHI | Yes | The classes describe susceptibility. The author notes that the map could not be verified because long-term flood measurements and statistics were lacking (p. 17). |
| SCS-CN (NRCS NEH 630, Ch. 10) | Event rainfall depth, S | Yes | Runoff starts at **Ia = 0.2 S**: a physical onset point of the method, not a hazard threshold. The method has no time term, so intensity is not represented. |

**Conclusion:** no published method gives validated hazard levels from the available data. Every option that produces levels needs depth and velocity, ensembles with impact data, or a runoff climatology. Inventing levels (for example "Q > 10 mm = high") would break T10. The tool therefore reports the physical indicators, a factual runoff status derived from the equation itself, and the static susceptibility beside them.

## Implementation assumptions

| ID | Assumption |
| --- | --- |
| A1 | Rainfall window: see T11. |
| A2 | FHI is rounded to 2 decimals before it is classified. |
| A3 | I2 neighbourhood = cells whose centre is within the radius of the school's cell centre. |
| A4 | I2 coverage: ≥ 80 % valid → `ok`; 50–80 % → `partial`; < 50 % → `insufficient` (no statistics reported). |
| A5 | School authority is inferred from the MoE code: prefix 40 = UNRWA; "خاصة" in the name = private; otherwise government. It is labelled "inferred". |
| A6 | The rainfall request lattice is about 3 km, then de-duplicated by the returned model grid point. |
| A7 | School location = the MoE point, not a building footprint. |

## Remaining uncertainties

| ID | Uncertainty | Effect |
| --- | --- | --- |
| U1 | Dr. Shadeed's exact ArcMap breaks (ArcMap may have sampled) | Low: the recomputed breaks reproduce his published areas |
| U2 | Cause of the 1.7 km² NoData hole south of Hebron | None in Nablus |
| U3 | Forecast accuracy for West Bank rainfall (no peer-reviewed comparison found) | Stated as a limitation |
| U4 | How current MoE 2015 is; private schools under-represented | Stated as a limitation |
| U5 | Source of the Open-Meteo forecast initialisation time | Resolved: read from the model's `meta.json` and recorded in each manifest |
| U6 | MoE 2015 `Arabic_sch` holds English text for many schools (229 of 323 in Nablus; 248 in the West Bank) | School search by name must check `name_ar` and `name_en`; Arabic answers may show an English school name |

## References

- Shadeed, S. (2019). GIS-based flood hazard mapping in the West Bank, Palestine. *An-Najah Univ. J. Res. (N. Sc.)* 33(1).
- USDA NRCS (2004). *National Engineering Handbook, Part 630 Hydrology, Chapter 10: Estimation of Direct Runoff from Storm Rainfall.*
- Defra / Environment Agency (2006). *Flood Risks to People*, FD2320/FD2321. https://assets.publishing.service.gov.uk/media/602bbc768fa8f50383c41f80/Flood_risks_to_people_-_Phase_2_The_flood_risks_to_people_methodology_technical_report.pdf
- WMO (2015). *Guidelines on Multi-hazard Impact-based Forecast and Warning Services*, WMO-No. 1150. https://www.preventionweb.net/publication/wmo-guidelines-multi-hazard-impact-based-forecast-and-warning-services
- Alfieri, L. & Thielen, J. (2015). A European precipitation index for extreme rain-storm and flash flood early warning. *Meteorol. Appl.* 22(1), 3–13. doi:10.1002/met.1328
- ECMWF / Copernicus EMS. EFAS ERIC flash flood forecasting. https://confluence.ecmwf.int/spaces/CEMS/pages/265028083/ERIC+flash+flood+forecasting
