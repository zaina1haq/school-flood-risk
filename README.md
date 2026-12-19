# Sayl · سَيل: flood screening for Nablus schools

*Sayl* is Arabic for a flash flood. The name is not a claim about the model: no flood is simulated.

An Arabic chat-and-map assistant that helps planners see **which of the 323 schools of Nablus Governorate to look at first** when heavy rain is expected. Course project, An-Najah National University.

It shows two things side by side and never mixes them into one score:

- **Static susceptibility:** the Flood Hazard Index (FHI) of Shadeed (2019) at the school.
- **Tomorrow's modelled runoff:** calculated from the ECMWF IFS rain forecast with the SCS curve number equation.

> This is a screening tool. It is not a flood forecast and not a warning. Zero modelled runoff is not a guarantee of safety. It does not say whether water reaches a school or whether a school should close.

## What works

| Part | State |
| --- | --- |
| Arabic interface: chat, map, table, sources, limits | implemented |
| Assistant with a local language model (Qwen3.5-4B on Ollama) | implemented |
| 13 read-only tools on an MCP server | implemented |
| Forecast for tomorrow, renewed every hour | implemented |
| PCBS statistics at their published level | implemented |
| Document search with page citations (10 documents, 253 passages) | implemented |
| PostgreSQL 17 with PostGIS: school selection and PCBS values | implemented, switched on by settings; the files are the named fallback |
| Document vectors in PostgreSQL (pgvector) | implemented, switched on by a setting; the files are the named fallback |
| Acceptance test with the final system | **not run yet** |

## Start

After the setup in `docs/SETUP_GUIDE.md` (Python 3.13, data package, Ollama):

```powershell
.venv\Scripts\python -m streamlit run app\streamlit_app.py --server.address 127.0.0.1
```

With PostgreSQL, set this first in the same window:

```powershell
$env:SFR_VECTOR_BACKEND = "postgis"
$env:SFR_PCBS_BACKEND = "postgres"
$env:SFR_RAG_BACKEND = "pgvector"
```

The address `127.0.0.1` keeps the interface on this computer. The sidebar also offers a test assistant without a language model; its answers are labelled.

Tests: `.venv\Scripts\python -m pytest -q`

Website (optional, outside the freeze, not used for the evaluation): `.venv\Scripts\python -m web.server`, then open `http://127.0.0.1:8600`. See `docs/WEBSITE.md`.

The data, the documents and the model are **not** in this repository. `docs/DATA_SOURCES.md` lists every source with its licence.

## Documentation

| Question | File |
| --- | --- |
| How do I install it? | `docs/SETUP_GUIDE.md` |
| How do I show it? | `docs/DEMO_GUIDE.md` |
| How is it built? | `docs/SYSTEM_ARCHITECTURE.md` (diagrams), `docs/DATABASE.md` (database) |
| What is the method, and what are its limits? | `docs/SCIENCE_SUMMARY.md`, `docs/METHODOLOGY.md` |
| Which requirement is met, and how was it checked? | `docs/REQUIREMENTS_TRACEABILITY.md`, section 0 |
| How do the tools work? | `docs/MCP_TOOLS.md`, `docs/AGENT_ARCHITECTURE.md` |
| How does the website work? | `docs/WEBSITE.md` |
| What is left to do? | `docs/REMAINING_TASKS.md` |

## Credits

FHI and S: Dr. Sameer Shadeed, An-Najah National University (2019). Rain: ECMWF IFS through Open-Meteo (CC BY 4.0). Schools: Ministry of Education / UNICEF 2015 (HDX). Statistics and localities: Palestinian Central Bureau of Statistics. Boundaries: OCHA COD-AB. Place names: GeoNames (CC BY 4.0). Background map: © OpenStreetMap contributors.
