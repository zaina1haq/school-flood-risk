# Sayl · سَيل: flood screening for Nablus schools

*Sayl* is Arabic for a flash flood. The name is not a claim about the model: no flood is simulated.

Sayl is an Arabic website and chat assistant that helps planners see **which of the 323 schools of Nablus Governorate to look at first** when heavy rain is expected. It is a course project of An-Najah National University (December 2026).

It shows two things side by side and never mixes them into one score:

- **Static susceptibility:** the Flood Hazard Index (FHI) of Shadeed (2019) at the school.
- **Tomorrow's modelled runoff:** calculated from the ECMWF IFS rain forecast with the SCS curve number equation.

> This is a screening tool. It is not a flood forecast and not a warning. Zero modelled runoff is not a guarantee of safety. It does not say whether water reaches a school or whether a school should close.

## Demo video

A 4 min 54 s screen recording of the final website and assistant: the home page, the guided map tour, a rain scenario, tomorrow's forecast, the FHI layer, a school card and assistant answers with tables and cited sources.

**[Download the demo video (sayl-demo.mp4, 528 MB, MP4)](https://github.com/zaina1haq/school-flood-risk/releases/download/v1.0/sayl-demo.mp4)**, published as an asset of the [v1.0 release](https://github.com/zaina1haq/school-flood-risk/releases/tag/v1.0). The file is larger than GitHub allows inside a repository, so it is not in the repository itself.

## Method in short

| Part | Method |
| --- | --- |
| Grid | 100 m cells in Palestine 1923 / Palestine Grid (EPSG:28191), the grid of the FHI and S rasters |
| Susceptibility | FHI of Shadeed (2019) in five classes by Jenks natural breaks, the classification method published in that paper; the paper does not publish the numerical breaks, so the breaks 3.77 / 4.63 / 5.13 / 5.65 were calculated from the supplied raster |
| Rain | ECMWF IFS HRES 9 km through Open-Meteo: total for tomorrow's local day (Asia/Hebron), one pinned model run, renewed by a scheduled refresh (hourly when the scheduled task is installed) |
| Runoff | SCS curve number equation for each cell, with the potential maximum retention S provided by Dr. Sameer Shadeed and Ia = 0.2 S |
| Schools | Ministry of Education / UNICEF 2015 school points; for each school the value in its cell (I1) and the runoff share within 250 m and 500 m (I2) |
| Statistics | PCBS values only at the geography and period PCBS publishes them for |

Runoff depth is not flood depth, a scenario is not a forecast, an archived forecast is not tomorrow's, and missing data are never counted as zero. `docs/SCIENCE_SUMMARY.md` gives a two-page summary; `docs/METHODOLOGY.md` gives the full method and its limits; `docs/SCIENTIFIC_DECISIONS.md` gives the decisions and their evidence.

## System

| Component | What it does |
| --- | --- |
| Website (`web/`) | Home page with a 3D map and an assistant page, in Arabic; the main interface |
| Streamlit interface (`app/`) | Chat, map, table, sources and limits; a second interface to the same assistant |
| Assistant (`assistant/`) | One agent with a local language model, Qwen3.5-4B on Ollama; tables, maps and sources come from the tools, and the numbers in the model's sentences are checked against tool results (sentences that fail are removed) |
| MCP server (`mcp_server/`) | 13 read-only tools: places, points, areas, schools, scenarios, forecasts, PCBS statistics, layers, documents |
| Database (`db/`) | PostgreSQL 17 with PostGIS for school selection and PCBS values, and pgvector for the document vectors; read-only role for the tools; the local files are the named fallback |
| Document search (`rag/`, `src/rag.py`) | 10 documents, 250 passages, multilingual MiniLM embeddings with BM25; every passage is cited with document and page or section |
| Forecast refresh (`src/refresh.py`) | Downloads tomorrow's forecast (hourly as a scheduled task), computes runoff and the school table, and publishes them only when complete |

`docs/SYSTEM_ARCHITECTURE.md` has the diagrams.

## Requirements

- Windows 10 or 11 with PowerShell; a graphics card with 4 GB is enough for the language model.
- Python 3.13 with the packages of `requirements.txt` in `.venv`.
- PostgreSQL 17 with PostGIS 3.5 and pgvector 1.0 (optional: without them the tools read the local files).
- Ollama with the model `qwen3.5:4b` (3.3 GB).
- The data package **`Sayl_data_package.zip`** (66 MB). The data package is distributed separately from the source code. It contains the FHI and S rasters, which Dr. Sameer Shadeed provided to the team for this course project, and the other input data, whose public sources and licences are listed in `docs/DATA_SOURCES.md`. It also holds the archived forecasts used by the tests, and the maps, figures, school tables and notebook outputs calculated from the FHI and S rasters, which are left out of the public repository. Install it as described in `docs/SETUP_GUIDE.md` §2: unzip it into the project folder, download three documents, build the document index and run `.venv\Scripts\python check_data_package.py`. `data/README.md` shows where each file goes.

`docs/SETUP_GUIDE.md` describes the installation step by step: environment, data, document index, database, language model and scheduled forecast refresh.

## Start

Run every command from the project folder in Windows PowerShell.

**1. Check that PostgreSQL and Ollama are running** (both start with Windows):

```powershell
& "C:\Program Files\PostgreSQL\17\bin\pg_isready.exe" -h localhost -p 5432   # "accepting connections"
ollama list                                                                   # lists qwen3.5:4b
```

**2. Start the website** (keep this window open):

```powershell
$env:SFR_VECTOR_BACKEND = "postgis"
$env:SFR_PCBS_BACKEND = "postgres"
$env:SFR_RAG_BACKEND = "pgvector"
.venv\Scripts\python -m web.server
```

Open `http://127.0.0.1:8600` (home page) or `http://127.0.0.1:8600/app` (assistant). Without the three settings the tools read the local files instead of PostgreSQL. `docs/WEBSITE.md` describes the pages.

**3. Streamlit interface** (optional), in a second window with the same three settings:

```powershell
.venv\Scripts\python -m streamlit run app\streamlit_app.py --server.address 127.0.0.1
```

The address `127.0.0.1` keeps both interfaces on this computer. Do not open them to the internet: the map data include the S values and FHI classes, which are not public. Both interfaces also offer a test assistant without a language model; its answers are labelled.

**Tests:** `.venv\Scripts\python -m pytest -q` (1,920 tests). Run them with the data package installed. Without it, 676 tests that need data are skipped, but 47 others fail, because they read data files that are not there.

## Evaluation and disclosures

The assistant was evaluated by the team during development: with an acceptance set of 29 scored questions and with blind questions written by the team. The acceptance and blind questions, answer keys, scores and evaluation reports are kept in the team's private development repository and are not part of this publication.

- The scores were proposed with AI assistance during development, not by an independent grader; the team confirmed or changed them.
- The acceptance set was visible to the developers, so it is an open acceptance set, not a blind test.
- 28 earlier confidential questions were exposed by accident during development; they were not used as a blind set.
- The blind sets were separate sets of questions; their results are not added together.

The automated tests (`tests/`) check the calculations, the tools, the data, the assistant's safeguards and the interfaces. They do not measure the quality of the assistant's answers to new questions.

### Evaluated version and published version

This repository is a cleaned publication of the final system. Internal records (meeting notes, reviews, plans, evaluation reports and experiment reports) were removed from the documentation, and the scientific documentation was consolidated. The maps, figures, school and cell tables and notebook outputs calculated from the FHI and S rasters are in the data package, not in the repository. Calculations, tool definitions and the language-model instructions are those of the evaluated system; the files are not byte-identical to the evaluated versions (commits `1e4c0be`, `4551121` and `cfa0386`), which are kept with their full history in the team's private development repository.

## Documentation

| Question | File |
| --- | --- |
| How do I install it? | `docs/SETUP_GUIDE.md` |
| How is it built? | `docs/SYSTEM_ARCHITECTURE.md` (diagrams), `docs/AGENT_ARCHITECTURE.md` (assistant), `docs/DATABASE.md` (database) |
| What is the method, and what are its limits? | `docs/SCIENCE_SUMMARY.md`, `docs/METHODOLOGY.md` |
| Which scientific decisions were made, and why? | `docs/SCIENTIFIC_DECISIONS.md` |
| Where do the data come from, and how were they prepared? | `docs/DATA_SOURCES.md`, `docs/DATA_DICTIONARY.md` |
| How were the calculations checked? | `docs/QGIS_VALIDATION.md`, `docs/DATABASE.md` (sections 8 and 9) |
| How do the tools work? | `docs/MCP_TOOLS.md`, `docs/INTERFACE_CONTRACT.md` |
| How is the forecast renewed? | `docs/FORECAST_REFRESH.md` |
| How does the website work? | `docs/WEBSITE.md` |

## Repository structure

| Folder | Contents |
| --- | --- |
| `src/` | Grid, rainfall, runoff (SCS-CN), school screening, database and document search |
| `mcp_server/` | The 13 read-only MCP tools |
| `assistant/` | The assistant (Qwen3.5-4B through Ollama) |
| `web/` | The website |
| `app/` | The Streamlit interface |
| `db/` | PostgreSQL, PostGIS and pgvector schemas |
| `scripts/` | Downloads, database loading, forecast refresh, document index |
| `tests/` | Functional tests and their fixtures |
| `results/` | Check tables of the data preparation and the calculations; school and cell tables with FHI or S values are in the data package |
| `docs/` | Documentation |
| `notebooks/`, `maps/` | Analysis notebooks (without their outputs) and maps; the notebook outputs and the maps calculated from the FHI and S rasters are in the data package |
| `catalogue/`, `rag/`, `data/` | Layer catalogue, document list and retrieval test set, data layout |

## Authors

- **Zaina** ([@zaina1haq](https://github.com/zaina1haq))
- **Basmala** ([@Baasmaala](https://github.com/Baasmaala))

Both students developed the project together.

## Project Supervisor

**Dr. Ihab Hijazi**  
An-Najah National University

## Credits

FHI: Shadeed (2019), An-Najah National University. Potential maximum retention S: provided by Dr. Sameer Shadeed, based on the SCS-CN work of Shadeed & Almasri (2010). Rain: ECMWF IFS through Open-Meteo (CC BY 4.0). Schools: Ministry of Education / UNICEF 2015 (HDX). Statistics and localities: Palestinian Central Bureau of Statistics. Boundaries: OCHA COD-AB. Place names: GeoNames (CC BY 4.0). Background map: © OpenStreetMap contributors.
