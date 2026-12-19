# The Sayl website (`web/`)

**State:** on Basmala's branch, not merged. It is **outside the freeze** (`docs/FREEZE_2026-12-18.md`): it changes no file in `app`, `assistant`, `mcp_server`, `src`, `db`, `catalogue`, `scripts`, `benchmark/run.py` or `requirements.txt`, so `evaluation/freeze.py check` is not affected. Streamlit stays the interface for the demonstration and the evaluation.

Two pages, both in Arabic and right to left, like the assistant:

- `/`: an introduction for people who are not experts: the Earth zooming in to Nablus, a 3D map of the governorate with the 323 schools, a choice of rain amounts, tomorrow's forecast, an illustration of how ground holds rain, and how the method works.
- `/app`: the assistant, with chat, 3D map, school card and a "what if it rains" slider. It calls the **same** assistant as Streamlit (the real one, or the labelled test assistant) and keeps the response contract (`app/contract.py`).

## Run it

After the setup in `docs/SETUP_GUIDE.md`:

```powershell
.venv\Scripts\python -m web.server
```

Then open `http://127.0.0.1:8600`. The address keeps the website on this computer. `SAYL_WEB_HOST` and `SAYL_WEB_PORT` change it. No new package is needed: Starlette and uvicorn are already installed with `mcp`.

## It calculates nothing of its own

| On the page | Comes from |
| --- | --- |
| Map cells, S, FHI class | `mcp_server.data.static_grids()`, cells inside the Nablus governorate polygon (COD-AB) |
| Tomorrow's forecast: rain, runoff, status of each school | `mcp_server.data.rain_context("forecast")` and `point_query.cell_report`, the same calls as the tools. Tomorrow only; if there is none, the page says so and shows no older run in its place |
| Status names and FHI class names (English and Arabic) | `point_query.STATUS_SHORT` and `point_query.FHI_CLASS_TEXT` |
| "Make it rain" and the slider (same rain on every cell) | `web/static/js/engines/model.js`: the equation of `src/runoff.py` and the status rules of `src/screening.py`, with Ia = `config.IA_RATIO` × S sent by the server |
| Assistant answers | `/api/ask`: the real assistant or `app.mock_agent`, then `app.contract.normalize_response` and `validate_response` |

The forecast is renewed by the hourly scheduled task (`docs/SETUP_GUIDE.md`, where it is installed); the website reads what that task has published. Reload the page to see a new run.

## Where runoff and high hazard meet (the last box of Dr. Shadeed's sketch)

The sketch from the meeting went S and R → Q, then Q compared with FHI, then a final box where the two meet. The website shows that box without inventing anything:

- a school (or cell) is marked when **runoff is computed in its own cell** (Q > 0, i.e. R > Ia, the onset point of the equation) **and** its **FHI class is High or Very high** (Shadeed 2019 classes);
- no millimetre threshold, no level and no score is added, and it is never called a warning (decision T10 still holds: there are no flood records to validate one);
- the school card still shows the two facts separately.

Where: the home page step "حيث يجتمع الاثنان" (it opens at 50 mm if no rain amount was chosen) (after "ماذا لو أمطرت؟", same rain amounts), and the map view "الاثنان معًا" on the assistant page, for a rain scenario or tomorrow's forecast. The rule is `SaylModel.both` in `engines/model.js`; `tests/test_web.py` checks it against `point_query.cell_report` for 10 rain amounts.

With the same rain on every cell, for the 323 schools: 50 mm gives 262 schools where both meet (185 Very high, 77 High), 15 with runoff only and 27 with high hazard only. Because 289 of the 323 schools are in High or Very high, this view is close to "runoff at the school" in Nablus.

**Needs Zaina's agreement before it is merged**, because it shows the two indicators together in one view.

## Words

The pages follow `docs/SCIENCE_SUMMARY.md` section 3:

- **FHI** is static susceptibility: no date, does not change with the rain. It includes population density as one of its nine factors.
- **Modelled runoff** is the depth of locally generated runoff in a 100 m cell. It does not say where the water goes, whether it reaches a school, or how deep it stands.
- **Flooding (inundation)** is not modelled. The pages never say that water reaches a school, that a school is dry, or that it is safe.
- Each page says that this is a screening tool, not a flood forecast and not a warning, and that no computed runoff is not a guarantee of safety.
- The soil, rock and road panel uses example values and says so.
- No sentence tells the visitor how to use the page ("drag", "click", "scroll"). Every button and control names what it does, for example the rain amounts "بلا مطر · 10 مم · 25 مم · 50 مم · 80 مم".
- The pages say "خلية" (cell) for a 100 m square, as the assistant's answers do.
- Every sentence speaks to the visitor: what they see and what it means for them. No project-internal or technical wording on the pages (no "the model computes", no Ia, no tool or program names, no reference to the professors' diagram); sources are named where a figure comes from a study.

## Tests

`tests/test_web.py` (marked `data`, needs the data package):

- the status that the page computes for uniform rain equals `point_query.cell_report`, school by school, for 10 rain amounts from 0 to 100 mm;
- `model.js`, run with Node.js, gives the same runoff as `src.runoff.scs_runoff` and the same statuses as the Python rule (both tests are skipped if Node.js is not installed);
- `/api/forecast` gives tomorrow's run with the statuses of the tools, and `no_forecast` when there is no run for tomorrow;
- the page uses the tools' wording; the pages contain none of the banned phrases (for example "water at the school", "stays dry", "every morning");
- both pages are Arabic and right to left, and contain no usage instructions;
- the "both" view gives the same schools as the tools' status and FHI class, in Python and in `model.js`;
- the pages and files load; `/api/ask` keeps the contract and rejects bad input.

There is no automatic test run (CI) in the repository; tests are run by hand with `pytest`.

## Files

| Path | What |
| --- | --- |
| `web/server.py` | Starlette server: pages, `/api/map`, `/api/forecast`, `/api/status`, `/api/ask` |
| `web/data.py` | Data for the map and the forecast, from the functions above |
| `web/static/` | Pages, scripts, styles, fonts, `data/globe.json` |
| `web/static/vendor/` | three.js and Preact with htm (MIT); licences in `web/static/vendor/README.md` |
| `web/build_globe.py` | Rebuilds `globe.json` from Natural Earth land (public domain) and COD-AB; only needed to change the opening |

## Limits

- The 3D map needs WebGL; without it the page says so.
- The website shows only tomorrow's forecast and uniform-rain scenarios. Archived forecasts are available through the assistant, which labels them.
