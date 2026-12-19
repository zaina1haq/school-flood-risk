# System architecture

**Status:** draft for Zaina's review, 18 December 2026.
**Written for:** the two team members and the professor. One page per diagram, short text.
**Marks:** everything shown is **implemented and tested**. "When switched on" means that a setting selects PostgreSQL; the default is the local files.
**Details:** `docs/AGENT_ARCHITECTURE.md`, `docs/MCP_TOOLS.md`, `docs/DATABASE.md`, `docs/FORECAST_REFRESH.md`, `docs/INTERFACE_CONTRACT.md`.

## 1. Complete system

Everything runs on one laptop. The internet is used only for the weather download and the background map tiles.

```mermaid
flowchart TB
  subgraph UI["Interface (Streamlit, Arabic)"]
    C[Chat] --- M[Map: click a point, a school, draw an area] --- TB[Table, sources, limits]
  end
  subgraph AG["Assistant (assistant/)"]
    L[Agent loop and guard] --- CH[Check of every sentence]
  end
  O[Ollama, local: Qwen3.5-4B]
  subgraph MCP["MCP server over stdio: 13 read-only tools (mcp_server/)"]
    T1[Places and areas]
    T2[Hazard index and runoff]
    T3[Schools]
    T4[PCBS statistics]
    T5[Documents]
    T6[Layer catalogue]
  end
  subgraph DATA["Local data"]
    RS[(GeoTIFF: FHI, S, rain, runoff)]
    VF[(Files: schools, boundaries, places, PCBS)]
    PG[(PostgreSQL 17 and PostGIS: schema sfr)]
    IX[(Document index: 253 passages)]
    PV[(pgvector: schema rag, 1,223 vectors)]
  end
  W[Open-Meteo: ECMWF IFS] --> RF[Hourly refresh, Windows task] --> RS
  UI <-->|H9 contract| AG
  AG <--> O
  AG <-->|MCP| MCP
  T1 --> VF
  T2 --> RS
  T3 --> RS
  T3 -->|when switched on| PG
  T3 -->|default, or named fallback| VF
  T4 -->|when switched on| PG
  T4 -->|default, or named fallback| VF
  T5 -->|texts, word score; default for vectors| IX
  T5 -->|when switched on: cosine| PV
  VF -->|loader| PG
  IX -->|loader| PV
```

| Part | State on 18 December |
| --- | --- |
| Interface, assistant, 13 tools, hourly refresh | implemented and tested |
| PostGIS | implemented; used by `schools_near`, `schools_in_area` and `aggregate` when `SFR_VECTOR_BACKEND=postgis`. The default is the files |
| PCBS tables in PostgreSQL | implemented; read by `pcbs_indicator` when `SFR_PCBS_BACKEND=postgres`. The default is the CSV file, with the same values |
| pgvector 1.0.0 | installed and checked on 18 December; `search_documents` calculates the cosine there when `SFR_RAG_BACKEND=pgvector`. The default is the index files, with the same answers |

## 2. Data flow: from sources to an answer

```mermaid
flowchart LR
  S1[Shadeed 2019: FHI raster] --> K[FHI classes<br/>3.77 / 4.63 / 5.13 / 5.65]
  S2[S raster, 100 m] --> Q
  S3[ECMWF IFS rain, about 9 km] --> R[Rain R: nearest model point<br/>on each 100 m cell]
  R --> Q["Runoff Q per cell<br/>Ia = 0.2 S"]
  S4[Ministry schools 2015: 323] --> P[School on its 100 m cell]
  K --> P
  Q --> P
  P --> A1[Part 1: static susceptibility]
  P --> A2[Part 2: modelled runoff of the day]
  S5[PCBS tables] --> A3[Statistics at their published level]
  S6[10 documents] --> A4[Passages with document and page]
  A1 --> ANS[Answer: parts side by side, never one score]
  A2 --> ANS
  A3 --> ANS
  A4 --> ANS
```

## 3. Assistant and MCP workflow

```mermaid
sequenceDiagram
  actor U as User
  participant I as Interface
  participant A as Agent
  participant L as Qwen3.5-4B (Ollama)
  participant M as MCP server
  U->>I: question, map selection
  I->>A: answer(messages, selection, context)
  A->>L: question and the list of tools
  L-->>A: wanted tool and arguments
  A->>A: guard: do place, distance, rain and date come from the user?
  alt something is unclear
    A-->>I: one question with buttons
  else allowed
    A->>M: tool call (read-only)
    M-->>A: values, units, sources, geometry, warnings
    A->>L: facts of the result
    L-->>A: Arabic sentences
    A->>A: remove every sentence that no fact supports
    A-->>I: text, map layers, table, sources, limits, steps
  end
  I->>I: check the answer against the H9 contract
  I-->>U: answer
```

- The model chooses tools and words. **Numbers, tables, maps, sources and limits come from the tools and from code.**
- A missing forecast does not stop a spatial question: the part without rain is answered and the missing part is named.

## 4. Document search (RAG)

```mermaid
flowchart TB
  subgraph B["Built once"]
    D[10 documents] --> PA[253 passages, each with page or section] --> WN[1,223 text windows] --> V[MiniLM vectors, 384 values]
  end
  Q[Question] --> X[Arabic wording, English technical wording, bare term]
  X --> H["Hybrid score: cosine + 0.35 x BM25<br/>limits 0.62 and 0.25"]
  V --> H
  H -->|nothing above the limits| N[No matching passage: said plainly]
  H --> F[Lists merged by rank] --> P5[Best five passages]
  P5 --> G[Model writes statements with a passage number]
  G --> C1[Is it in the passage?] --> C2[Does the quoted sentence alone say it?] --> C3[Does it answer the question?]
  C3 --> OUT[Answer with document and page]
  C1 -->|no| RM[Statement removed]
  C2 -->|no| RM
  C3 -->|no| NA[Marked: no direct answer in the documents]
  V -->|loader| PV[(pgvector)] -->|cosine, when switched on| H
```

- pgvector changes only **where the vectors are stored and the cosine is computed**. Model, word score (BM25), limits and ranking stay the same, and the passage texts are still read from the index files.
- If pgvector is switched on and cannot be used, the answer says that the files were used, or stops, depending on `SFR_RAG_FALLBACK`.

## 5. Forecast refresh

```mermaid
flowchart TB
  T[Windows task, every hour at minute 20] --> R0[Repair or set aside damaged files]
  R0 --> D{Tomorrow, Asia/Hebron: newest model run already published?}
  D -->|yes| UP[up_to_date, nothing downloaded]
  D -->|no| DL[Download one fixed ECMWF IFS run]
  DL -->|no internet| KE[kept_existing, or no_forecast_available]
  DL --> ST[Work folder: rain, runoff, table of 323 schools]
  ST --> CK{All checks passed?}
  CK -->|no| FA[failed: nothing published]
  CK -->|yes| PU[Files moved, then the manifest with checksums, then the pointer]
  PU --> TO[Tools use it for tomorrow]
```

- An old forecast is never shown as tomorrow's. If there is none for tomorrow, the assistant says so.
- The list of runs in the database (`sfr.forecast_run`) is **information only** and is renewed after every refresh. A database that is off does not affect the forecast.

## 6. Database

The entity-relationship diagram is in `docs/DATABASE.md`, section 2 (schema `sfr`). The document tables (schema `rag`, filled on 18 December):

```mermaid
erDiagram
  index_build ||--o{ document : contains
  document ||--o{ passage : "is cut into"
  passage ||--o{ passage_window : "has vectors"
  index_build { int build_id PK
                text embedding_model
                int dimensions
                bool is_active }
  document { int build_id PK,FK
             text doc_id PK
             text citation
             text sha256 }
  passage { int build_id PK,FK
            text chunk_id PK
            text doc_id FK
            int page
            text section }
  passage_window { int build_id PK,FK
                   int window_no PK
                   text chunk_id FK
                   vector embedding "384 values" }
```

## 7. Safety by design

| Rule | How |
| --- | --- |
| Read-only tools | 13 tools without any write function; the database role `sfr_reader` has read rights only |
| Local only | the assistant refuses any model host that is not this computer; no cloud model |
| No silent replacement | a fallback from PostgreSQL to the files is a warning in the answer |
| Nothing combined | susceptibility, runoff and PCBS values stay in separate columns and map styles |
