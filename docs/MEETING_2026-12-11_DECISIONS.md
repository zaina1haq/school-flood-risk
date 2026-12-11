# Meeting with Dr. Sameer Shadeed and Dr. Ihab Hijazi: decisions

**Meeting held:** Sunday 6 December 2026
**Documented:** 11 December 2026 (this is the date in the file name)
**Recorded by:** Zaina, from the team's meeting notes
**Status of this file:** only decisions made **by the professors** are recorded here. Decisions the team made afterwards are in `docs/TEAM_DECISIONS_2026-12-11.md`.

## Approved by the professors

### A1. Use the spatially distributed S, never an average

- `wb_S.tif` is the input. Every 100 m cell keeps its own S value.
- The West Bank average CN of about 50 in Shadeed & Almasri (2010) was computed to reach a general scientific conclusion. It is **not** a value to assign to every location.
- We must **not** use an average CN or an average S in runoff calculations.

### A2. Current scope: Spatial Variation, cell by cell

- Each raster cell has its own S value.
- Each cell receives the rainfall value R that corresponds to its geographical location.
- Runoff Q is computed independently for each cell from that cell's R and S, using Dr. Shadeed's equation:
  `Con(R > 0.2*S, (R - 0.2*S)^2 / (R + 0.8*S), 0)`
- S varies between cells but is **constant in time** for each cell in this project.
- S is **not** modified from previous rainfall or soil moisture in this project.

### A3. Temporal Variation is future research, outside the current scope

- Updating S (or CN) from antecedent rainfall, soil moisture and other hydrological factors is a possible extension *after* the project is completed.
- The professors suggested it could become a research study.
- See `docs/FUTURE_RESEARCH_TEMPORAL_VARIATION.md`.

## Consequences for our existing work

- The dry → average soil (AMC-I → AMC-II) conversion in notebook 03 modifies S based on moisture conditions, so it is **out of scope**. It stays in the repository only as a labelled exploratory experiment.
- Runoff is computed with `wb_S.tif` exactly as given.
- Full review: `docs/PROGRESS_REVIEW.md`.

## Questions not answered in the meeting

The meeting brief also raised the questions below. The professors did not answer them in the meeting. The team decided them on 11 December 2026, with evidence; see `docs/TEAM_DECISIONS_2026-12-11.md` (decision IDs in brackets).

| # | Question | Team decision |
| --- | --- | --- |
| Q1 | FHI class breaks | Jenks breaks 3.77 / 4.63 / 5.13 / 5.65 recomputed on all cells (Dr. Shadeed's published method; the numbers are not published in the paper) [T2] |
| Q2 | Rainfall accumulation window | 24 h, configurable; a team implementation assumption [T8, A1] |
| Q3 | Runoff routing / upslope accumulation | Not in this project; future research [T3] |
| Q4 | Ia = 0.2·S or 0.05·S | 0.2·S, exactly as in Dr. Shadeed's equation [T4] |
| Q5 | NoData cells (Dead Sea, border strips, a 1.7 km² hole south of Hebron) | Kept as NoData, never filled; Nablus has none [T5] |
| Q6 | Authoritative school layer; GeoMOLG access | MoE/UNICEF 2015 primary, OSM 2026 for comparison; no GeoMOLG token [T6] |
| Q7 | Flood records for validation | None available; future research |
