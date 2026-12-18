# Scientific method and limits: summary

**Status:** draft for Zaina's review, 18 December 2026. **Written for:** the professor and the discussion.
**Full version:** `docs/METHODOLOGY.md` (it is also a source of the document search, so it is not changed here). Nothing in this summary is new.

## 1. What the project does

It screens the 323 schools of Nablus Governorate from two sides that stay apart:

1. **Static susceptibility:** the Flood Hazard Index (FHI) of Shadeed (2019) at the school's 100 m cell.
2. **Tomorrow's modelled runoff:** calculated from the ECMWF IFS rain forecast with the SCS curve number equation.

It is decision support for choosing which schools to look at first. It is **not** a flood forecast and **not** a warning system.

## 2. Method

| Step | Rule |
| --- | --- |
| Grid | 100 m cells of the S raster, EPSG:28191. S and FHI are never resampled |
| Rain R | total of tomorrow's local day (Asia/Hebron); each cell takes the nearest model point, about 9 km apart |
| Retention S | one value per cell, constant in time (decision of the professors) |
| Initial abstraction | Ia = 0.2 S |
| Runoff | Q = (R - Ia)² / (R + 0.8 S) if R > Ia, otherwise 0; calculated per cell, averaged only afterwards |
| FHI classes | five natural-breaks classes: 3.77 / 4.63 / 5.13 / 5.65; a value on a break belongs to the lower class |
| Around a school | cells within 250 m and 500 m: mean, highest value and share with runoff |
| PCBS | shown as published, at the published level and period; never divided into smaller areas |

## 3. Terms that must not be mixed

| Term | Meaning here |
| --- | --- |
| Susceptibility | FHI: how prone a place is, without a date |
| Exposure | people or buildings located in a hazard area. The project shows where schools stand; it does **not** calculate an exposure index |
| Vulnerability | how easily something is harmed. **Not** assessed |
| Modelled runoff | depth of water that leaves the cell as runoff, in mm. **Not** the depth of flood water |
| Inundation | land really under water. **Not** modelled |
| Flood risk | hazard, exposure and vulnerability together. **Not** calculated |

## 4. Limits

- **The system cannot establish whether a flood will or will not happen.** Questions about this get that sentence first, then the modelled runoff.
- **Not validated against observed floods.** No such records were available.
- **Zero runoff is not a guarantee of safety.** Water from upstream, wadis, streets and drains is not included; there is no routing.
- **Runoff generated near a school does not necessarily reach it.**
- **Rain detail is about 9 km.** The 100 m grid does not add rain information. Forecast error can be larger than every other effect.
- **Areas are counted in whole 100 m cells.** A cell belongs to an area if its centre lies inside. Distances to schools are measured from the centre of the school's cell; measuring from the school point moved 4 of 638 cells in one test area. Where a drawn edge passes within 1 to 2 m of cell centres, another program can count a few cells more or less.
- **Daily total only.** Intensity within the day is not represented.
- **S does not change with soil wetness.** This is future research.
- **School list of 2015.** Private schools are under-represented, and a school is one point, not a building.
- **FHI breaks were recomputed.** The paper gives the method, not the numbers; our breaks reproduce its district table within 0.91 percentage points on average.
- **A scenario is not a forecast**, and an archived forecast is not tomorrow's. Both are always labelled.
- **The language model can be wrong.** Code removes unsupported sentences, but the checks read words and numbers, not full meaning; sometimes a correct sentence is removed too.

## 5. How it was checked

| Check | Result |
| --- | --- |
| QGIS, 13 December | all essential checks pass: grid, classes, rain, runoff equation, school values |
| PostGIS, files and QGIS | same schools and distances |
| PCBS copy in the database | 8,221 of 8,221 values equal, 56 empty values kept empty |
| Acceptance test with the assistant | **not run yet** |
