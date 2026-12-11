# QGIS spatial and visual validation (before Step 8.1)

**Who:** Zaina does every step in QGIS; Basmala reviews the results.
**Why:** Python checks the numbers; QGIS checks the numbers again in an independent program, and checks things that only the eye catches: wrong place, wrong grid, wrong colours, holes, edges.
**Result:** fill in the **Observed** column of each table. Save the QGIS project as `tests/acceptance/qgis_reference.qgz`; Step 10.1 reuses it for the acceptance references.

Expected values were computed on 11 Dec 2026 from the files listed below. The forecast files are the **current run**: ECMWF IFS run 11 Dec 06:00 UTC, **forecast for Saturday 12 Dec 2026** (local day, Asia/Hebron, T11). Older runs stay in the folders (never overwritten); do not load them.

---

## 0. Prepare the files and the project (10 min)

1. In the repository folder, create the layers that are not files yet (only once):
   ```
   .venv\Scripts\python.exe scripts/make_fhi_class_raster.py
   .venv\Scripts\python.exe scripts/make_test_rasters.py
   ```
2. Open QGIS (3.28 LTR or newer). **Project → Properties → CRS → EPSG:28191 (Palestine 1923 / Palestine Grid)**.
   *Why:* all our distances and areas are in metres in this CRS.
3. Load these rasters (**Layer → Add Layer → Add Raster Layer**):

| Layer | File |
| --- | --- |
| FHI (original) | `data/raw/wb_FHI/wb_fhi.tif` |
| S (original) | `data/raw/wb_FHI/wb_S.tif` |
| FHI class | `data/processed/fhi/wb_fhi_class.tif` (its colours load automatically from `wb_fhi_class.qml`) |
| R forecast (FORECAST) | `data/processed/rain/wb_R_ecmwf_ifs_2026121106_for20261212.tif` |
| R point id | `data/processed/rain/wb_R_ecmwf_ifs_2026121106_for20261212_pointid.tif` |
| Q forecast (FORECAST) | `data/processed/runoff/wb_Q_ecmwf_ifs_2026121106_for20261212.tif` |
| Ia = 0.2 S | `data/processed/runoff/wb_Ia_0.2S.tif` (T12) |
| R and Q, 50 / 80 / 100 mm (SCENARIOS, not forecasts) | `data/processed/runoff/TEST_wb_R_uniform{50,80,100}.tif`, `TEST_wb_Q_uniform{50,80,100}.tif` |

**Tip:** put the forecast layers in a group named **FORECAST 12 Dec** and the uniform layers in a group named **SCENARIOS (not forecasts)**, so the two are never confused.

4. **Assign the CRS of the two original rasters.** `wb_fhi.tif` and `wb_S.tif` carry only a "local" coordinate system. For each one: right-click → **Layer CRS → Set Layer CRS → EPSG:28191**.
   *Why:* this **labels** the coordinates; it does not move or resample anything. Our own files already carry EPSG:28191.
   *Do not* use "Reproject" or "Warp": that would resample S, which T8 forbids.
5. Add a background for orientation: **XYZ Tiles → OpenStreetMap** (Browser panel).

---

## 1. Grid and alignment: all rasters (10 min)

For each raster: right-click → **Properties → Information**.

| Check | Expected | Observed |
| --- | --- | --- |
| Width × height | 653 × 1338 | |
| Pixel size | 100, −100 | |
| Extent | 138561.0, 83538.375 : 203861.0, 217338.375 | |
| CRS | EPSG:28191 | |

Then zoom very close (one cell = 100 m) to any place and switch layers on and off: **cell edges must coincide exactly** in every layer.
Use **Identify Features** (Ctrl+Shift+I), and set the mode to **"Top down"** or **"All layers"**: one click shows the value of every layer at that cell.

*Why:* runoff is computed cell by cell (P2). If two rasters were shifted by even part of a cell, each cell's R would be combined with a neighbour's S.

---

## 2. FHI, original raster (5 min)

| Check | Expected | Observed |
| --- | --- | --- |
| Min / max (Properties → Information, or Symbology with "Accuracy: Actual") | 1.83 / 7.51 | |
| Identify at Nablus city, cell centre x 174211.0, y 180788.4 | FHI 6.99 | |
| NoData | Dead Sea and border strips are empty, never 0 | |

**Visual:** compare with Shadeed (2019), FHI map. Built-up areas and valleys are high; the patterns should look the same.

*Why:* this is the input everything else uses. If the CRS label were wrong, Nablus would not sit on Nablus on the OSM background.

---

## 3. FHI classes (15 min): the T2 rule, checked independently

**3a. Counts.** Processing Toolbox → **Raster layer unique values report** on `wb_fhi_class`:

| Class | Expected cells | ≈ km² (cells / 100) | Paper (2019) km² | Observed |
| --- | --- | --- | --- | --- |
| 1 Very low | 43,425 | 434.3 | 432 | |
| 2 Low | 84,800 | 848.0 | 836 | |
| 3 Medium | 158,312 | 1,583.1 | 1,608 | |
| 4 High | 205,640 | 2,056.4 | 2,046 | |
| 5 Very high | 69,849 | 698.5 | 702 | |

**3b. Re-create the classes in QGIS and compare.** Processing → **Reclassify by table**:
- Input: the original `wb_fhi`.
- Table (min, max, value): `0, 3.775, 1` · `3.775, 4.635, 2` · `4.635, 5.135, 3` · `5.135, 5.655, 4` · `5.655, 10, 5`.
- Range boundaries: **min < value <= max**.

Then **Raster calculator**: `"Reclassified@1" - "wb_fhi_class@1"`. **Expected: min = max = 0** (no cell differs).

*Why the half-way breaks (3.775 …)?* Our rule is "round to 2 decimals, then a value equal to a break goes to the lower class". FHI is stored with tiny noise (5.65 is stored as 5.6499996, 5.6500001 or 5.6500006). Any value that rounds to 5.65 is below 5.655, so the half-way break gives the same result as rounding, without a rounding function.

**3c. Why rounding matters (optional, 3 min).** Repeat 3b with the raw breaks `3.77, 4.63, 5.13, 5.65`. Expected: **9,942 cells differ**. These are the cells stored as, for example, 5.6500006, which fall on the wrong side of the break.
The old notebook rule ("a value equal to a break goes to the upper class") differed on 14,294 cells (≈ 143 km²).

**3d. Visual.** Compare with the FHI class map of Shadeed (2019): same pattern and colours, green → red.

---

## 4. S, retention (5 min)

| Check | Expected | Observed |
| --- | --- | --- |
| Distinct values (Symbology → Paletted/Unique values → Classify) | 16 values: 90, 115, 171, 202, 212, 235, 272, 285, 371, 387, 438, 495, 515, 581, 605, 946 | |
| Nablus city cell (174211.0, 180788.4) | 90 (built-up, lowest S) | |
| Eastern slopes / Jordan Valley | mostly 946 (highest S) | |

**Ia check (T12):** Raster calculator `0.2 * "wb_S@1" - "wb_Ia_0.2S@1"` → min = max = 0. Ia values are 18.0 (S 90) … 189.2 (S 946).

**NoData edges:** FHI and S do not have the same NoData cells. 1,610 cells have S but no FHI, and 166 cells have FHI but no S, mostly along the borders. This is expected (T5: never filled). Look at it once along the Green Line.

*Why:* S is used exactly as given (P1, T1). It has only 16 values because it comes from a land-use and soil classification.

---

## 5. R, forecast rainfall (15 min): the nearest-point rule (T8)

1. Load the model points: **Layer → Add Delimited Text Layer** → `data/processed/rain/wb_R_ecmwf_ifs_2026121106_for20261212_points.csv`, X field = `x`, Y field = `y`, CRS **EPSG:28191**. Label them with `R_mm`.
2. Style R with a graduated blue ramp.

| Check | Expected | Observed |
| --- | --- | --- |
| Pattern | Patches about 9 km across, one per model point; each patch contains its point | |
| Value inside a patch | equals `R_mm` of the point inside it (Identify) | |
| R point id raster | equals the `point_id` of the point inside the patch | |
| Spot checks (Identify) | Nablus city 0.9 mm · Huwwara (174411.0, 173188.4) 0.4 mm · Tubas (185011.0, 191888.4) 0.6 mm | |
| Min / max | 0 / 4.0 mm | |
| Window (Properties → Metadata, or the `.json`) | `window_local_date` 2026-12-12; 11 Dec 22:00 → 12 Dec 22:00 UTC; 24 h | |

**Independent check of "nearest point" (optional, 5 min):** Processing → **Voronoi polygons** on the points layer. Each Voronoi polygon is the area closer to its point than to any other point, so the patch edges must follow the polygon edges (to within one 100 m cell).

*Why:* this proves every cell got the rainfall of its nearest model grid point, unchanged (T8). It also shows honestly that R has 9 km detail, not 100 m detail.

---

## 6. Q, forecast runoff (5 min)

| Check | Expected | Observed |
| --- | --- | --- |
| Min / max | 0 / 0 | |
| NoData | exactly where S is NoData (Dead Sea, border strips) | |

*Why is it 0 everywhere?* Runoff only starts when rain is larger than Ia = 0.2 × S. The smallest Ia is 18 mm (S = 90), and the largest forecast rain is 4.0 mm. At the cell closest to producing runoff, rain is still 14.0 mm below Ia. Check it: Raster calculator `"wb_R_ecmwf_ifs_2026121106_for20261212@1" - "wb_Ia_0.2S@1"` → **maximum = −14.0** (negative everywhere means no runoff anywhere). **Q = 0 is the correct model answer.** Section 8 below explains why it is not a promise that schools are safe.

---

## 7. Uniform 50 / 80 / 100 mm scenarios (15 min): recompute Q in QGIS

**Raster calculator**, for 80 mm (repeat with 50 and 100):
```
(80 > 0.2 * "wb_S@1") * (80 - 0.2 * "wb_S@1")^2 / (80 + 0.8 * "wb_S@1")
```
The `(80 > 0.2*S)` part is 1 where rain exceeds Ia and 0 elsewhere, which is Dr. Shadeed's `Con(...)`.
Then: `"QGIS_Q80@1" - "TEST_wb_Q_uniform80@1"` → **|difference| < 0.001 everywhere**.

| Check | 50 mm | 80 mm | 100 mm | Observed |
| --- | --- | --- | --- | --- |
| Mean Q (Processing → Raster layer statistics) | 0.739 | 5.343 | 10.762 | |
| Max Q | 8.393 | 25.289 | 39.093 | |

**Hand check with Identify (Q in mm):**

| S (mm) | Ia = 0.2 S | Q at 50 mm | Q at 80 mm | Q at 100 mm |
| --- | --- | --- | --- | --- |
| 90 (e.g. Nablus city) | 18.0 | 8.393 | 25.289 | 39.093 |
| 212 | 42.4 | 0.263 | 5.664 | 12.306 |
| 387 | 77.4 | 0 | 0.017 | 1.247 |
| 438 | 87.6 | 0 | 0 | 0.341 |
| 946 | 189.2 | 0 | 0 | 0 |

**Visual:** runoff appears first in built-up areas (S = 90), then spreads as rain increases. Where S ≥ 438 (east), there is no runoff even at 80 mm.

---

## 8. Schools and governorate (when Basmala shares the layers; 20 min)

1. Load `data/raw/boundaries/pse_admin2.shp` and the MoE layer `data/raw/schools_moe2015/schools_WB.shp`. Both are EPSG:4326, and QGIS displays them in 28191 on the fly.
2. Select Nablus (`srcid` = `PS0115`). In the Field calculator, use `$area / 1e6` (project CRS 28191, ellipsoid "None / Planimetric"). Expected **≈ 605 km²**.
3. **Select by location:** MoE schools within Nablus. Expected **323**.
4. **Visual:** schools sit on built-up areas on the OSM background (A7: the school point, not the building).
5. Processing → **Sample raster values** for each raster (FHI, FHI class, S, R, Q) at the schools. Keep this layer: Step 5.1 compares 5 schools with Basmala's I1 table.
6. Later, for I2 (Step 5.1): buffer one school by 500 m and count the cell centres inside the circle around the school's cell centre. Expected 81 (21 for 250 m).

---

## 9. What to report back

- The filled tables (copy them into this file or a short note).
- Any surprise, with a screenshot (save in `docs/figures/qgis_validation/`).
- Then we start Step 8.1.
