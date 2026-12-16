# school-flood-risk

School flood exposure screening for Nablus Governorate (FHI + SCS-CN runoff from the ECMWF forecast),
with an Arabic chat-and-map assistant.

Setup, data and tests: `docs/SETUP_GUIDE.md`.

## Run the interface

```bash
pip install -r requirements.txt
streamlit run app/streamlit_app.py
```

Until `assistant/agent.py` (Step 9.1) is connected, the interface uses the test assistant in
`app/mock_agent.py`: fixed rules, no language model, every number from the 13 MCP tools (labelled in every
answer). Contract between the assistant and the interface: `docs/INTERFACE_CONTRACT.md`.
