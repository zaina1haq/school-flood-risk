# school-flood-risk

School flood exposure screening for Nablus Governorate (FHI + SCS-CN runoff from the ECMWF forecast),
with an Arabic chat-and-map assistant.

## Run the interface

```bash
pip install -r requirements.txt
streamlit run app/streamlit_app.py
```

Needs the processed data in `data/` (shared Drive). Until `assistant/agent.py` is connected, the app uses
the mock assistant in `app/mock_agent.py` (labelled in every answer). Contract: `docs/INTERFACE_CONTRACT.md`.
