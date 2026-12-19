# Setup guide: running the backend on a new machine (AUD2-F11)

Written 15 Dec 2026; brought up to date 18 Dec 2026 (draft for review). It covers the data, the document index, the 13-tool MCP server, the forecast refresh, the language model, the interface, PostGIS and the tests.

**Shortest way to a running system:** §1 → §2 → §4.2 → §6 (one refresh) → §9 → §8.2. PostGIS (§10) is optional; pgvector is an optional addition to it. This guide has not yet been tried from start to end on a clean computer.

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

## 2. Data layout and the private data handoff

Data is **not in Git**. It comes from two places:

| Part | Where it comes from | Goes to |
| --- | --- | --- |
| FHI and S rasters (`wb_fhi.tif`, `wb_S.tif`), COD-AB boundaries | the project's raw data (Zaina) | `data/raw/wb_FHI/`, `data/raw/boundaries/` |
| Schools, PCBS raw files, processed school/PCBS layers, RAG corpus and index | the handoff ZIP `school-flood-risk-data_H6-H7-H8.zip` (Basmala, private; not committed) | unzip at the project root: it creates `data/raw/...`, `data/processed/...`, `rag/corpus/`, `rag/index/` |
| Forecast archive, rain/runoff bundles, pointer | produced on the machine by the refresh (§6) | `data/external/openmeteo/`, `data/processed/rain/`, `data/processed/runoff/` |

- The ZIP contains `README_DATA.md` and `DATA_MANIFEST.csv`; check the files against the manifest after unzipping.
- `data/README.md` describes every folder.
- **Never commit** anything from the following:
  - `data/`;
  - `rag/corpus/` PDFs or `rag/index/`;
  - model caches;
  - the ZIP;
  - course PDFs;
  - generated scheduling XML.

  `.gitignore` already excludes them.

**Missing data behaviour:** tools whose data is absent answer with the structured error `data_unavailable` (a project-relative path, never a home path). They never answer "no flood". Tests that need missing rasters are skipped with the reason "data missing" (marker `data`).

## 3. Derived layers (only when rebuilding from raw data)

The handoff ZIP already contains the processed outputs. Rebuild only if the raw inputs changed:

```
.venv\Scripts\python scripts\make_fhi_class_raster.py        # FHI classes 1-5 for QGIS (breaks 3.77/4.63/5.13/5.65)
.venv\Scripts\python scripts\download_pcbs_hub.py            # PCBS hub layers (internet)
.venv\Scripts\python scripts\import_pcbs.py                  # PCBS indicators + geography crosswalk
.venv\Scripts\python scripts\build_gazetteer.py              # local gazetteer for search_places
```

PCBS geography is used as published (no redefinition). The PCBS import and the gazetteer are Basmala's and Zaina's respectively; see `docs/DATA_SOURCES.md`.

**PCBS (Basmala).** `import_pcbs.py` reads the PCBS schools table (Excel, in the handoff ZIP: `data/raw/pcbs/pcbs_schools_2011-2024.xlsx`) and the three PCBS hub layers (`data/raw/pcbs/hub/`, downloaded by `download_pcbs_hub.py`) and writes `data/processed/pcbs/`: `pcbs_indicators.csv` (8 indicators, 8,221 values, 56 of them empty = not published), `crosswalk_geography.csv`, `localities_pcbs.gpkg`, `localities_pcbs_gazetteer.csv`, `school_locality_nablus.csv`, `moe_localities_westbank.csv` (six files). It needs `openpyxl` (in `requirements.txt`). Checks: `pytest tests\test_pcbs.py`, and `results/pcbs_value_checks.csv` (the 67 Nablus localities add up to the PCBS governorate total). Values are kept exactly as published, only at the levels PCBS publishes them; the column meanings, Jerusalem J1 and the NBL-1071 decision are in `docs/DATA_DICTIONARY.md`. In PostGIS the two indicator tables are filled with `load_postgis.py --pcbs --rebuild` (`docs/DATABASE.md`).

## 4. RAG corpus, index and the embedding model

1. **Corpus and index.** They come with the handoff ZIP; since 17 Dec the corpus has 10 documents (253 passages). The three documents added on 17 Dec (UNISDR 2009 terminology in English and Arabic, NRCS NEH 630 Ch. 10) and the current index are in `rag_index_2026-12-17_253.zip` (Basmala), with `RAG_INDEX_MANIFEST.csv` (SHA-256 of every file): unzip it at the project root over the older index. To rebuild them instead (Basmala's procedure; thresholds unchanged):

   ```
   .venv\Scripts\python scripts\download_rag_corpus.py     # downloads only the PDFs that are missing
   .venv\Scripts\python scripts\build_rag_index.py         # about 4 minutes on a laptop
   ```

   Rebuild whenever `docs/METHODOLOGY.md`, `docs/TEAM_DECISIONS_2026-12-11.md`, `docs/DATA_SOURCES.md` or a PDF changes: the search then warns `documents_index_outdated` until it is rebuilt. If the documents are also in PostgreSQL (§10), run `scripts\load_rag_pgvector.py --rebuild` after it.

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

5. **Checking the search (Basmala).** `pytest tests\test_rag.py` runs the development benchmark (10 questions, 6 Arabic; at least 8 must find the expected page in the top 3; 9 / 10 since 17 Dec) and 4 off-topic questions. The held-out evaluation and the model comparison: `scripts\compare_embeddings.py` with `rag\eval\heldout_v1.json` (65 questions), results and reasons in `docs/EMBEDDING_COMPARISON.md`. The e5 files it can compare with (about 1.4 GB) are downloaded only when asked, into `data\external\e5_cache`.

## 5. MCP server

```
.venv\Scripts\python -m mcp_server.server        # stdio transport, 13 read-only tools
```

**Client contract (required for any MCP client, including the future agent):** pass `env=src.model_cache.client_env()` to the stdio client. This forwards `SFR_MODEL_CACHE` = the folder resolved by the client process, plus `HF_HUB_OFFLINE=1`.

The MCP stdio client gives the server only a reduced environment. A server started without the forwarded folder falls back to *its own* platform default. That default may be different or empty for another account, a sandbox or a service, which is exactly what the independent audit observed.

For an interactive check, use the MCP Inspector (`npx @modelcontextprotocol/inspector .venv\Scripts\python -m mcp_server.server`). Set `SFR_MODEL_CACHE` in its environment panel.

## 6. Forecast refresh

```
.venv\Scripts\python scripts\refresh_forecast.py               # needs internet (Open-Meteo, ECMWF IFS)
```

- **Behaviour.** It publishes tomorrow's (Asia/Hebron) forecast bundle transactionally, or reports why not. Exit codes are listed in the script header.
- **Damaged bundles.** They are repaired from the archived download or quarantined, and never served (see `docs/FORECAST_REFRESH.md`).
- **Offline.** The refresh reports `kept_existing` or `no_forecast_available`. An archived run is never presented as tomorrow's forecast.

**Scheduling (optional).** `scripts\scheduling\install_refresh_task.ps1` without arguments only prints the task; with `-Install` it registers an hourly refresh for the current user, without administrator rights. It is installed on Zaina's computer since 17 Dec 2026. It runs only while the user is logged on and never wakes the computer; a missed run starts after the next log-on. On a computer without it, run the refresh by hand before a demonstration.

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

## 8. Interface and acceptance test

- **8.1 AI agent:** see section 9.
- **8.2 Interface (Basmala, 16 Dec; H9 final, `docs/INTERFACE_CONTRACT.md`):** with the data of §2 and the RAG model of §4 in place, and the gazetteer built (§3):

  ```powershell
  .venv\Scripts\python -m streamlit run app\streamlit_app.py --server.address 127.0.0.1
  ```

  It opens in the browser (`http://localhost:8501`). The sidebar offers two assistants: **the real one** (Step 9.1, `assistant/agent.py`, Qwen3.5-4B on Ollama, §9; the default) and the **test assistant** (`app/mock_agent.py`: fixed rules, no language model, the 13 MCP tools called in-process; every answer says so). If Ollama is not running, the real assistant answers with an error that says so; switch to the test assistant to check the interface. Search in the documents uses the same model cache as the server (`SFR_MODEL_CACHE` or the platform default). The interface reads no forecast or screening file: without a published forecast for tomorrow it says so and offers a scenario. With `SFR_VECTOR_BACKEND=postgis` (`docs/DATABASE.md` §5) the line under "خطوات التحليل" says whether PostGIS or the files selected the schools. Tests: `tests/test_app.py` (25, including the app run headless with the test assistant); every answer of the real assistant is checked with the same `validate_response` in `tests/test_assistant_agent.py`.
- **8.3 Acceptance testing:** the Arabic acceptance questions and how to run them. *(Not run yet: after the freeze.)*
- **8.4 Scheduling:** see §6.

## 9. Local language model (Ollama) and the assistant

Ollama is the required runtime (professor's oral requirement, 16 Dec 2026). Everything runs on this computer.

1. **Install** (no administrator rights needed): `winget install --id Ollama.Ollama -e`. Tested version: 0.40.22.
2. **Switch off the cloud functions:** create `%USERPROFILE%\.ollama\server.json` with `{"disable_ollama_cloud": true}` and restart Ollama. The server log must say `Ollama cloud disabled: true`.
3. **Download the model:** `ollama pull qwen3.5:4b` (3.3 GB). Weights are stored in `%USERPROFILE%\.ollama\models`, outside OneDrive and Git. Never commit them.
4. **Check:** `ollama list` shows the model; `ollama ps` shows how much of it runs on the GPU.
5. **Start:** nothing to start by hand. Ollama runs in the background and the assistant starts the MCP server itself with `client_env()`.

| Variable | Default | Meaning |
| --- | --- | --- |
| `SFR_LLM_MODEL` | `qwen3.5:4b` | any installed local model with tool support |
| `SFR_LLM_HOST` | `http://127.0.0.1:11434` | must be this computer |
| `SFR_LLM_NUM_CTX` | `12288` | context; the tool list and instructions need about 6,500 tokens |
| `SFR_LLM_NUM_GPU` | `99` | layers on the GPU; `auto` = Ollama decides; on a GPU memory error the assistant switches to `auto` by itself |
| `SFR_LLM_TIMEOUT_S` | `300` | time limit of one model request |

**Memory.** With qwen3.5:4b, the 4 GB graphics card is full and about 1 GB of 14 GB RAM stays free. Close other heavy programs before a demonstration. Keep the computer awake: a sleeping computer stops the answer.

## 10. PostGIS database (optional, recommended for the demonstration)

Three steps, described in `docs/DATABASE.md` section 5. Without it the tools use the local files.

**Documents in pgvector (optional, Basmala):** after the three steps, install pgvector 1.0.0 once. Either build it (`scripts\windows\build_pgvector.bat`, run as administrator, needs Visual Studio's C++ tools) or copy the 45 files of a build that was already checked (`docs/PGVECTOR_INSTALL_PROCEDURE.md`, section 0; done this way on Zaina's laptop on 18 December, about 10 minutes). Then run `CREATE EXTENSION vector;` as `postgres` in pgAdmin, then `scripts\load_rag_pgvector.py` and `scripts\load_rag_pgvector.py --check`. Switch the document search with `$env:SFR_RAG_BACKEND = "pgvector"`. Details: `docs/PGVECTOR_PLAN.md` §5.
