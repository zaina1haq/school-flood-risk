# school-flood-risk

**Sayl · سَيل**: flood screening for Nablus schools (FHI + SCS-CN runoff from the ECMWF forecast),
with an Arabic chat-and-map assistant. (*Sayl* is Arabic for a flash flood.)

Setup, data and tests: `docs/SETUP_GUIDE.md`.

## Run the interface

```bash
pip install -r requirements.txt
streamlit run app/streamlit_app.py
```

The interface uses the real assistant (`assistant/agent.py`: Qwen3.5-4B on Ollama, the 13 MCP tools over stdio) by
default. The test assistant `app/mock_agent.py` (fixed rules, no language model, every number from the MCP tools) can
be chosen in the sidebar and is labelled in every answer. Contract between the assistant and the interface: `docs/INTERFACE_CONTRACT.md`.

## Run the website

```bash
python -m web.server        # then open http://127.0.0.1:8600
```

The website (`web/`) is a second interface over the same code; it needs no extra package (Starlette and uvicorn come
with `mcp`). It has two pages:

- `/` home page: the Earth seen through a rainy window, a dive to Nablus, then the 3D map of all 60,507 cells and
  323 schools. Visitors hold a button to make it rain, fly to towns, click schools, and see the newest forecast run.
  Below: a soak test (soil, rock, road), the daily checks, a raindrop's trip, and the project's checks.
- `/app` assistant page (Arabic): chat with the real assistant or the test assistant (`/api/ask`, the same
  `assistant.agent.answer` / `app.mock_agent.answer` as Streamlit, checked with `app.contract`), the 3D map with the
  schools of the answer highlighted, a search bar (Ctrl K), and a card for the selected school.

Data for the pages: `/api/map` (S, FHI class and school thresholds from `mcp_server.data`, see `web/data.py`) and
`/api/forecast` (newest run on disk, school status from `src.schools.screening_table`). Tests: `tests/test_web.py`.
Third-party files and fonts: `web/static/vendor/README.md`. The Earth dots: `scripts/build_web_globe.py`.
`SAYL_WEB_HOST` / `SAYL_WEB_PORT` change the address (default 127.0.0.1:8600, this computer only).
