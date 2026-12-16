# pgvector: how to install it, and how the document search would use it

**Written for:** Zaina and Basmala. **Status, 16 December 2026:** investigation only. Nothing was installed or built. The embedding model, the corpus and the index are Basmala's; this file does not change them.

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
