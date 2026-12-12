# Data dictionary: school layers and screening table

**Owner:** Basmala. **Steps:** 1.4 (primary school layer), 5.1 (screening table). **CRS:** EPSG:28191 for every layer.

## Primary school layer

`data/processed/schools_primary_moe2015.gpkg`, layer `schools`, 323 points. Built in `notebooks/13_moe2015_schools.ipynb`.

| Column | Type | Meaning |
| --- | --- | --- |
| `school_id` | text | `NBL-1001` … `NBL-1323`. Never regenerated once shared. |
| `source` | text | `MOE2015` |
| `source_id` | text | MoE school code (`schid`, 8 digits) |
| `name`, `name_ar` | text | Name from the source's Arabic-name field. For 230 schools that field is written in Latin letters in the source; kept as given |
| `name_en` | text | English name as in the source; missing for 4 schools |
| `authority_inferred` | text | `government` / `UNRWA` / `private`, **inferred** (A5): code starting with 40 = UNRWA; "خاصة" or "خاصه" in the name = private; otherwise government |
| `locality_name`, `locality_code` | text | `locname` and `locid` from the source, present for 91 and 93 schools; empty = not in the source |
| `directorate` | text | Education directorate (Nablus, South Nablus, Salfit). Not the governorate. |
| `x`, `y` | float | Coordinates, metres |
| `row`, `col` | int | Master-grid cell that contains the school (`src.grid.cell_of`) = the I1 cell |

## School screening table

`results/school_screening_nablus_<run>.csv` and `data/processed/school_screening_nablus_<run>.gpkg` (layer `screening`), one row per school. Built in `notebooks/15_school_screening.ipynb` with `src/schools.py`.

Runs: `TEST_uniform50`, `TEST_uniform80`, `TEST_uniform100` (uniform rain on every cell: **scenarios, not forecasts**) and `ecmwf_ifs_<model run>_for<local date>` (forecast for one local day, T11).

### Identity

`school_id`, `source_id`, `name_ar`, `name_en`, `authority_inferred`, `directorate`, `row`, `col`: as in the primary layer. `run`: the run name.

### I1: the school's own 100 m cell

| Column | Unit | Meaning |
| --- | --- | --- |
| `R_mm` | mm | Rainfall of the run at the cell (forecast: the 9 km model value repeated on its 100 m cells, T8) |
| `S_mm` | mm | Retention S of the cell (`wb_S.tif`, as given, P1–P3) |
| `Ia_mm` | mm | Initial abstraction Ia = 0.2 S: the rain the cell absorbs before runoff starts (T12) |
| `Q_mm` | mm | Runoff generated in the cell: `scs_runoff(R, S)`; 0 when R ≤ Ia |
| `fhi` | index | Flood Hazard Index of the cell (Shadeed 2019), rounded to 2 decimals |
| `fhi_class`, `fhi_class_label` | 0–5 | FHI class by T2 (`classify_fhi`); 0 = No data |
| `data_status` | text | `ok`, or `nodata:` followed by the layers with NoData at the cell (T5: never filled) |

### I2: runoff generated within 250 m and 500 m

For each radius (`_250`, `_500`): the cells whose centre lies within the radius of the school cell's centre (A3): 21 and 81 cells. Nothing is routed, so this is runoff **generated within** the distance, not runoff reaching the school.

| Column | Unit | Meaning |
| --- | --- | --- |
| `Q_mean_<r>` | mm | Mean Q over the valid cells of the window |
| `Q_max_<r>` | mm | Highest Q in the window |
| `pct_runoff_<r>` | % | Share of the valid cells with Q > 0 |
| `n_valid_<r>` | cells | Valid cells in the window (of 21 or 81); cells outside the grid are not valid |
| `pct_valid_<r>` | % | 100 × `n_valid` / window size |
| `status_<r>` | text | A4: `ok` (≥ 80 % valid), `partial` (50–80 %), `insufficient` (< 50 %; the three statistics are then empty) |

### Not in the table (on purpose)

- No combined score, threshold, risk class or warning (T10).
- The runoff status and sorting of the hazard proposal (T13, T14) and the upslope indicator I3 (T15) are not decided yet.

## Other outputs of notebook 15

| File | Content |
| --- | --- |
| `results/school_screening_summary.csv` | One row per run: R range at the schools, schools with Q > 0, schools with runoff within 500 m, I2 coverage, closest school to runoff onset |
| `results/school_i1_vs_i2_TEST_uniform50.csv` | I1 against I2 on the 50 mm scenario (reproduces the decision review) |
| `results/school_screening_handcheck_TEST_uniform80.csv` | Five schools with their expected values, for the hand check in QGIS |
