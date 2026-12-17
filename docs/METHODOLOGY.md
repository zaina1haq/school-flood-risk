# Methodology: spatial variation, cell-by-cell runoff

**Version:** 2026-12-11, final (after the meeting of Sunday 6 Dec 2026 and the team decisions of 11 Dec 2026).
**Scope:** Spatial Variation of S only. Professor decisions: `docs/MEETING_2026-12-11_DECISIONS.md`. Team decisions (T1–T10, A1–A7): `docs/TEAM_DECISIONS_2026-12-11.md`. Temporal variation of S is future research (`docs/FUTURE_RESEARCH_TEMPORAL_VARIATION.md`).

Every step is tagged:

- **[PROFESSORS]**: decided by the professors (P1–P3).
- **[TEAM]**: decided by the team on 11 Dec 2026 (T1–T10); assumptions are marked A1–A7.
- **[ESTABLISHED]**: already verified in our work.

---

## 1. Pipeline overview

```
Forecast rainfall (Open-Meteo, model grid, WGS84)
   │  1. query a point lattice, keep the distinct model grid points
   │  2. sum precipitation over the forecast window            [TEAM A1: 24 h, configurable]
   │  3. project points to EPSG:28191
   │  4. assign each 100 m cell the value of its model cell    [nearest grid point]
   ▼
R raster (mm), on the master grid (653 × 1338, 100 m, EPSG:28191)
   │
   │  S raster wb_S.tif, as given, unchanged in time          [PROFESSORS]
   ▼
Q = Con(R > 0.2S, (R − 0.2S)² / (R + 0.8S), 0), cell by cell   [PROFESSORS; Ia = 0.2S, TEAM T4]
   ▼
Q raster (mm)  ──┐
FHI raster ──────┼──► school screening table: I1 + I2 (250/500 m) [TEAM T3, T10]
School points ───┘
```

---

## 2. Fixed inputs [ESTABLISHED]

| Input | What it is | Handling |
| --- | --- | --- |
| `wb_S.tif` | Potential maximum retention S (mm), 16 values, 90–946 | **Master grid.** Never resampled, never averaged, never changed in time. Read as float. NoData 65535 → masked. CRS assigned explicitly as EPSG:28191 (the file only contains a LOCAL_CS). |
| `wb_fhi.tif` | Flood Hazard Index, Shadeed (2019), 1.83–7.51 | Same grid as S (verified: identical transform). Static. Classes: see section 2a. |
| Schools | **MoE/UNICEF 2015 (primary, 323 in Nablus)**; OSM 2026 (comparison only), EPSG:28191 | One record per school with `school_id`. Never merged automatically. MoE is from 2015 and under-represents private schools [TEAM T6]. |
| Boundaries | OCHA COD-AB v1 (valid from 2023-10-19, current HDX version), `pse_admin2`; Nablus Governorate = `adm2_pcode` `PSE.001.004` (605.0 km², 60,507 cell centres) | Areas use cells whose centre lies inside the polygon (`src/grid.py` `polygon_mask`) [TEAM T9, amended 12 Dec] |

**Rule:** bring every other dataset **to** the master grid. Never move S or FHI to another grid: resampling them would change the very values the professors asked us to keep.

**NoData [TEAM T5]:**
- Never filled, interpolated or estimated, and never treated as zero runoff.
- Results that need a missing input are reported as unavailable.
- Nablus has no missing cells. West Bank-wide, the gaps are the Dead Sea, thin border strips and a 1.7 km² hole south of Hebron (`docs/DECISION_REVIEW_2026-12-11.md` §4).

---

## 2a. FHI classes [TEAM T2]

**Method:** Dr. Shadeed's published method, 5-class Jenks natural breaks (Shadeed 2019, p. 12), applied to the supplied raster. The numeric breaks were **not published** in the paper.

**Breaks:** recomputed exactly on all 562,026 valid cells: **3.77 / 4.63 / 5.13 / 5.65**.

**Check against the paper:**
- They reproduce the published West Bank class areas within 25 km² per class.
- They reproduce the district shares in Table 4 within 0.9 percentage points on average.

**Rule:**
1. Round FHI to 2 decimals. The float32 values carry noise of ≤ 9 × 10⁻⁷; for example, "5.65" is stored as 5.6499996, 5.6500001 and 5.6500006.
2. A value equal to a break goes to the **lower** class (the ArcMap convention): `np.digitize(np.round(fhi, 2), breaks, right=True) + 1`.
3. NoData → class 0, "no data".

---

## 3. Spatially distributed rainfall R [TEAM T7, T8]

### 3.1 Source

The **Open-Meteo Forecast API** (free for non-commercial use, CC BY 4.0) already works in our project (`notebooks/14_openmeteo.ipynb`).

**Request a named model, never the automatic "best match".** "Best match" mixes models and does not report which one it used, so our results would not be reproducible. **Decision: `models=ecmwf_ifs`** (to be confirmed against the official documentation in Step 3.1). Models considered:

| Model (Open-Meteo name) | Native resolution | Notes |
| --- | --- | --- |
| ECMWF IFS HRES (`ecmwf_ifs`) | ~9 km (reduced Gaussian grid O1280) | Open data since Oct 2025; hourly to 90 h. Global, so it covers the West Bank. |
| DWD ICON-EU (`icon_eu`) | ~6.5 km (native ICON grid since 30 Nov 2026) | Tested on 11 Dec: returns data across the whole West Bank. Optional single comparison only. |
| DWD ICON global (`icon_global`) | ~11–13 km | Fallback. |

**Decision:** ECMWF IFS 9 km. ICON-EU is used for one optional comparison only. Record the **model name, forecast initialisation time (UTC), request time, forecast period and API parameters** with every rainfall raster. No model on Open-Meteo is finer than ~6.5 km over Palestine, and finer resolution alone does not mean a more accurate rainfall forecast (Mass et al. 2002). We do not claim that IFS is proven to be the most accurate model for Palestine.

**What the resolution means:** each forecast value represents a model cell of about **7–9 km**. A 100 m raster built from it contains about **5,000–8,000 identical cells per model cell**. That is a change of *grid*, not a gain in *information*.

### 3.2 Accumulation window [TEAM T11, replaces A1]

- R must be a storm depth in mm, because the SCS-CN equation uses event totals (NRCS NEH 630, Ch. 10). The equation has no time term, so rainfall intensity within the day is not represented (stated as a limitation).
- **Window = tomorrow's local calendar day in Palestine (`Asia/Hebron`), 00:00 to the following midnight.** The two local midnights are converted to UTC with the official time-zone rules: 24 h on normal days, 23 h on the spring daylight-saving day, 25 h on the autumn one (2026: 28 March = 23 h, 24 October = 25 h).
- Open-Meteo `precipitation` stamped T is the sum over the preceding hour, so the window (start, end] sums the stamps start+1 h … end. Winter example: 12 Dec = 11 Dec 22:00 → 12 Dec 22:00 UTC = stamps 11 Dec 23:00 … 12 Dec 22:00 UTC.
- The whole day must lie after the download (a forecast, never observations) and within +90 h of the model run (IFS is natively hourly up to +90 h).
- One pinned model run per download (Single Runs API, `run=<init>`); every archive folder and output file is new and is never overwritten. The manifest records the local date, local and UTC window, model run and request time.

### 3.3 From model points to the 100 m grid

1. **Query a lattice.** Request points every ~3 km over the West Bank bounding box plus a 10 km margin (34.85–35.65° E, 31.30–32.60° N), with `cell_selection=nearest`. The default (`land`) may pick a nearby cell with similar elevation instead of the nearest one; for rainfall we want the cell the point actually lies in. Send the points in batches (e.g. 100 per request) and stay within the free-tier limits.
2. **Keep distinct grid points.** Open-Meteo returns the latitude and longitude of the model grid point it used (Basmala's sample already shows this). Several lattice points map to the same grid point, so de-duplicate by the returned coordinates. The result is the model's own grid points covering the West Bank, each with one rainfall total.
3. **Project the points** from EPSG:4326 to EPSG:28191 with `pyproj`. The datum shift between WGS84 and Palestine 1923 is metres to tens of metres, negligible against a 9 km model cell, but do it properly anyway.
4. **Assign values to cells: nearest grid point** (equivalent to Thiessen/Voronoi polygons around the model points). For each 100 m cell centre, take the rainfall of the nearest model grid point (`scipy.spatial.cKDTree`). This:
   - keeps the model's values **exactly** (no invented values);
   - shows the true blocky resolution honestly;
   - works on irregular native grids (ECMWF O1280, ICON) as well as regular ones.
5. **Mask** the cells where S is NoData. Save as `data/processed/rain/wb_R_<model>_<runUTC>_<window>.tif` (float32, EPSG:28191, same transform as `wb_S.tif`). Also save a companion raster with the ID of the model cell used, for traceability.

**Why not bilinear interpolation or cubic resampling to 100 m?** A smooth surface *looks* more detailed, but it is still built only from the same ~9 km values. It creates gradients that the forecast does not contain (Bierkens et al. 2000; Gotway & Young 2002). If a smooth map is wanted for display, label it "interpolated for display only" and **always compute runoff from the nearest-point raster**.

### 3.4 What resolution means for the result (limitations to state)

- **Within one model cell, rainfall is the same everywhere.** Differences in Q between neighbouring 100 m cells come from S, not from rain.
- **The SCS-CN equation is nonlinear and has a threshold (Ia = 0.2S).** Real rainfall varies inside a 9 km cell, especially in convective storms. Applying the cell-average rain to every 100 m cell can underestimate runoff where rain is locally heavier and overestimate it where it is lighter. Our own data shows how strongly the nonlinearity matters for S: averaging S gave 1.3 mm instead of 5.3 mm for 80 mm of rain (see `docs/PROGRESS_REVIEW.md`). The same type of error applies to rainfall averaged over a model cell.
- **Forecast error** (timing, location and amount of rain) is usually larger than any of these effects. Optional later step: use the Open-Meteo Ensemble API to show the spread of possible R.

---

## 4. Cell-by-cell runoff [PROFESSORS equation; TEAM T4: Ia = 0.2S unchanged]

```python
import numpy as np

def scs_runoff(R, S):
    """Q (mm) per cell. R, S: arrays on the same grid (mm). NaN stays NaN."""
    R = np.asarray(R, dtype="float64"); S = np.asarray(S, dtype="float64")
    Ia = 0.2 * S
    Q = np.where(R > Ia, (R - Ia) ** 2 / (R + 0.8 * S), 0.0)
    return np.where(np.isnan(R) | np.isnan(S), np.nan, Q)
```

**Implementation rules:**

1. **Same grid check before computing:** the shape, transform and CRS of R must equal those of `wb_S.tif`. Stop with an error if not.
2. **Convert S from uint16 to float** before any arithmetic.
3. **NoData:** a cell is NoData in Q if it is NoData in R or in S. Save with an explicit NoData value (e.g. −9999).
4. **No averaging anywhere before the equation.** Statistics (means, sums, school summaries) are computed only **after** Q exists per cell.
5. **Units:** R, S and Q in mm. Volume per cell = Q (mm) × 10 m³ (because a cell is 100 m × 100 m).

**Tests (must pass before results are used):**

- The 6 hand checks in `results/runoff_hand_checks.csv`.
- Physical checks: 0 ≤ Q ≤ R; Q never decreases as R increases.
- **Regression test:** a constant R = 80 mm raster through the full pipeline gives a mean Q of 5.3 mm, as in `results/runoff_scenarios.csv` (dry rows).
- **Spot check:** 5 random cells recomputed by hand from their R and S.

---

## 5. School screening [TEAM T3, T10]

| Analysis | What is computed per school | Status |
| --- | --- | --- |
| **I1. School cell** | R, S, **Ia = 0.2 S** (T12), Q, FHI value and FHI class of the school's own 100 m cell | **Approved** |
| **I2. Neighbourhood** | For cells whose centre lies within **250 m** (21 cells) and **500 m** (81 cells) of the school's cell centre: `Q_mean`, `Q_max`, `pct_runoff` (% of valid cells with Q > 0), `n_valid`, `pct_valid`, coverage status (A4; named `coverage_250` / `coverage_500` in the table so it is not confused with `runoff_status`) | **Approved** |
| I3. Upslope contribution (routing, DEM) | Runoff generated upslope that drains through the school's cell | **Not implemented (T15, option A)**: future work; design in `docs/HAZARD_METHODOLOGY_PROPOSAL.md` §4 |
| Screening matrix / combined score (FHI class × runoff) | Combined category | **Not adopted** (T10, T13): FHI and runoff stay side by side |

**I2 coverage rule [TEAM A4]:**
- ≥ 80 % valid cells → `ok`;
- 50–80 % → `partial` (statistics reported, flagged);
- < 50 % → `insufficient` (no statistics).

**Two-part assessment per school [TEAM T13, decided 12 Dec]:**
- *Part 1, static susceptibility:* FHI value and class (Shadeed 2019). Always shown, also on dry days.
- *Part 2, tomorrow's modelled conditions:* R, S, Ia, Q at the school cell (I1); I2 at 250 and 500 m; and `runoff_status`:

| `runoff_status` | Rule (first match wins) | Meaning |
| --- | --- | --- |
| `insufficient_data` | the school's cell is NoData | cannot be assessed |
| `runoff_at_school` | Q > 0 at the school's cell (also when nearby cells have runoff) | forecast rain exceeds the Ia of the school's cell, so the model generates runoff there |
| `insufficient_data` | Q = 0 at the cell and 500 m coverage is `insufficient` (A4) | "nothing nearby" cannot be claimed |
| `runoff_nearby` | Q = 0 at the cell, Q > 0 in at least one valid cell within 500 m | runoff is generated near the school, not at its cell |
| `no_modelled_runoff` | otherwise | the model generates no runoff at or within 500 m; **not a guarantee of safety** |

Code: `src/screening.py` (`runoff_status`, tests in `tests/test_screening.py`). The status describes the model result. It is not a warning, hazard level or risk class.

**Why "no modelled runoff" does not mean "safe" [TEAM T10, T13, T15]:** `no_modelled_runoff` says only that tomorrow's forecast rain stays below the initial abstraction (Ia = 0.2 S) of the school's cell and of every valid cell within 500 m, so the SCS-CN equation gives Q = 0 there. It is not a guarantee of safety; every answer says so ("عدم وجود جريان في النموذج ليس ضماناً للسلامة"). The reasons are in this project's own limits:
- runoff is not routed (I3 not implemented, T15): water generated upslope, in wadis or in streets can still reach the school;
- the rain is a forecast for a model cell of about 9 km; real rain varies inside it, especially in convective storms (§3.4), and the accuracy of the forecast for West Bank rainfall is not established (U3);
- drainage, culverts and buildings are not modelled, and nothing was validated against observed floods (T10);
- Part 1 still applies: a school in a high FHI class stays in that class on a day without modelled runoff.

**Sorting [TEAM T14]:** optional, by one stated indicator (Q at the cell, or I2 `Q_mean` / `Q_max` / `pct_runoff` at 250 or 500 m); ties by FHI value, then `school_id`; the criterion is named in every answer. If no school has runoff, the answer says so.

**Forecast freshness:** every answer names the model run and the local day. Only a forecast for tomorrow is called current; older runs are "archived examples" (`forecast_freshness`).

**Wording rules:**
- I2 describes runoff **generated within** 250 / 500 m of a school. It does **not** describe water that reaches the school.
- FHI and runoff stay **separate indicators**, shown side by side. There is no weighted score, threshold class or warning.
- The tool is a **School Flood Exposure Screening and Decision Support tool**. It is not a flood prediction, inundation, risk-assessment or early-warning system.
- Never say that runoff reaches a school, that a school will flood, or that zero modelled runoff means students are safe.

---

## 6. Coordinate reference systems: summary

| Data | Native CRS | Action |
| --- | --- | --- |
| `wb_S.tif`, `wb_fhi.tif` | LOCAL_CS "Palestine 1923 / Palestine Grid" | Assign **EPSG:28191** explicitly; never reproject |
| Open-Meteo grid points | EPSG:4326 | Project the points to EPSG:28191, then assign to cells |
| Schools, boundaries | EPSG:4326 → 28191 (done by Basmala) | Already in 28191 |

---

## 7. References

- USDA NRCS (2004). *National Engineering Handbook, Part 630 Hydrology, Chapter 10: Estimation of Direct Runoff from Storm Rainfall.* [PDF](https://directives.nrcs.usda.gov//sites/default/files2/1712930634/Part%20630%20-%20Hydrology.pdf)
- Shadeed, S. & Almasri, M. (2010). Application of GIS-based SCS-CN method in West Bank catchments, Palestine. *Water Science and Engineering* 3(1). [DOAJ](https://doaj.org/article/7df81d9253d84b65a3f915171db59a36)
- Shadeed, S. (2019). GIS-based flood hazard mapping in the West Bank, Palestine. *An-Najah Univ. J. Res.* 33(1). [PDF](https://journals.najah.edu//media/journals/full_texts/1_ErPaXt6.pdf)
- Shadeed, S. (2023). The potential use of the SCS-CN method to estimate extreme floods in the West Bank data-scarce catchments. *An-Najah Univ. J. Res.* 37(2). [PDF](https://journals.najah.edu/media/journals/full_texts/3_yqwo4u3.pdf)
- Soulis, K. X. & Valiantzas, J. D. (2012). SCS-CN parameter determination using rainfall-runoff data in heterogeneous watersheds: the two-CN system approach. *Hydrol. Earth Syst. Sci.* 16, 1001–1015. [PDF](https://hess.copernicus.org/articles/16/1001/2012/hess-16-1001-2012.pdf)
- Bartlett, M. S. et al. (2016). Beyond the SCS-CN method: a theoretical framework for spatially lumped rainfall-runoff response. *Water Resources Research.* [PDF](https://water.usask.ca/hillslope/documents/pdfs/2016/16-19%20Bartlett_et_al-2016-Water_Resources_Research.pdf)
- Hawkins, R. H., Ward, T. J., Woodward, D. E. & Van Mullem, J. A. (2009). *Curve Number Hydrology: State of the Practice.* ASCE.
- Bierkens, M. F. P., Finke, P. A. & de Willigen, P. (2000). *Upscaling and Downscaling Methods for Environmental Research.* Kluwer.
- Gotway, C. A. & Young, L. J. (2002). Combining incompatible spatial data. *Journal of the American Statistical Association* 97(458), 632–648.
- Open-Meteo. Forecast API documentation (models, `cell_selection`, multi-location requests). [Docs](https://open-meteo.com/en/docs) · [ECMWF API](https://open-meteo.com/en/docs/ecmwf-api) · [DWD ICON API](https://open-meteo.com/en/docs/dwd-api)
- Mass, C. F., Ovens, D., Westrick, K. & Colle, B. A. (2002). Does increasing horizontal resolution produce more skillful forecasts? *BAMS* 83(3), 407–430.
- Kwan, M.-P. (2012). The Uncertain Geographic Context Problem. *Annals of the AAG* 102(5), 958–968.
- ECMWF (2026). 9 km free and open data. [News](https://www.ecmwf.int/en/about/media-centre/news/2026/9-km-free-and-open-data-offers-step-change-localised-forecasts)
