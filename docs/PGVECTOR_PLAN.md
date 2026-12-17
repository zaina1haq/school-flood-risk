# pgvector: how to install it, and how the document search would use it

**Written for:** Zaina and Basmala. **Status, 16 December 2026:** investigation only. Nothing was installed or built. **17 December:** implemented and checked on a Linux copy; see section 5. The embedding model, the corpus and the index are Basmala's; this file does not change them.

## 1. The safe way to install it

pgvector publishes **source code only** for Windows. Its official instructions build it with Microsoft's C++ compiler. Ready-made files from other websites would run inside the database server and are not used. The conda-forge packages are built for PostgreSQL 16 and do not fit version 17.

| Point | Finding on Zaina's computer |
| --- | --- |
| PostgreSQL | 17.11, 64-bit, built with Microsoft's compiler (`cl`). pgvector needs 17.3 or later, because 17.0 to 17.2 have a known linking problem on Windows |
| Files needed from PostgreSQL | `include\server\postgres.h` and `lib\postgres.lib` are present |
| pgvector version | current release 1.0.0 (the official instructions use it); 0.8.7 is the newest of the older series |
| Compiler | **missing.** "Visual Studio Build Tools 2022" (Microsoft, version 17.14 in `winget`) with two components: "MSVC v143 C++ x64/x86 build tools" and one "Windows 11 SDK" |
| Space | Microsoft states 2.3 GB as the minimum for the Build Tools, more with more components. 28 GB are free |
| Rights | administrator rights for the compiler and for copying the result into the PostgreSQL folder |
| Time | the download depends on the connection and was not measured; pgvector itself is a small project of about 20 source files |

### Commands, only after approval

```
winget install --id Microsoft.VisualStudio.2022.BuildTools -e --override "--passive --wait --add Microsoft.VisualStudio.Component.VC.Tools.x86.x64 --add Microsoft.VisualStudio.Component.Windows11SDK.26100"
```

Then in the window **x64 Native Tools Command Prompt for VS 2022**, started as administrator:

```
set "PGROOT=C:\Program Files\PostgreSQL\17"
cd %TEMP%
git clone --branch v1.0.0 https://github.com/pgvector/pgvector.git
cd pgvector
nmake /F Makefile.win
nmake /F Makefile.win install
```

Finally, in pgAdmin as `postgres`, in the database `school_flood_risk`: `CREATE EXTENSION vector;`

### Sharing the result

The build gives `vector.dll`, `vector.control` and the `vector--*.sql` files. They can be copied to the second laptop if it also runs **64-bit PostgreSQL 17, version 17.3 or later**, into `lib` and `share\extension`. Only one laptop needs the compiler. Record the release tag and the SHA-256 of `vector.dll`.

### Checking the installation

```sql
SELECT extversion FROM pg_extension WHERE extname = 'vector';
SELECT '[1,0]'::vector <=> '[0,1]'::vector;      -- expected 1 (cosine distance of two right-angled vectors)
```

pgvector's own tests can be run with `nmake /F Makefile.win installcheck`.

## 2. What the database would hold

Tables `rag.index_build`, `document`, `passage` and `passage_window`, as proposed in `docs/POSTGIS_DESIGN.md` section 4.2. Important points:

- several index builds can be stored side by side, so MiniLM and multilingual-e5-base can be compared on the same tables;
- exact search without an approximate index: with about 1,000 windows it is fast, and the order of results stays the same;
- BM25 stays in Python;
- the role `sfr_reader` needs `GRANT USAGE ON SCHEMA rag` and `GRANT SELECT` on its tables.

## 3. Order of work

1. Store the **current** index and show that the same passages come back in the same order.
2. Only then compare the embedding models. Changing both at once would hide the cause of a difference.
3. With e5: prefixes `query: ` and `passage: `, 768 numbers per vector, **new** limits for "nothing found" (0.62 and 0.25 belong to the current model), and memory measured with Qwen loaded.

## 4. Without pgvector

The document search works today from its index files. If pgvector is not ready in time, it stays that way and is described that way: a file index, not a vector database.

**Source:** [pgvector README](https://github.com/pgvector/pgvector) and [Visual Studio system requirements](https://learn.microsoft.com/en-us/visualstudio/releases/2022/system-requirements), read on 16 December 2026.

## 5. Implemented (Basmala, 17 December 2026)

The model stays MiniLM (`docs/EMBEDDING_COMPARISON.md`), so the current index is what is stored.

| Part | File |
| --- | --- |
| Tables `rag.index_build`, `document`, `passage`, `passage_window` (section 4.2 of `docs/POSTGIS_DESIGN.md` with the changes of `docs/COORDINATION_BASMALA.md` §4: model revision and file, window settings, page as a number, every passage citable, `input_text`, licence and language, checksums of the index files) | `db/schema_rag.sql` |
| Copy, check, search | `src/rag_store.py` |
| Command | `scripts/load_rag_pgvector.py` (`--rebuild`, `--check`, `--inactive`) |
| Tests | `tests/test_rag_pgvector.py` (13; the database ones are skipped without an active build) |
| Build of pgvector on Windows | `scripts/windows/build_pgvector.bat` |

**How the search uses it.** `SFR_RAG_BACKEND=pgvector` (default `files`): the cosine of the best window of each passage is computed by pgvector (`max(1 - (embedding <=> query))` per passage, exact scan, no HNSW); the word score, the limits and the result stay those of `src/rag.py`. `search_documents` keeps its input and output; `index.store` (MCP `technical.index.store`) says `requested`, `used`, `build_id` and `fallback_reason`. As for the schools, the fallback is never silent: the files answer with the warning `pgvector_unavailable_files_used`, or, with `SFR_RAG_FALLBACK=none`, the tool returns `data_unavailable`. A role that could write, a missing active build or a copy of other index files (checksums stored at the load) is refused. Both variables are forwarded by `client_env()`.

**Checked on 17 December** (Linux copy: PostgreSQL 16, PostGIS 3.4, pgvector 0.6.0; `create_database.py` and `load_postgis.py` unchanged):

| Check | Result |
| --- | --- |
| Copy = files (`load_rag_pgvector.py`) | 10 documents, 253 passages, 1,223 windows; texts, citations and window texts identical; every vector identical as float32, bit for bit; all of length 1 |
| Same answers | 79 questions (the benchmark, its off-topic questions and the 65 held-out questions): same status, same passages in the same order; largest cosine difference 3.1 × 10⁻⁷ |
| Reader | cannot delete, update or create in `rag`; the loader role is refused for searching (`role_is_not_read_only`); other index files → `database_copy_is_out_of_date` |
| Full test suite | 933 passed with the files, and 933 with `SFR_RAG_BACKEND=pgvector`, `SFR_VECTOR_BACKEND=postgis` and no fallback for either; the same 12 tests fail in both runs because they need Zaina's local forecast runs and GeoNames snapshot |

**Order on a Windows laptop** (once):

1. `scripts\windows\build_pgvector.bat`, right-click, "Run as administrator". It finds Visual Studio's C++ tools, builds the tag `v1.0.0` (commit checked), installs it, and keeps a copy of `vector.dll`, `vector.control` and `vector--*.sql` with `SHA256.txt` in `data\external\pgvector-v1.0.0-pg17-x64\`. Basmala's laptop has the compiler (section 1); the copy goes to the second laptop (same PostgreSQL 17.11 build), into `lib` and `share\extension`.
2. `scripts\create_database.py` and `scripts\load_postgis.py` (`docs/DATABASE.md` §5), if not done yet.
3. pgAdmin, as `postgres`, database `school_flood_risk`: `CREATE EXTENSION vector;`
4. `.venv\Scripts\python scripts\load_rag_pgvector.py`, then `--check`.
5. To use it: `$env:SFR_RAG_BACKEND = "pgvector"` in the terminal that starts the assistant.

After every rebuild of the index files: `load_rag_pgvector.py --rebuild` (otherwise the search refuses the old copy and uses the files, and says so).
