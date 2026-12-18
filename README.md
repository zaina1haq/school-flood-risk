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
