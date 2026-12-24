# The Sayl website (`web/`)

Two pages, both in Arabic and right to left, like the assistant:

- `/`: an introduction for people who are not experts: the Earth zooming in to Nablus, a 3D map of the governorate with the 323 schools, a choice of rain amounts, tomorrow's forecast, an illustration of how ground holds rain, and how the method works.
- `/app`: the assistant, with chat, 3D map, school card and a "what if it rains" slider. It calls the **same** assistant as Streamlit (the real one, or the labelled test assistant) and keeps the response contract (`app/contract.py`).

## Run it

After the setup in `docs/SETUP_GUIDE.md`:

```powershell
.venv\Scripts\python -m web.server
```

Then open `http://127.0.0.1:8600`. To use the databases, set the three `SFR_..._BACKEND` variables of the `README.md` in the same window first; without them the website reads the local files. The address keeps the website on this computer. Do not open it to the internet (for example with a tunnel): `/api/map` sends the S values and FHI classes of Nablus, which are private data. `SAYL_WEB_HOST` and `SAYL_WEB_PORT` change it. No new package is needed: Starlette and uvicorn are already installed with `mcp`.

## It calculates nothing of its own

| On the page | Comes from |
| --- | --- |
| Map cells, S, FHI class | `mcp_server.data.static_grids()`, cells inside the Nablus governorate polygon (COD-AB) |
| Tomorrow's forecast: rain, runoff, status of each school | `mcp_server.data.rain_context("forecast")` and `point_query.cell_report`, the same calls as the tools. Tomorrow only; if there is none, the page says so and shows no older run in its place |
| Status names and FHI class names (English and Arabic) | `point_query.STATUS_SHORT` and `point_query.FHI_CLASS_TEXT` |
| Notes on missing cells and partial coverage around a school | `app.components.WARNINGS_AR` (`partial_nodata`, `neighbourhood_partial_coverage`), the wording of the Streamlit interface |
| "Make it rain" and the slider (same rain on every cell) | `web/static/js/engines/model.js`: the equation of `src/runoff.py` and the status rules of `src/screening.py`, with Ia = `config.IA_RATIO` × S sent by the server |
| Assistant answers | `/api/ask`: the real assistant or `app.mock_agent`, then `app.contract.normalize_response` and `validate_response` |

## Missing data is never zero

A value that is missing is shown as **«بيانات غير كافية»** (the tools' `insufficient_data`), in its own colour (purple), never as "no runoff":

- **No forecast for tomorrow:** no school gets a result. The home page step "توقع الغد" and the assistant page show all 323 schools as «بيانات غير كافية», the map cells and pins in the no-data colour, and the reason (the tools' `no_forecast` text). No older run is shown in its place.
- **A forecast cell without Q:** sent as 65535 in the Q grid and drawn as no data; the school's status is the tools' (`cell_report` gives `insufficient_data` when Q is missing at the school, or when the 500 m coverage is insufficient).
- **A cell without S:** kept on the map (sent as 65534; 65535 is outside the governorate) and drawn as no data; a school there is `insufficient_data` in every scenario.
- **A cell without FHI:** class 0, the tools' «لا توجد بيانات», drawn as no data on the FHI map. In the "both" view a school whose runoff status or FHI class is unknown is counted as «بيانات غير كافية», never as "runoff only" or "neither".
- **Partial data at or around a school:** the school card adds the interface's notes «بعض الخلايا بدون بيانات (غير معروفة، ليست صفراً).» and «البيانات لا تغطي كل الخلايا حول الموقع.», as the tools add `partial_nodata` and `neighbourhood_partial_coverage`.

The Nablus layers have no missing S or FHI cell today, so these cases appear only when the forecast is missing or incomplete; `tests/test_web.py` checks each of them with test data.

## Tomorrow and the scenario are kept apart

The forecast for tomorrow and a uniform-rain scenario are two different results and are never mixed:

- the map line says which one the map shows: tomorrow's forecast (with its date) or «سيناريو افتراضي … (ليس توقعًا)»;
- the side panel shows **tomorrow** in its own box (label «توقع الغد») and, when a rain amount is chosen, the **scenario** in a separate box (label «سيناريو افتراضي، ليس توقعًا»), each with its own status, its own "both" line and its own notes; the same for the governorate summary;
- on the home page the rain-amount steps say that they are a scenario, not tomorrow's forecast.

The forecast is renewed by the hourly scheduled task (`docs/SETUP_GUIDE.md`, where it is installed); the website reads what that task has published. Reload the page to see a new run.

## The map follows the assistant's answer

- An answer with schools marks them and zooms to them. An answer calculated with a rain scenario sets the same amount on the map; an answer calculated with the forecast returns the map to tomorrow's forecast; an answer without rain changes nothing (`SaylModel.schoolIds` and `SaylModel.answerRain`, from `technical.scenario` and `technical.forecast`, the amounts the tools used).
- Decimal amounts are used and shown as they are. Above 100 mm the map and the numbers use the true amount, and a line says that it is beyond the slider. The drawn height of the cells stops at 45 mm of runoff, where the colours end; the numbers do not.
- If an answer used several amounts, or another day than tomorrow, a line says what the map shows.
- The slider does not change the assistant's questions.
- «محادثة جديدة» clears the messages, the context, the school, the scenario and the map, and drops an answer that is still on its way.

## Moving the map

Left button: turns the tilted map, moves the north-up one. Right button, Shift or two fingers: move. Ctrl with the wheel: zoom; the wheel alone scrolls the page. Buttons: from above (north up), north up, whole governorate. The map does not turn by itself. The right button does not open the browser menu on the map.

## Drawing only when something changes

The 3D map draws while something moves (rain amount, view, the first 2.5 seconds of rain lines) and then rests; before, it was drawn again and again without a change. When the browser draws without the graphics card (`saylSlow()` in `engines/loop.js`), or when frames stay slow, the same map is drawn more simply: no shadows, no smoothed edges, fewer pixels, and cells change at once instead of moving. Cells, colours, schools and controls stay the same.

The street map draws each 100 m cell as one rectangle in screen pixels, and only after a movement has ended.

## Rain slider, chart and result tables

- The slider has a row of its own with a fixed place for the rain value; the school counts stand in a separate row below it, so nothing moves while dragging.
- The slider goes from 0 to 100 mm. A scenario above that (from the assistant) is shown in the map, the label and the chart; the chart axis grows in steps of 50 mm.
- A result of one school or place is shown in two blocks, FHI and computed runoff. The CSV keeps all columns of the answer's table.

## Street map

«خريطة الشوارع» on the assistant page shows the same cells, schools, colours and legends on OpenStreetMap, north up (`engines/sayl2d.js`, Leaflet). Only the streets come from the internet (`tile.openstreetmap.org`), so the browser tells that server which map squares it shows; S, FHI, runoff and the schools are not sent. Without internet a note appears, the layers and schools stay, and the 3D map needs no internet. The cells are placed with a cubic fit to EPSG:3857 (`web/data.py`, `_geo`), which differs from pyproj by less than 1 mm on this grid.

## Where computed runoff and high flood susceptibility meet (the last box of Dr. Shadeed's method diagram)

Dr. Shadeed's method diagram goes S and R → Q, then Q compared with FHI, then a final box where the two meet. The website shows that box without inventing anything:

- a school (or cell) is **red** when **runoff is computed in its own cell** (Q > 0, i.e. R > Ia, the onset point of the equation) **and** its **FHI class is High or Very high** (Shadeed 2019 classes);
- it is for a **first screening** (which schools to look at first) and **not a flood warning**; the pages say so in the map legend, the home step and the card of a selected school;
- both pages (on the assistant page, the legend of the combined map) also say that this combined result has not been checked against records of historical floods: «ولم يُتحقَّق من هذه النتيجة المركّبة بمقارنتها بأرصاد فيضانات تاريخية.»;
- no millimetre threshold, no level and no score is added (decision T10 still holds: the results have not been validated against historical floods);
- a school whose runoff status or FHI class is unknown is «بيانات غير كافية», not "runoff only" or "neither";
- the school card still shows the two facts separately.

Where: the home page step "حيث يجتمع الاثنان" (it opens at 50 mm if no rain amount was chosen) (after "ماذا لو أمطرت؟", same rain amounts), and the map view "الاثنان معًا" on the assistant page, for a rain scenario or tomorrow's forecast. The rule is `SaylModel.both` in `engines/model.js`; `tests/test_web.py` checks it against `point_query.cell_report` for 10 rain amounts.

With the same rain on every cell, for the 323 schools: 50 mm gives 262 schools where both meet (185 Very high, 77 High), 15 with runoff only and 27 with high susceptibility only. Because 289 of the 323 schools are in High or Very high, this view is close to "runoff at the school" in Nablus.

The view shows two separate facts together, without a combined score.

## Words

The pages follow `docs/SCIENCE_SUMMARY.md` section 3:

- **FHI** is static susceptibility: no date, does not change with the rain. It includes population density as one of its nine factors.
- **Modelled runoff** is the depth of locally generated runoff in a 100 m cell. It does not say where the water goes, whether it reaches a school, or how deep it stands.
- **Flooding (inundation)** is not modelled. The pages never say that water reaches a school, that a school is dry, or that it is safe.
- Each page says that this is a screening tool, not a flood forecast and not a warning, and that no computed runoff is not a guarantee of safety.
- Results say **«جريان سطحي محسوب»** (computed surface runoff), never «يجري الماء» (water flows), and **«قابلية مرتفعة للفيضان»** (high flood susceptibility), never «خطر مرتفع» (high hazard). The index keeps its name, «مؤشر خطر الفيضان (FHI)».
- The rain needed before runoff starts has one name on the pages, in the answers and in the tables: «الفاقد الأولي قبل بدء الجريان (Ia)». It is explained as infiltration, rain held on plants and water in small hollows, not as rain that the soil alone "absorbs" or "holds".
- The home page has no section about the checks. That the combined result was not compared with historical floods is said on the home page and in the legend of the combined map. The checks and their figures stay in the documents:
  - distances: 104,329 = 323 × 323 pairs, both directions and each school with itself (52,003 different pairs), PostGIS and QGIS with the same coordinates, no difference above one millionth of a metre (`docs/DATABASE.md`, section 9);
  - QGIS by hand: FHI classes of 562,026 cells, runoff of 563,470 cells at 80 mm, and the other values in `docs/QGIS_VALIDATION.md`;
  - PCBS: 8,221 rows = 8,165 values + 56 empty rows (kept empty, not zero); the database copy equals the imported file; only selected values were compared with the publications (`docs/DATA_DICTIONARY.md`, `results/pcbs_value_checks.csv`);
  - document store: 250 passages of 10 documents (7 published, 3 of the project): its size, not a measure of correct answers.
- The home page shows no number of automated tests (it changes with every commit).
- The soil, rock and road panel uses example values and says so.
- No sentence tells the visitor how to use the page ("drag", "click", "scroll"); one small line on the assistant's map names the mouse controls. Every button and control names what it does, for example the rain amounts "بلا مطر · 10 مم · 25 مم · 50 مم · 80 مم".
- The pages say "خلية" (cell) for a 100 m square, as the assistant's answers do.
- Every sentence speaks to the visitor: what they see and what it means for them. No project-internal or technical wording on the pages (no "the model computes", no reference to the method diagram); sources are named where a figure comes from a study.

## Tests

`tests/test_web.py` (marked `data`, needs the data package):

- the status that the page computes for uniform rain equals `point_query.cell_report`, school by school, for 10 rain amounts from 0 to 100 mm;
- `model.js`, run with Node.js, gives the same runoff as `src.runoff.scs_runoff` and the same statuses as the Python rule (both tests are skipped if Node.js is not installed);
- `/api/forecast` gives tomorrow's run with the statuses of the tools, and `no_forecast` when there is no run for tomorrow;
- the page uses the tools' wording (the map legend has its own words) and the interface's notes on missing data; the pages contain none of the banned phrases (for example "water at the school", "stays dry", «خطر مرتفع», «يجري», a test count);
- missing data is never zero: a cell without S, a school without FHI, a forecast cell without Q and a missing forecast all give «بيانات غير كافية», in `web/data.py` and in `model.js`;
- the "both" view is explained as Q > 0 with FHI High or Very high, for a first screening, not a flood warning; the side panel labels tomorrow and the scenario separately;
- both pages are Arabic and right to left, and contain no usage instructions;
- the "both" view gives the same schools as the tools' status and FHI class, in Python and in `model.js`;
- the map's rain is the rain of the answer (0, 37.5, 60 and 150 mm), and the statuses at 37.5 and 150 mm equal the tools';
- the street map's cells and schools against pyproj and against the published boundary in its original coordinates; the same colours and rules as the 3D map;
- the home page has no checks section and no menu link without a target, and the documents keep all figures of the checks;
- the pages and files load; `/api/ask` keeps the contract and rejects bad input.

There is no automatic test run (CI) in the repository; tests are run by hand with `pytest`.

## Files

| Path | What |
| --- | --- |
| `web/server.py` | Starlette server: pages, `/api/map`, `/api/forecast`, `/api/status`, `/api/ask` |
| `web/data.py` | Data for the map and the forecast, from the functions above |
| `web/static/` | Pages, scripts, styles, fonts, `data/globe.json` |
| `web/static/vendor/` | three.js, Preact with htm (MIT) and Leaflet (BSD-2-Clause); licences in `web/static/vendor/README.md` |
| `web/build_globe.py` | Rebuilds `globe.json` from Natural Earth land (public domain) and COD-AB; only needed to change the opening |

## Limits

- The 3D map needs WebGL; without it the page says so. The streets of the street map need the internet.
- The website shows only tomorrow's forecast and uniform-rain scenarios. Archived forecasts are available through the assistant, which labels them.
