# QGIS spatial and visual validation (before Step 8.1)

**Who:** Zaina does every step in QGIS; Basmala reviews the results.
**Why:** Python checks the numbers. QGIS checks them again in an independent program, and catches what only the eye catches: wrong place, wrong grid, holes, edges.
**Result:** fill in the **Observed** column. Save the project as `tests/acceptance/qgis_reference.qgz` (Step 10.1 reuses it). Save the evidence listed in section 9.

**Updated 12 Dec 2026** with Basmala's layers (H2) and the final decisions (T9 amended, T13–T15).

**Status: COMPLETE (13 Dec 2026, Zaina, QGIS 4.2.3).** All ★ sections 0–9 pass. Project: `tests/acceptance/qgis_reference.qgz` (27 layers, relative paths, no temporary layers). Evidence: 7 screenshots in `docs/figures/qgis_validation/`. Review of 13 Dec: the sampled school values were compared with a direct Python read of the same rasters (323 schools × 5 rasters, zero difference) and with Basmala's screening table (same classes and Q80).

**Addition of 18 Dec 2026:** manual check of the acceptance references Q09 and Q16, section 10.

**Which forecast to load**

- **Reference run for the checks:** ECMWF IFS run 11 Dec 06:00 UTC, forecast for **12 Dec**. This is now an **ARCHIVED example**, chosen because it has real rain (0–4 mm), so the nearest-point patches are visible. Validation checks the _method_, so an archived reference is correct, as long as it is labelled archived.
- **Current forecast (for tomorrow, 13 Dec):** run 12 Dec 06:00 UTC. It is almost dry (R = 0 or 0.1 mm), so it is only opened once in section 4b to check its date. (It was "tomorrow" when this guide was written on 12 Dec; on the validation day, 13 Dec, it described that same day. Only its date fields are checked here.)

**Essential vs optional.** ★ = essential (about 1 h 45 min in total). The other checks are optional; skip them if time is short.

---

## 0. ★ Prepare the project (10 min)

1. Only once, in the repository folder:
   ```
   .venv\Scripts\python.exe scripts/make_fhi_class_raster.py
   .venv\Scripts\python.exe scripts/make_test_rasters.py
   ```
2. QGIS 3.28 or newer: **Project → Properties → CRS → EPSG:28191** (Palestine 1923 / Palestine Grid). Under **Measurements**, set the ellipsoid to **None / Planimetric**, so areas are plain map areas in m².
3. Add these layers:

| Group (create it in the Layers panel) | Layer                     | File                                                                        |
| ------------------------------------- | ------------------------- | --------------------------------------------------------------------------- |
| INPUTS                                | FHI                       | `data/raw/wb_FHI/wb_fhi.tif`                                                |
| INPUTS                                | S                         | `data/raw/wb_FHI/wb_S.tif`                                                  |
| INPUTS                                | FHI class                 | `data/processed/fhi/wb_fhi_class.tif` (colours load from the `.qml`)        |
| INPUTS                                | Ia                        | `data/processed/runoff/wb_Ia_0.2S.tif`                                      |
| ARCHIVED FORECAST 12 Dec              | R                         | `data/processed/rain/wb_R_ecmwf_ifs_2026121106_for20261212.tif`             |
| ARCHIVED FORECAST 12 Dec              | R point id                | `data/processed/rain/wb_R_ecmwf_ifs_2026121106_for20261212_pointid.tif`     |
| ARCHIVED FORECAST 12 Dec              | Q                         | `data/processed/runoff/wb_Q_ecmwf_ifs_2026121106_for20261212.tif`           |
| FORECAST 13 Dec (current)             | R                         | `data/processed/rain/wb_R_ecmwf_ifs_2026121206_for20261213.tif`             |
| SCENARIOS (not forecasts)             | Q 80 mm (50/100 optional) | `data/processed/runoff/TEST_wb_Q_uniform80.tif`                             |
| VECTORS                               | Governorates              | `data/raw/boundaries/pse_admin2.shp` (EPSG:4326, shown in 28191 on the fly) |
| VECTORS                               | Schools (primary)         | `data/processed/schools_primary_moe2015.gpkg`, layer `schools` (EPSG:28191) |

4. **Label the CRS of the two original rasters:** right-click `wb_fhi` → **Layer CRS → Set Layer CRS → EPSG:28191**; same for `wb_S`. This only _labels_ the coordinates. **Never** use Reproject or Warp: that would resample S (T8).
5. Background: Browser → **XYZ Tiles → OpenStreetMap**.

---

## 1. ★ Grid, alignment and position (10 min)

For each raster: right-click → **Properties → Information**.

| Check          | Expected                                         | Observed |
| -------------- | ------------------------------------------------ | -------- |
| Width × height | 653 × 1338                                       | 653 × 1338 for all six rasters (FHI, S, FHI class, Ia, R 12 Dec, Q 80 mm) — PASS |
| Pixel size     | 100, −100                                        | 100, −100 — PASS |
| Extent         | 138561.0, 83538.375 : 203861.0, 217338.375       | 138561.0, 83538.375 : 203861.0, 217338.375 for all six — PASS |
| CRS            | EPSG:28191                                       | EPSG:28191 for every raster in the saved project (`wb_fhi`, `wb_S` labelled as in §0 step 4; the files themselves carry an unnamed "Palestine 1923 / Palestine Grid" CRS) — PASS |
| FHI min / max  | 1.83 / 7.51                                      | 1.83 / 7.51 — PASS |
| Position       | Nablus city sits on Nablus on the OSM background | Nablus city and the schools sit on the Nablus built-up area on OSM (screenshot 07) — PASS |

**Alignment — PASS:** one Identify click at (174414, 178473) returns the same cell, column 358 / row 388, in `wb_S` (212), `wb_fhi_class` (3) and R 12 Dec (0.4 mm); cell edges coincide (screenshot 01).

Zoom very close (one cell = 100 m) and switch layers on and off: **cell edges must coincide exactly**. Use **Identify Features** (Ctrl+Shift+I) with the mode set to **All layers**: one click shows every layer at that cell.

_Why:_ runoff is computed cell by cell (P2). A shift of part of a cell would combine one cell's R with a neighbour's S.

---

## 2. ★ FHI classes: the T2 rule, recomputed independently (10 min)

Processing → **Reclassify by table**:

- Input: `wb_fhi`.
- Table (min, max, value): `0, 3.775, 1` · `3.775, 4.635, 2` · `4.635, 5.135, 3` · `5.135, 5.655, 4` · `5.655, 10, 5`.
- Range boundaries: **min < value <= max**.

Then **Raster calculator**: `"Reclassified@1" - "wb_fhi_class@1"` → **min = max = 0**.

_Why the half-way breaks:_ our rule is "round to 2 decimals, then a value on a break goes to the lower class". FHI carries tiny storage noise (5.65 is stored as 5.6499996 / 5.6500001 / 5.6500006); everything that rounds to 5.65 is below 5.655, so the half-way breaks reproduce the rounding.

**Observed — PASS:** `QGIS_FHI_diff.tif` (Raster layer statistics): count 562,026, min 0, max 0, mean 0, std 0, so all 562,026 valid FHI cells get the same class as `wb_fhi_class` (screenshot 02).

_Optional:_ the class counts (Raster layer unique values report) are 43,425 / 84,800 / 158,312 / 205,640 / 69,849. Repeating the reclassification with the raw breaks gives 9,942 different cells, which shows why rounding matters.

---

## 3. ★ S and Ia (5 min)

| Check                                               | Expected      | Observed |
| --------------------------------------------------- | ------------- | -------- |
| Raster calculator `0.2 * "wb_S@1" - "wb_Ia_0.2S@1"` | min = max = 0 | `QGIS_Ia_diff.tif`: count 563,470; min −0.0000015, max 0.0000031 mm. This is float32 rounding of 0.2 × S (millionths of a millimetre), not a difference in the method — PASS |
| Identify at the school NBL-1145 (Nablus centre)     | S 90, Ia 18.0 | S 90, Ia 18.0 (cell row 365, col 356) — PASS |

_Optional:_ S has 16 distinct values (90 … 946). FHI and S NoData differ slightly along the borders (1,610 cells S-only, 166 FHI-only); this is expected (T5). Nablus Governorate has none.

---

## 4. ★ R, the nearest-point rule, on the archived 12 Dec run (15 min)

1. **Layer → Add Delimited Text Layer** → `data/processed/rain/wb_R_ecmwf_ifs_2026121106_for20261212_points.csv`, X = `x`, Y = `y`, CRS **EPSG:28191**. Label with `R_mm`.
2. Processing → **Voronoi polygons** on that points layer.

| Check                 | Expected                                                                                | Observed                                                             |
| --------------------- | --------------------------------------------------------------------------------------- | -------------------------------------------------------------------- |
| Pattern               | patches about 9 km across; patch edges follow the Voronoi edges (within one 100 m cell) | Visually consistent within approximately one 100 m cell — PASS       |
| Value in a patch      | = `R_mm` of the point inside it; the point-id raster = that point's `point_id`          | R = 4.0 mm; point_id = 59 in both the point layer and rasters — PASS |
| Min / max (West Bank) | 0 / 4.0 mm                                                                              | Min = 0; Max = 4.0 mm; Mean = 0.805081 mm; Count = 563470 — PASS     |
| Identify at 3 schools | NBL-1145 **0.9** · NBL-1024 **0.4** · NBL-1257 **0.2** mm                               | NBL-1145 = 0.9; NBL-1024 = 0.4; NBL-1257 = 0.2 mm — PASS             |

The same three values came from direct API calls (`results/rain_spot_checks_wb_R_ecmwf_ifs_2026121106_for20261212.csv`).

_Why:_ this proves every cell got its nearest model point's rain unchanged (T8), and shows honestly that R has 9 km detail.

### 4b. ★ Current forecast date (2 min)

Open `data/processed/rain/wb_R_ecmwf_ifs_2026121206_for20261213.json`: `window_local_date` = **2026-12-13**, window 12 Dec 22:00 → 13 Dec 22:00 UTC, 24 h, `init_utc` 2026-12-12T06:00Z. Its R is 0 or 0.1 mm everywhere.

**Observed — PASS:** All forecast date and time fields match the expected values. The forecast covers 13 December 2026 from 00:00 to 24:00 local time (Asia/Hebron), with a 24-hour window. Rainfall ranges from 0.0 to 0.1 mm. No missing forecast hours.

---

## 5. ★ Q and R − Ia (5 min)

| Check                                                                          | Expected                                                     | Observed                                                                                                                                                     |
| ------------------------------------------------------------------------------ | ------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Q (archived 12 Dec): min / max                                                 | 0 / 0                                                        | Min = 0; Max = 0; Count = 563470 — PASS                                                                                                                      |
| Raster calculator `"wb_R_ecmwf_ifs_2026121106_for20261212@1" - "wb_Ia_0.2S@1"` | maximum **−14.0** (negative everywhere = no runoff anywhere) | Min = −189.199997; Max = −14.0; Mean = −58.797634 — PASS                                                                                                     |
| Q NoData                                                                       | exactly where S is NoData                                    | Both have 563470 valid cells; boundaries and NoData patterns are visually consistent. Exact cell-by-cell mask equality was not independently tested in QGIS; it was confirmed in Python on 13 Dec (Q NoData mask identical to S NoData mask) — PASS |

_Why Q = 0:_ runoff starts only when R > Ia = 0.2 S. The smallest Ia is 18 mm and the largest R is 4.0 mm. Q = 0 is the correct model answer, **not a guarantee of safety** (limitations in `docs/METHODOLOGY.md`).

---

## 6. ★ The equation, recomputed in QGIS (10 min, 80 mm only)

Raster calculator:

```
(80 > 0.2 * "wb_S@1") * (80 - 0.2 * "wb_S@1")^2 / (80 + 0.8 * "wb_S@1")
```

`(80 > 0.2*S)` is 1 where rain exceeds Ia and 0 elsewhere: Dr. Shadeed's `Con(...)`. Then `"QGIS_Q80@1" - "TEST_wb_Q_uniform80@1"` → **|difference| < 0.001**.

| Check                                             | Expected                               | Observed                                                   |
| ------------------------------------------------- | -------------------------------------- | ---------------------------------------------------------- |
| Mean Q 80 mm, West Bank (Raster layer statistics) | 5.343                                  | 5.343325617 mm — PASS                                      |
| Identify: S 90 / 171 / 212 / 387 / 946            | Q = 25.289 / 9.675 / 5.664 / 0.017 / 0 | Q = 25.289474 / 9.675461 / 5.664103 / 0.0173511 / 0 — PASS |

**Difference raster — PASS:** All 563,470 valid cells match exactly. Minimum = 0, maximum = 0, mean = 0, and standard deviation = 0. The difference is within the required tolerance of 0.001 mm.

_Optional:_ 50 mm (mean 0.739, max 8.393) and 100 mm (mean 10.762, max 39.093).

---

## 7. ★ Governorate boundary and Nablus summary (15 min)

| Check | How | Expected | Observed |
| --- | --- | --- | --- |
| Features | Attribute table of `pse_admin2` | 17 = 16 governorates + Latrun No Man's Land (`XJL`) | PASS - 17 |
| Nablus | Select `"adm2_pcode" = 'PSE.001.004'` (the old code `PS0115` is in `adm2_srcid`) | 1 polygon | 1 polygon — PASS |
| Area | Field calculator, temporary field, `$area / 1e6` | 605.0 km² | 604.998746 km² — PASS |
| Nablus Q, 80 mm | Processing → Zonal statistics (input: `TEST_wb_Q_uniform80`, zones: selected Nablus only; count, mean) | count 60,507, mean 6.566 | Count = 60507; Mean = 6.566419 — PASS |
| Nablus R, archived 12 Dec | Zonal statistics on R (min, max, mean) | 0.1 / 2.7 / 1.174 | Min = 0.1; Max = 2.7; Mean = 1.173897 — PASS |

_Why:_ these are the Nablus rows of `results/runoff_summary_*.csv` (nb 05). Zonal statistics uses the cells whose centre lies inside the polygon, which is the same rule as our code (`polygon_mask`), so the count must match exactly.

_Area note:_ QGIS gives 604.998746 km²; a plain planar area of the same polygon in EPSG:28191 (Python) is 605.016869 km². The 0.003 % difference comes from how QGIS measures area (probably on the ellipsoid). Both round to 605.0 km², and the cell count, which is what the results use, matches exactly.

_Optional:_ the Table 4 district check (nb 02, mean difference 0.91 percentage points) is already done in Python; no QGIS step is needed.

---

## 8. ★ Schools (20 min)

| Check              | How                                                                                                                                                                                                                                                                            | Expected                                                           | Observed |
| ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------ | -------- |
| Count and CRS      | Layer properties                                                                                                                                                                                                                                                               | 323 points, EPSG:28191                                             | 323 points, EPSG:28191 (`QGIS_schools_sampled`) — PASS |
| All in Nablus      | **Select by location**: schools _within_ the Nablus polygon                                                                                                                                                                                                                    | 323                                                                | 323 — PASS |
| Position           | Visual on OSM, zoom to 5 schools in different towns                                                                                                                                                                                                                            | on or next to built-up areas (A7: the MoE point, not the building) | Schools sit on or next to built-up areas (Nablus city, Huwwara, Beita, villages); screenshot 07 — PASS |
| Values at schools  | Processing → **Sample raster values** (input: schools; raster: `wb_fhi_class`, then `wb_fhi`, `wb_S`, archived R, `TEST_wb_Q_uniform80`)                                                                                                                                       | see table below                                                    | Fields `class_1`, `FHI_1`, `S_1`, `R_1`, `Q80_1` saved in `data/processed/QGIS_schools_sampled.gpkg`; the 4 schools below match the expected values. All 323 × 5 values equal a direct Python read of the same cells (zero difference) — PASS |
| Classes at schools | On the sampled layer: **Statistics by categories** (or the attribute table filter) on the class                                                                                                                                                                                | Very high **189**, High **100**, Medium **33**, Low **1**          | Very high 189, High 100, Medium 33, Low 1, Very low 0 (screenshot 07) — PASS |
| I2 window          | Make a point at school NBL-1145's **cell centre** (174211.0, 180788.375; row 365, col 356). **Clip raster by extent** `wb_S` to about 2 km around it, then **Raster pixels to points**. Count the points by **exact planar distance**: Field calculator `distance($geometry, make_point(174211.0, 180788.375))`, then select `<= 250` and `<= 500`. Buffers (250 m, 500 m) are only for the picture: do **not** count with Select by location on a buffer (see the note below) | **81** and **21** cell centres                                     | 441 cell centres in the clip; exact distance: **21** within 250 m, **81** within 500 m — PASS |

_I2 note (73 vs 81):_ the first attempt counted the cell centres with **Select by location** inside the 500 m buffer and got **73**, not 81. The cause is geometric, not an error in the data or the code. 12 cell centres lie **exactly** 500 m from the school's cell centre: 4 along the axes (±500, 0) and (0, ±500), and 8 at (±300, ±400) and (±400, ±300). QGIS draws a buffer as a polygon whose corners touch the true circle and whose edges cut slightly inside it. Points exactly on the circle therefore fall on or just outside the polygon. The saved 500 m buffer contains 69 points; the 73 probably also included the 4 axis points that lie on polygon corners (confirmed with PostGIS on 16 December: 69 without the edge, 73 with it). Our method (A3) uses exact distance, **distance ≤ radius**, which gives 81 (500 m) and 21 (250 m; no centre lies exactly 250 m away). This matches `src/schools.py` `window_offsets` and Basmala's `n_valid_250` / `n_valid_500` = 21 / 81.

**Expected values at the spot-check schools:**

| school_id | FHI  | Class     | S   | Ia   | R 12 Dec (archived) | R 13 Dec | Q 80 mm |
| --------- | ---- | --------- | --- | ---- | ------------------- | -------- | ------- |
| NBL-1145  | 6.99 | Very high | 90  | 18.0 | 0.9                 | 0.0      | 25.289  |
| NBL-1024  | 6.49 | Very high | 90  | 18.0 | 0.4                 | 0.0      | 25.289  |
| NBL-1257  | 5.55 | High      | 171 | 34.2 | 0.2                 | 0.0      | 9.675   |
| NBL-1001  | 5.37 | High      | 171 | 34.2 | 0.4                 | 0.0      | 9.675   |

Sampled layer kept: `data/processed/QGIS_schools_sampled.gpkg`. **Comparison with Basmala's I1/I2 table (Step 5.1), done 13 Dec:** classes equal at all 323 schools, Q80 equal at all 323 (`results/school_screening_nablus_TEST_uniform80.csv`). The 4 schools above also match her table (FHI, class, S, Ia, Q80, and `n_valid_250` / `n_valid_500` = 21 / 81). Basmala's own 5-school QGIS hand check (60 of 60 checks) is in `results/qgis_handcheck_TEST_uniform80.csv`.

_Data note (U6):_ the `name_ar` field holds English text for 229 of the 323 schools. This comes from the MoE source; it is not an error in our processing.

---

## 9. ★ Evidence to save for the report (`docs/figures/qgis_validation/`)

| #   | Screenshot / file                                                                    | Shows                                 |
| --- | ------------------------------------------------------------------------------------ | ------------------------------------- |
| 1   | `01_alignment.png`: zoomed cell edges of S, FHI class and R, with the Identify panel | grid alignment (§1)                   |
| 2   | `02_fhi_class_diff.png`: the difference raster with its statistics (0 / 0)           | T2 rule independently reproduced (§2) |
| 3   | `03_R_voronoi.png`: R patches with points and Voronoi edges, the 3 schools labelled  | nearest-point rule (§4)               |
| 4   | `04_R_minus_Ia.png`: R − Ia statistics (max −14.0)                                   | why Q = 0 (§5)                        |
| 5   | `05_Q80_diff.png`: QGIS Q80 − our Q80 statistics                                     | equation reproduced (§6)              |
| 6   | `06_nablus_zonal.png`: Nablus polygon + zonal statistics table                       | boundary, Nablus summary (§7)         |
| 7   | `07_schools_fhi.png`: schools coloured by sampled FHI class on OSM, with the counts  | school layer and classes (§8)         |
| 8   | `qgis_reference.qgz` (in `tests/acceptance/`)                                        | the reusable project                  |

**All 8 items saved (13 Dec).** Only the 7 `.png` files and the `.qgz` belong in git. `03_R_voronoi.pgw` is a georeferencing file QGIS writes when it saves a map image: it is not evidence and is not committed. The `QGIS_*` layers the project uses are in `data/processed/` (git-ignored, shared via Drive), so the project opens fully only where the data folders are synced.

**Surprises found and resolved:**
- I2 at 500 m: 73 vs 81 (see the I2 note in §8).
- Ia difference raster: ±0.000003 mm (float32 rounding, §3).
- Nablus area: 604.999 vs 605.017 km² (how QGIS measures area, §7).

None changes a result. Validation complete: Step 8.1 can start.

---

## 10. Manual check of the references Q09 and Q16 (18 December 2026)

**Done by hand by Zaina** in QGIS 4.2.3, EPSG:28191, from the original files. The steps and the expected values were prepared beforehand. **Result: both confirmed.** No reference value and no definition was changed.

**Q16: cells in a drawn area, partly without FHI**

| Quantity | Observed | Reference |
| --- | --- | --- |
| Raster cell centres in the area | 1,574 | 1,574 |
| with an FHI value | 1,073 (68.17 %, 10.73 km²) | 1,073 |
| NoData | 501 (5.01 km²) | 501 |
| centres inside the area, within 2 m of its edge | 14 | 14 |

**Q09: area within and beyond 500 m of a school**

| Distance measured from | Within | Beyond |
| --- | --- | --- |
| centre of the school's 100 m cell (**approved rule**) | 621 cells, 6.21 km² | 17 cells, 0.17 km² |
| original school point (sensitivity) | 625 cells, 6.25 km² | 13 cells, 0.13 km² |

All 638 cells of the area have an FHI value; 323 schools were used.

**Uncertainty that stays**

- Q09: the two rules differ by 4 of 638 cells. Six cells lie exactly 500 m from the centre of a school's cell and count as "within". An answer must name the rule.
- Q16: the 14 cells near the edge could be counted differently by another program or another coordinate conversion (0.9 % of 1,574).

**One mistake, found and corrected:** the first comparison with the original school points gave 620, because the layer already reduced to 621 cells was used as input. With all 638 cells the result is 625.

**Tools:** Reproject layer, Generate points (pixel centroids) inside polygons, Sample raster values, Polygons to lines, Geometry by expression, Extract within distance.

**Evidence:** `Sayl_Validation.gpkg` (local, not in Git; SHA-256 `3db23c858f17ff202720954d5684984aca122d457712a7e7e4f708587061331e`). Zaina also keeps screenshots and the QGIS processing logs.

| Layer | Features |
| --- | --- |
| `Q07_28191` (the area used for Q09) | 1 |
| `Q09_Centroids` | 638 |
| `Q09_Sampled` | 638, all with FHI |
| `Q09_Within500_CellCenters` | 621 |
| `Q09_Within500_OriginalSchools` | 625 |
| `Q16_28191` | 1 |
| `Q16_Boundary` | 1 |
| `Q16_Centroids` | 1,574 |
| `Q16_Sampled` | 1,574, of which 1,073 with FHI |
| `Q16_Edge_2m` | 14 |
| `Schools_Cell_Centers` | 323 |

The file also holds `layer_styles`, a QGIS table with the display styles.

**Check of the saved file (Python, 18 December, on a copy):** 11 layers, all in EPSG:28191, with the counts above. The areas, cell centres, FHI values, NoData cells, school cell centres and selected points equal a recalculation from the original files. QGIS and Python both use PROJ and GEOS, so the coordinate conversion itself is not checked independently.
