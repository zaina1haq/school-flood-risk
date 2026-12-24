# Setup guide: running the backend on a new machine

It covers the data, the document index, the 13-tool MCP server, the forecast refresh, the language model, the interface, PostGIS and the tests.

**Shortest way to a running system:** §1 → §2 → §4.2 → §6 (one refresh) → §9 → §8.2. PostGIS (§10) is optional; pgvector is an optional addition to it.

All commands run from the project folder. Windows commands are shown; on Linux/macOS use `.venv/bin/python` instead of `.venv\Scripts\python`.

## 1. Python and the virtual environment

- Python **3.13** (tested with 3.13.1 on Windows 11).
- Create the environment and install the pinned dependencies:

```
python -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
```

`requirements.txt` pins every package, including `mcp==2.3.0`, `fastembed==0.9.1`, `platformdirs==4.14.9`, `openpyxl==3.1.5` and the GIS stack (rasterio, geopandas, pyproj). Do not upgrade packages individually: the tests are calibrated on these versions.

## 2. Data layout and the data package

Data is **not in Git**. It comes from two places:

| Part | Where it comes from | Goes to |
| --- | --- | --- |
| Rasters, boundaries, schools, PCBS, GeoNames, place-name list, derived layers, four documents, one current and three archived forecasts, and the maps, figures, school tables and notebook outputs left out of the public repository | the package `Sayl_data_package.zip`, distributed separately from the source code; it contains the FHI and S rasters of Dr. Sameer Shadeed, which are shared only with his permission | unzip at the project root: every file lands in its final place |
| Three documents (Shadeed 2019, Shadeed 2023, GADRRRES 2022) | downloaded from their publishers by `scripts\download_rag_corpus.py`; not redistributed | `rag/corpus/` |
| Document index (it contains the text of the documents) | built on the machine by `scripts\build_rag_index.py` (§4) | `rag/index/` |
| Newer forecasts | produced on the machine by the refresh (§6) | `data/external/openmeteo/`, `data/processed/rain/`, `data/processed/runoff/` |

- After unzipping, download the three documents and build the index (§4), then run `python check_data_package.py`: it compares every file with the SHA-256 in `DATA_MANIFEST.csv`, including the downloaded documents and the text of the index. `README_DATA.md` in the package lists the contents, the sources, their licences and the limits on sharing.
- The packaged forecast is for 20 December 2026. On any other day, run the refresh (§6).
- `data/README.md` describes every folder.
- **Never commit** anything from the following:
  - `data/`;
  - `rag/corpus/` PDFs or `rag/index/`;
  - model caches;
  - the ZIP;
  - course PDFs;
  - generated scheduling XML;
  - the maps, figures, school tables and notebook outputs restored from the package (listed in `.gitignore`).

  `.gitignore` already excludes them.

**Missing data behaviour:** tools whose data is absent answer with the structured error `data_unavailable` (a project-relative path, never a home path). They never answer "no flood". Most tests that need missing rasters are skipped with the reason "data missing" (marker `data`); 47 tests fail without the data package instead of being skipped, so run the test suite with the package installed.

## 3. Derived layers (only when rebuilding from raw data)

The data package already contains the processed outputs. Rebuild only if the raw inputs changed:

```
.venv\Scripts\python scripts\make_fhi_class_raster.py        # FHI classes 1-5 for QGIS (breaks 3.77/4.63/5.13/5.65)
.venv\Scripts\python scripts\download_pcbs_hub.py            # PCBS hub layers (internet)
.venv\Scripts\python scripts\import_pcbs.py                  # PCBS indicators + geography crosswalk
.venv\Scripts\python scripts\build_gazetteer.py              # local gazetteer for search_places
```

PCBS geography is used as published (no redefinition); see `docs/DATA_SOURCES.md`.

**PCBS.** `import_pcbs.py` reads the PCBS schools table (Excel, in the data package: `data/raw/pcbs/pcbs_schools_2011-2024.xlsx`) and the three PCBS hub layers (`data/raw/pcbs/hub/`, downloaded by `download_pcbs_hub.py`) and writes `data/processed/pcbs/`: `pcbs_indicators.csv` (8 indicators, 8,221 values, 56 of them empty = not published), `crosswalk_geography.csv`, `localities_pcbs.gpkg`, `localities_pcbs_gazetteer.csv`, `school_locality_nablus.csv`, `moe_localities_westbank.csv` (six files). It needs `openpyxl` (in `requirements.txt`). Checks: `pytest tests\test_pcbs.py`, and `results/pcbs_value_checks.csv` (the 67 Nablus localities add up to the PCBS governorate total). Values are kept exactly as published, only at the levels PCBS publishes them; the column meanings, Jerusalem J1 and the NBL-1071 decision are in `docs/DATA_DICTIONARY.md`. In PostGIS the two indicator tables are filled with `load_postgis.py --pcbs --rebuild` (`docs/DATABASE.md`).

## 4. RAG corpus, index and the embedding model

1. **Corpus and index.** Four PDFs come with the data package (§2). The other three are downloaded from their publishers, and the index (10 documents, 250 passages) is built on the machine:

   ```
   .venv\Scripts\python scripts\download_rag_corpus.py     # downloads only the PDFs that are missing
   .venv\Scripts\python scripts\build_rag_index.py         # about 4 minutes on a laptop
   ```

   Rebuild whenever `docs/METHODOLOGY.md`, `docs/SCIENTIFIC_DECISIONS.md`, `docs/DATA_SOURCES.md` or a PDF changes: the search then warns `documents_index_outdated` until it is rebuilt. If the documents are also in PostgreSQL (§10), run `scripts\load_rag_pgvector.py --rebuild` after it.

2. **Embedding model (once per machine, internet needed once):**

   ```
   .venv\Scripts\python scripts\provision_rag_model.py           # downloads if missing, then checks offline
   .venv\Scripts\python scripts\provision_rag_model.py --check   # offline check only; exit 0 = OK
   ```

3. **Where the model lives (`src/model_cache.py`).** The first match wins:
   1. `SFR_MODEL_CACHE`;
   2. `FASTEMBED_CACHE_PATH`;
   3. the platform user cache folder (`%LOCALAPPDATA%\fastembed_cache` on Windows).

   To use one shared folder, set `SFR_MODEL_CACHE` permanently for the user before provisioning.

4. **Offline operation.** Document search never downloads during a request (`local_files_only`). A missing model gives `data_unavailable` with the provisioning hint; the other 12 tools are unaffected.

5. **Checking the search.** `pytest tests\test_rag.py` runs a functional retrieval check (10 fixed questions, 6 Arabic; at least 8 must find the expected page in the top 3) and 4 off-topic questions that must return no passage.

## 5. MCP server

```
.venv\Scripts\python -m mcp_server.server        # stdio transport, 13 read-only tools
```

**Client contract (required for any MCP client, including the assistant):** pass `env=src.model_cache.client_env()` to the stdio client. This forwards `SFR_MODEL_CACHE` = the folder resolved by the client process, plus `HF_HUB_OFFLINE=1`.

The MCP stdio client gives the server only a reduced environment. A server started without the forwarded folder falls back to *its own* platform default. That default may be different or empty for another account, a sandbox or a service.

For an interactive check, use the MCP Inspector (`npx @modelcontextprotocol/inspector .venv\Scripts\python -m mcp_server.server`). Set `SFR_MODEL_CACHE` in its environment panel.

## 6. Forecast refresh

```
.venv\Scripts\python scripts\refresh_forecast.py               # needs internet (Open-Meteo, ECMWF IFS)
```

- **Behaviour.** It publishes tomorrow's (Asia/Hebron) forecast bundle transactionally, or reports why not. Exit codes are listed in the script header.
- **Damaged bundles.** They are repaired from the archived download or quarantined, and never served (see `docs/FORECAST_REFRESH.md`).
- **Offline.** The refresh reports `kept_existing` or `no_forecast_available`. An archived run is never presented as tomorrow's forecast.

**Scheduling (optional).** `scripts\scheduling\install_refresh_task.ps1` without arguments only prints the task; with `-Install` it registers an hourly refresh for the current user, without administrator rights. It runs only while the user is logged on and never wakes the computer; a missed run starts after the next log-on. On a computer without it, run the refresh by hand before use.

## 7. Regression tests

```
.venv\Scripts\python -m pytest -q
```

**Prerequisites for a full pass:**
- the private data of §2;
- the RAG index;
- the embedding model provisioned in the folder this process resolves (§4).

Without the model, the in-process RAG tests fail. This is deliberate: retrieval cannot be verified without the model.

**Deployment-only check:** the test marked `deployment` checks that a client forwarding *nothing* still works. It runs only when the model is at the platform default of the account running the tests. Otherwise it is skipped with an explicit "DEPLOYMENT PREREQUISITE ABSENT" reason, which must be reported. It is not part of the client contract.

Results are environment-dependent. Report them as collected / passed / failed / skipped / warnings, together with the environment.

## 8. Interfaces

- **8.1 AI agent:** see section 9.
- **8.2 Streamlit interface (interface contract: `docs/INTERFACE_CONTRACT.md`):** with the data of §2 and the RAG model of §4 in place, and the gazetteer built (§3):

  ```powershell
  .venv\Scripts\python -m streamlit run app\streamlit_app.py --server.address 127.0.0.1
  ```

  It opens in the browser (`http://localhost:8501`). The sidebar offers two assistants: **the real one** (`assistant/agent.py`, Qwen3.5-4B on Ollama, §9; the default) and the **test assistant** (`app/mock_agent.py`: fixed rules, no language model, the 13 MCP tools called in-process; every answer says so). If Ollama is not running, the real assistant answers with an error that says so; switch to the test assistant to check the interface. Search in the documents uses the same model cache as the server (`SFR_MODEL_CACHE` or the platform default). The interface reads no forecast or screening file: without a published forecast for tomorrow it says so and offers a scenario. With `SFR_VECTOR_BACKEND=postgis` (`docs/DATABASE.md` §5) the line under "خطوات التحليل" says whether PostGIS or the files selected the schools. Tests: `tests/test_app.py` (25, including the app run headless with the test assistant); every answer of the real assistant is checked with the same `validate_response` in `tests/test_assistant_agent.py`.
- **Website:** `.venv\Scripts\python -m web.server`, then open `http://127.0.0.1:8600`. It uses the same assistant, tools and data (`docs/WEBSITE.md`). Tests: `tests/test_web.py`.
- **8.3 Scheduling:** see §6.

## 9. Local language model (Ollama) and the assistant

Ollama is the required runtime: the language model runs locally and no cloud model is used. Everything runs on this computer.

1. **Install** (no administrator rights needed): `winget install --id Ollama.Ollama -e`. Tested version: 0.40.22.
2. **Switch off the cloud functions:** create `%USERPROFILE%\.ollama\server.json` with `{"disable_ollama_cloud": true}` and restart Ollama. The server log must say `Ollama cloud disabled: true`.
3. **Download the model:** `ollama pull qwen3.5:4b` (3.3 GB). Weights are stored in `%USERPROFILE%\.ollama\models`, outside the project folder and Git. Never commit them.
4. **Check:** `ollama list` shows the model; `ollama ps` shows how much of it runs on the GPU.
5. **Start:** nothing to start by hand. Ollama runs in the background and the assistant starts the MCP server itself with `client_env()`.

| Variable | Default | Meaning |
| --- | --- | --- |
| `SFR_LLM_MODEL` | `qwen3.5:4b` | any installed local model with tool support |
| `SFR_LLM_HOST` | `http://127.0.0.1:11434` | must be this computer |
| `SFR_LLM_NUM_CTX` | `12288` | context; the tool list and instructions need about 6,500 tokens |
| `SFR_LLM_NUM_GPU` | `99` | layers on the GPU; `auto` = Ollama decides; on a GPU memory error the assistant switches to `auto` by itself |
| `SFR_LLM_TIMEOUT_S` | `300` | time limit of one model request |

**Memory.** With qwen3.5:4b, the 4 GB graphics card is full and about 1 GB of 14 GB RAM stays free. Close other heavy programs while using the assistant. Keep the computer awake: a sleeping computer stops the answer.

## 10. PostGIS database (optional)

Three steps, described in `docs/DATABASE.md` section 5. Without it the tools use the local files.

**Documents in pgvector (optional):** after the three steps, install pgvector 1.0.0 once, switch it on with `CREATE EXTENSION vector;` as `postgres`, then run `scripts\load_rag_pgvector.py` and `scripts\load_rag_pgvector.py --check`, and switch the document search with `$env:SFR_RAG_BACKEND = "pgvector"`. Step by step: `docs/DATABASE.md`, section 5, "Documents in pgvector".
