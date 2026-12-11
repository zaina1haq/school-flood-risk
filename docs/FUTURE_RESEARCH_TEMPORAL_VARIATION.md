# Future research: temporal variation of S

**Status:** OUT OF SCOPE for the current project (professor decision P3, meeting of Sunday 6 Dec 2026). Recorded here so the idea and our early experiment are not lost. The professors suggested this could become a research study after the project is completed.

## The idea

In the current project, S is fixed in time for each cell. In reality, the ground's retention changes with how wet it already is: after several rainy days, the same soil absorbs less, so the same storm produces more runoff. A temporal extension would update S (or CN) for each cell before each storm.

## Possible approaches (to study later)

| Approach | Basis | Note |
| --- | --- | --- |
| Antecedent runoff condition classes (ARC/AMC I–II–III) from previous 5-day rainfall | NRCS NEH 630 Ch. 10; Chow, Maidment & Mays (1988) conversion formulas | The classic method. Soulis & Valiantzas (2012) note that AMC as the main explanation of CN variability is now considered questionable. |
| Continuous soil-moisture accounting (S updated day by day) | Mishra & Singh (2003); Michel et al. (2005) | Physically better; more parameters. |
| Satellite or reanalysis soil moisture to adjust CN | e.g. ERA5-Land, SMAP | Needs calibration against observed runoff. |
| Calibration with observed events | e.g. the January 2013 flood (Watson et al. 2026) | Needs flow or flood-extent records. |

## What we already have (exploratory)

- `notebooks/03_scs_cn_runoff_scenarios.ipynb`, cells 6–10: AMC-I → AMC-II conversion (Chow et al. 1988), applied to `wb_S.tif`.
- `results/runoff_scenarios.csv` (AMC rows) and `maps/runoff_80mm_dry_vs_avg.png`.
- Finding: for a uniform 80 mm storm, mean runoff rises from 5.3 mm (S as given) to 21.8 mm (AMC-II), about 4×. The converted CN range (39–87, mean 69.4) matches the range in Shadeed (2023).
- **These results are not used in the current project.**

## Data the extension would need

- Antecedent rainfall per cell: Open-Meteo `past_days` (forecast models), or satellite rainfall: GPM IMERG (0.1°, half-hourly; Huffman et al.) or CHIRPS (0.05°, daily; Funk et al. 2015).
- Observed runoff or flood records for calibration and validation.

## Other future extensions (not in this project)

| Extension | Why it is not in this project |
| --- | --- |
| Runoff routing / upslope flow accumulation (DEM) | Team decision T3: no routing. It would answer "what reaches a school". |
| Parcel lookup, neighbourhood boundaries, walking routes | Listed as later additions in the course brief; no data in our scope |
| West Bank-wide screening | Needs the NoData handling already designed (T5) and a full school layer |
| Validation against observed floods | No flood records available |
| Forecast verification for West Bank rainfall | No peer-reviewed model comparison for Palestine was found |

## References

- USDA NRCS (2004). NEH Part 630, Ch. 10.
- Chow, V. T., Maidment, D. R. & Mays, L. W. (1988). *Applied Hydrology.* McGraw-Hill.
- Mishra, S. K. & Singh, V. P. (2003). *Soil Conservation Service Curve Number (SCS-CN) Methodology.* Kluwer.
- Michel, C., Andréassian, V. & Perrin, C. (2005). Soil Conservation Service Curve Number method: how to mend a wrong soil moisture accounting procedure? *Water Resources Research* 41.
- Soulis, K. X. & Valiantzas, J. D. (2012). *Hydrol. Earth Syst. Sci.* 16, 1001–1015.
- Funk, C. et al. (2015). The climate hazards infrared precipitation with stations (CHIRPS). *Scientific Data* 2, 150066.
