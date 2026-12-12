# QGIS spatial and visual validation (before Step 8.1)

**Who:** Zaina does every step in QGIS; Basmala reviews the results.
**Why:** Python checks the numbers. QGIS checks them again in an independent program, and catches what only the eye catches: wrong place, wrong grid, holes, edges.
**Result:** fill in the **Observed** column. Save the project as `tests/acceptance/qgis_reference.qgz` (Step 10.1 reuses it). Save the evidence listed in section 9.

**Updated 12 Dec 2026** with Basmala's layers (H2) and the final decisions (T9 amended, T13–T15).

**Which forecast to load**
- **Reference run for the checks:** ECMWF IFS run 11 Dec 06:00 UTC, forecast for **12 Dec**. This is now an **ARCHIVED example**, chosen because it has real rain (0–4 mm), so the nearest-point patches are visible. Validation checks the *method*, so an archived reference is correct, as long as it is labelled archived.
- **Current forecast (for tomorrow, 13 Dec):** run 12 Dec 06:00 UTC. It is almost dry (R = 0 or 0.1 mm), so it is only opened once in section 5b to check its date.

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

| Group (create it in the Layers panel) | Layer | File |
| --- | --- | --- |
| INPUTS | FHI | `data/raw/wb_FHI/wb_fhi.tif` |
| INPUTS | S | `data/raw/wb_FHI/wb_S.tif` |
| INPUTS | FHI class | `data/processed/fhi/wb_fhi_class.tif` (colours load from the `.qml`) |
| INPUTS | Ia | `data/processed/runoff/wb_Ia_0.2S.tif` |
| ARCHIVED FORECAST 12 Dec | R | `data/processed/rain/wb_R_ecmwf_ifs_2026121106_for20261212.tif` |
| ARCHIVED FORECAST 12 Dec | R point id | `data/processed/rain/wb_R_ecmwf_ifs_2026121106_for20261212_pointid.tif` |
| ARCHIVED FORECAST 12 Dec | Q | `data/processed/runoff/wb_Q_ecmwf_ifs_2026121106_for20261212.tif` |
| FORECAST 13 Dec (current) | R | `data/processed/rain/wb_R_ecmwf_ifs_2026121206_for20261213.tif` |
| SCENARIOS (not forecasts) | Q 80 mm (50/100 optional) | `data/processed/runoff/TEST_wb_Q_uniform80.tif` |
| VECTORS | Governorates | `data/raw/boundaries/pse_admin2.shp` (EPSG:4326, shown in 28191 on the fly) |
| VECTORS | Schools (primary) | `data/processed/schools_primary_moe2015.gpkg`, layer `schools` (EPSG:28191) |

4. **Label the CRS of the two original rasters:** right-click `wb_fhi` → **Layer CRS → Set Layer CRS → EPSG:28191**; same for `wb_S`. This only *labels* the coordinates. **Never** use Reproject or Warp: that would resample S (T8).
5. Background: Browser → **XYZ Tiles → OpenStreetMap**.

---

## 1. ★ Grid, alignment and position (10 min)

For each raster: right-click → **Properties → Information**.

| Check | Expected | Observed |
| --- | --- | --- |
| Width × height | 653 × 1338 | |
| Pixel size | 100, −100 | |
| Extent | 138561.0, 83538.375 : 203861.0, 217338.375 | |
| CRS | EPSG:28191 | |
| FHI min / max | 1.83 / 7.51 | |
| Position | Nablus city sits on Nablus on the OSM background | |

Zoom very close (one cell = 100 m) and switch layers on and off: **cell edges must coincide exactly**. Use **Identify Features** (Ctrl+Shift+I) with the mode set to **All layers**: one click shows every layer at that cell.

*Why:* runoff is computed cell by cell (P2). A shift of part of a cell would combine one cell's R with a neighbour's S.

---

## 2. ★ FHI classes: the T2 rule, recomputed independently (10 min)

Processing → **Reclassify by table**:
- Input: `wb_fhi`.
- Table (min, max, value): `0, 3.775, 1` · `3.775, 4.635, 2` · `4.635, 5.135, 3` · `5.135, 5.655, 4` · `5.655, 10, 5`.
- Range boundaries: **min < value <= max**.

Then **Raster calculator**: `"Reclassified@1" - "wb_fhi_class@1"` → **min = max = 0**.

*Why the half-way breaks:* our rule is "round to 2 decimals, then a value on a break goes to the lower class". FHI carries tiny storage noise (5.65 is stored as 5.6499996 / 5.6500001 / 5.6500006); everything that rounds to 5.65 is below 5.655, so the half-way breaks reproduce the rounding.

*Optional:* the class counts (Raster layer unique values report) are 43,425 / 84,800 / 158,312 / 205,640 / 69,849. Repeating the reclassification with the raw breaks gives 9,942 different cells, which shows why rounding matters.

---

## 3. ★ S and Ia (5 min)

| Check | Expected | Observed |
| --- | --- | --- |
| Raster calculator `0.2 * "wb_S@1" - "wb_Ia_0.2S@1"` | min = max = 0 | |
| Identify at the school NBL-1145 (Nablus centre) | S 90, Ia 18.0 | |

*Optional:* S has 16 distinct values (90 … 946). FHI and S NoData differ slightly along the borders (1,610 cells S-only, 166 FHI-only); this is expected (T5). Nablus Governorate has none.

---

## 4. ★ R, the nearest-point rule, on the archived 12 Dec run (15 min)

1. **Layer → Add Delimited Text Layer** → `data/processed/rain/wb_R_ecmwf_ifs_2026121106_for20261212_points.csv`, X = `x`, Y = `y`, CRS **EPSG:28191**. Label with `R_mm`.
2. Processing → **Voronoi polygons** on that points layer.

| Check | Expected | Observed |
| --- | --- | --- |
| Pattern | patches about 9 km across; patch edges follow the Voronoi edges (within one 100 m cell) | |
| Value in a patch | = `R_mm` of the point inside it; the point-id raster = that point's `point_id` | |
| Min / max (West Bank) | 0 / 4.0 mm | |
| Identify at 3 schools | NBL-1145 **0.9** · NBL-1024 (Huwwara) **0.4** · NBL-1257 (northernmost) **0.2** mm | |

The same three values came from direct API calls (`results/rain_spot_checks_wb_R_ecmwf_ifs_2026121106_for20261212.csv`).

*Why:* this proves every cell got its nearest model point's rain unchanged (T8), and shows honestly that R has 9 km detail.

### 4b. ★ Current forecast date (2 min)
Open `data/processed/rain/wb_R_ecmwf_ifs_2026121206_for20261213.json`: `window_local_date` = **2026-12-13**, window 12 Dec 22:00 → 13 Dec 22:00 UTC, 24 h, `init_utc` 2026-12-12T06:00Z. Its R is 0 or 0.1 mm everywhere.

---

## 5. ★ Q and R − Ia (5 min)

| Check | Expected | Observed |
| --- | --- | --- |
| Q (archived 12 Dec): min / max | 0 / 0 | |
| Raster calculator `"wb_R_ecmwf_ifs_2026121106_for20261212@1" - "wb_Ia_0.2S@1"` | maximum **−14.0** (negative everywhere = no runoff anywhere) | |
| Q NoData | exactly where S is NoData | |

*Why Q = 0:* runoff starts only when R > Ia = 0.2 S. The smallest Ia is 18 mm and the largest R is 4.0 mm. Q = 0 is the correct model answer, **not a guarantee of safety** (limitations in `docs/METHODOLOGY.md`).

---

## 6. ★ The equation, recomputed in QGIS (10 min, 80 mm only)

Raster calculator:
```
(80 > 0.2 * "wb_S@1") * (80 - 0.2 * "wb_S@1")^2 / (80 + 0.8 * "wb_S@1")
```
`(80 > 0.2*S)` is 1 where rain exceeds Ia and 0 elsewhere: Dr. Shadeed's `Con(...)`. Then `"QGIS_Q80@1" - "TEST_wb_Q_uniform80@1"` → **|difference| < 0.001**.

| Check | Expected | Observed |
| --- | --- | --- |
| Mean Q 80 mm, West Bank (Raster layer statistics) | 5.343 | |
| Identify: S 90 / 171 / 212 / 387 / 946 | Q = 25.289 / 9.675 / 5.664 / 0.017 / 0 | |

*Optional:* 50 mm (mean 0.739, max 8.393) and 100 mm (mean 10.762, max 39.093).

---

## 7. ★ Governorate boundary and Nablus summary (15 min)

| Check | How | Expected | Observed |
| --- | --- | --- | --- |
| Features | Attribute table of `pse_admin2` | 17 = 16 governorates + "Latrun No Man's Land" (`XJL`) | |
| Nablus | Select `"adm2_pcode" = 'PSE.001.004'` (the old code `PS0115` is in `adm2_srcid`) | 1 polygon | |
| Area | Field calculator, temporary field, `$area / 1e6` | **605.0 km²** | |
| Nablus Q, 80 mm | Processing → **Zonal statistics** (input: `TEST_wb_Q_uniform80`, zones: selected Nablus only; count, mean) | count **60,507**, mean **6.566** | |
| Nablus R, archived 12 Dec | Zonal statistics on R (min, max, mean) | 0.1 / 2.7 / 1.174 | |

*Why:* these are the Nablus rows of `results/runoff_summary_*.csv` (nb 05). Zonal statistics uses the cells whose centre lies inside the polygon, which is the same rule as our code (`polygon_mask`), so the count must match exactly.

*Optional:* the Table 4 district check (nb 02, mean difference 0.91 percentage points) is already done in Python; no QGIS step is needed.

---

## 8. ★ Schools (20 min)

| Check | How | Expected | Observed |
| --- | --- | --- | --- |
| Count and CRS | Layer properties | 323 points, EPSG:28191 | |
| All in Nablus | **Select by location**: schools *within* the Nablus polygon | 323 | |
| Position | Visual on OSM, zoom to 5 schools in different towns | on or next to built-up areas (A7: the MoE point, not the building) | |
| Values at schools | Processing → **Sample raster values** (input: schools; raster: `wb_fhi_class`, then `wb_fhi`, `wb_S`, archived R, `TEST_wb_Q_uniform80`) | see table below | |
| Classes at schools | On the sampled layer: **Statistics by categories** (or the attribute table filter) on the class | Very high **189**, High **100**, Medium **33**, Low **1** | |
| I2 window | Make a point at school NBL-1145's **cell centre** (174211.0, 180788.4; row 365, col 356) and buffer it by 500 m and 250 m. **Clip raster by extent** `wb_S` to about 2 km around it, then **Raster pixels to points**, then **Select by location** (points within each buffer) | **81** and **21** cell centres | |

**Expected values at the spot-check schools:**

| school_id | FHI | Class | S | Ia | R 12 Dec (archived) | R 13 Dec | Q 80 mm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| NBL-1145 | 6.99 | Very high | 90 | 18.0 | 0.9 | 0.0 | 25.289 |
| NBL-1024 | 6.49 | Very high | 90 | 18.0 | 0.4 | 0.0 | 25.289 |
| NBL-1257 | 5.55 | High | 171 | 34.2 | 0.2 | 0.0 | 9.675 |
| NBL-1001 | 5.37 | High | 171 | 34.2 | 0.4 | 0.0 | 9.675 |

Keep the sampled layer: when Basmala's I1/I2 table (Step 5.1) arrives, five schools are compared with it.

*Data note (U6):* the `name_ar` field holds English text for 229 of the 323 schools. This comes from the MoE source; it is not an error in our processing.

---

## 9. ★ Evidence to save for the report (`docs/figures/qgis_validation/`)

| # | Screenshot / file | Shows |
| --- | --- | --- |
| 1 | `01_alignment.png`: zoomed cell edges of S, FHI class and R, with the Identify panel | grid alignment (§1) |
| 2 | `02_fhi_class_diff.png`: the difference raster with its statistics (0 / 0) | T2 rule independently reproduced (§2) |
| 3 | `03_R_voronoi.png`: R patches with points and Voronoi edges, the 3 schools labelled | nearest-point rule (§4) |
| 4 | `04_R_minus_Ia.png`: R − Ia statistics (max −14.0) | why Q = 0 (§5) |
| 5 | `05_Q80_diff.png`: QGIS Q80 − our Q80 statistics | equation reproduced (§6) |
| 6 | `06_nablus_zonal.png`: Nablus polygon + zonal statistics table | boundary, Nablus summary (§7) |
| 7 | `07_schools_fhi.png`: schools coloured by sampled FHI class on OSM, with the counts | school layer and classes (§8) |
| 8 | `qgis_reference.qgz` (in `tests/acceptance/`) | the reusable project |

Then copy the filled tables into this file (or a short note) and tell me about any surprise. After that we start Step 8.1.
