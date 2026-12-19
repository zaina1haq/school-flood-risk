# Installing pgvector on PostgreSQL 17 (Windows): procedure

**Written for:** Zaina and Basmala. **Status, 18 December 2026:** installed, loaded and checked on both laptops. Section 0 is the procedure that was used. The sections after it are the earlier preparation.
**Related:** `docs/PGVECTOR_PLAN.md` (why, and how the document search would use it). Where the two differ, this file is newer.

> **Decided later on 17 December 2026 (Zaina):** pgvector **1.0.0**, with the build that Basmala made and tested. This replaces the recommendation of 0.8.7 below, which stays as a record.

## 0. Install the package received from Basmala (current procedure)

**Status, 18 December 2026:** done on Zaina's laptop (results in 0.7). About 10 minutes, at the laptop. You need a Windows administrator prompt and the `postgres` password. PostgreSQL does not need a restart.

### 0.1 What was checked

| Check | Result |
| --- | --- |
| Archive `pgvector-v1.0.0-pg17-x64.zip` | intact, safe paths. SHA-256 `d05079619540a2edb2b9e1412f40ce2ffb06f3bd3c07260f514befbdfefaef8f` |
| `SHA256.txt` in the package | 45 of 45 files agree |
| Official source | tag `v1.0.0` of `github.com/pgvector/pgvector` is commit `5ffa949c3f286ec8fe3b37ec4c17dd24d2522afc`, as Basmala recorded |
| `vector.control` and 43 SQL files | identical to the official source (line endings ignored) |
| `vector.dll` | 64-bit, built for PostgreSQL 17 on 17 December, 17:21, with the Visual Studio 2022 tools. It contains all 105 functions that the SQL file calls |
| Other requirements | needs only PostgreSQL and Windows itself, no extra Visual C++ runtime |
| Processor | built for any 64-bit processor; faster instructions are used only after a check at run time. Fits the Ryzen 7 5800H |
| This laptop | PostgreSQL 17.11, 64-bit, same compiler family; no older pgvector present |
| Windows Defender | no threats found |

**What this cannot show:** that the DLL was really compiled from this source. The list of checksums is inside the same archive, and the file is not signed. So the checksum of `vector.dll` was compared with the one Basmala read from the file installed on **her** computer:

`b7893d5c05660957479181d6d538304db55036676550f505a1ec51c2916ab0fb`

**Result, 18 December: equal.** It shows that the file is the one she built and runs. It does not prove which source it was compiled from.

#### Reported by Basmala, from her own laptop (18 December, 14:19)

Zaina received these directly from her, separately from the archive. Basmala also recorded them on her branch (commit `2b01a49`, `docs/COORDINATION_BASMALA.md`, section 7). They were **not** run on Zaina's laptop.

| Check on her laptop | Her result |
| --- | --- |
| SHA-256 of the installed `vector.dll` | the value above |
| `SELECT version();` | PostgreSQL 17.11 on x86_64-windows, compiled by msvc-19.44.35229, 64-bit |
| pgvector version | 1.0.0 |
| Cosine distance of `[1,2,3]` and `[1,2,4]` | 0.00853986601633272 |
| Vectors loaded | 1,223, with 384 dimensions |
| `load_rag_pgvector.py --check` | passed; same answers as the files for 79 of 79 questions |

#### Checked on Zaina's laptop before the installation (18 December, 14:45)

| Check | Result |
| --- | --- |
| Archive, `SHA256.txt` (45 files), `vector.dll` | unchanged, and the DLL equals Basmala's value |
| DLL and server | both 64-bit; PostgreSQL 17.11 running |
| Older pgvector | none |
| Rights of `sfr_loader` | enough to create and fill the tables; nothing more is needed from `postgres` after 0.5 |
| Backup of schema `sfr` | `school_flood_risk_before_pgvector_20261218T1445.dump` in `%LOCALAPPDATA%\school-flood-risk\backups`, with checksum; its contents were read back (323 schools, 8,221 PCBS values) |

### 0.2 Files and destinations

| File | Destination |
| --- | --- |
| `vector.dll` | `C:\Program Files\PostgreSQL\17\lib\` |
| `vector.control` | `C:\Program Files\PostgreSQL\17\share\extension\` |
| `vector--1.0.0.sql` and the 42 files for upgrades | `C:\Program Files\PostgreSQL\17\share\extension\` |

### 0.3 Step 1: unpack and check (normal PowerShell, project folder)

```powershell
Expand-Archive .\pgvector-v1.0.0-pg17-x64.zip -DestinationPath .\data\external -Force
$src = (Resolve-Path .\data\external\pgvector-v1.0.0-pg17-x64).Path
$bad = Get-Content "$src\SHA256.txt" | Select-Object -Skip 1 | Where-Object { $_.Trim() } | ForEach-Object {
  $h, $n = $_ -split '\s+', 2
  if ((Get-FileHash "$src\$($n.Trim())" -Algorithm SHA256).Hash -ne $h) { $n } }
if ($bad) { "STOP, different: $bad" } else { "all files agree" }
(Get-FileHash "$src\vector.dll").Hash.ToLower()      # compare with Basmala
```

### 0.4 Step 2: copy (PowerShell opened with "Run as administrator")

```powershell
$src = "C:\Users\zaina\OneDrive\Desktop\school-flood-risk\data\external\pgvector-v1.0.0-pg17-x64"
$pg  = "C:\Program Files\PostgreSQL\17"
if (Test-Path "$pg\lib\vector.dll") { throw "pgvector is already there: stop" }
if ((Get-FileHash "$src\vector.dll").Hash -ne "b7893d5c05660957479181d6d538304db55036676550f505a1ec51c2916ab0fb") { throw "wrong file: stop" }
Copy-Item "$src\vector.dll" "$pg\lib\"
Copy-Item "$src\vector.control", "$src\vector--*.sql" "$pg\share\extension\"
Get-ChildItem "$pg\lib\vector.dll", "$pg\share\extension\vector*" | Measure-Object      # expected: 45
```

### 0.5 Step 3: switch it on (pgAdmin, user `postgres`, database `school_flood_risk`)

```sql
CREATE EXTENSION vector;
SELECT extversion FROM pg_extension WHERE extname = 'vector';     -- 1.0.0
SELECT '[1,2,3]'::vector <=> '[1,2,4]'::vector;                   -- about 0.0085
```

### 0.6 Step 4: load and check the documents

```powershell
.venv\Scripts\python scripts\load_rag_pgvector.py
.venv\Scripts\python scripts\load_rag_pgvector.py --check
```

Expected: 10 documents, 253 passages, 1,223 windows, every line `ok`.

**Undo:** `DROP EXTENSION vector CASCADE;` as `postgres` (this removes the stored vectors too; the index files are not touched), then delete the 45 files as administrator.

### 0.7 Result on Zaina's laptop (18 December, after the installation)

| Check | By | Result |
| --- | --- | --- |
| `CREATE EXTENSION vector;`, version, cosine distance | Zaina in pgAdmin, repeated as `sfr_reader` | 1.0.0; 0.00853986601633272, the same as Basmala |
| Installed `vector.dll` | SHA-256 | the expected value |
| Copy equals the files | `load_rag_pgvector.py --check` | 10 documents, 253 passages, 1,223 windows; texts and citations equal; vectors equal bit for bit; all 384 values long |
| Model recorded with the build | `rag.index_build` | `paraphrase-multilingual-MiniLM-L12-v2`, revision `faf4aa4225822f3bc6376869cb1164e8e3feedd0` |
| Same retrieval as the files | same command | 79 of 79 questions (development set; largest cosine difference 1.8e-07) |
| Whole answers of `search_documents` | 6 further questions | same answer and sources; only the technical part that names the store differs |
| pgvector really does the work | scan counter of `rag.passage_window` | 2 searches, 2 scans; none with the files |
| Read-only | `sfr_reader` | no right to write; a `DELETE` is refused |
| Database off | real MCP server | files answer with the warning `pgvector_unavailable_files_used`, or `data_unavailable` with `SFR_RAG_FALLBACK=none` |

## 1. Earlier recommendation (record)

1. **When to install it is not decided yet.** For the decision: the course brief does not ask for a vector database; the document search works from its index files, with 995 text windows; pgvector changes where the vectors are stored, not how good the answers are. If it should be part of the final system, it must be installed and tested **before the freeze**.
2. Build the **official source, release v0.8.7**, on **one** laptop, with Microsoft's own compiler, and copy the result to the other laptop.
3. Do not use ready-made `vector.dll` files from other websites. The file runs inside the database server with its rights.

**Why v0.8.7 and not v1.0.0.** Version 1.0.0 came out on 8 December 2026 and changes defaults of its approximate indexes; a 1.0.1 is already being prepared. 0.8.7 (1 October 2026) is the last release of the older series and supports PostgreSQL 17. We need only a vector column and exact distances, which both have. An upgrade later is one command.

## 2. Compatibility, checked on Zaina's laptop

| Point | Needed | Found | |
| --- | --- | --- | --- |
| PostgreSQL | 13 or later for v0.8.7; on version 17 at least 17.3 (17.0 to 17.2 fail when linking) | 17.11, 64-bit, built with Microsoft's compiler | ✅ |
| PostgreSQL development files | `include\server\postgres.h`, `lib\postgres.lib` | both present | ✅ |
| Extension already there | – | no | – |
| C++ compiler (`cl`, `nmake`) | Visual Studio Build Tools 2022 | **missing** (the folder `Microsoft Visual Studio\2022` exists but is empty) | ❌ |
| Windows SDK | any Windows 11 SDK | **missing** | ❌ |
| Git, winget | yes | present | ✅ |
| Free space on C: | see section 3 | 28 GB (drive 89% full) | ✅ |
| Administrator rights | for the compiler and for copying into the PostgreSQL folder | a Windows prompt appears | you confirm |

Basmala's laptop has not been checked. She can check with: `& "C:\Program Files\PostgreSQL\17\bin\postgres.exe" --version`

## 3. Size and time

| Item | Size | Time |
| --- | --- | --- |
| Build Tools with the two components below | Microsoft gives no figure for exactly this selection. Its general minimum is 850 MB. One user reported 6.5 GB for "C++ only". **Plan for 3 to 7 GB**; the installer shows the exact number before it starts if you open it without `--passive` | depends on the connection: 3 GB takes about 20 minutes at 20 Mbit/s |
| pgvector source and build | a few MB | 21 small C files; expected a few minutes, not measured |
| Installed extension | a few MB | seconds |
| Our vectors | 995 × (4 × 384 + 8) bytes ≈ 1.5 MB with the current model; ≈ 3.1 MB with a 768-number model | – |

A reboot may be requested by the Build Tools. Run the installation at a time when that is acceptable, never on the day of the discussion.

## 4. Procedure

Steps marked 🛡 need administrator rights.

**Step 0. Backup and starting point** (PowerShell, normal window; `pg_dump` uses the password stored on your computer)

```powershell
$bin = "C:\Program Files\PostgreSQL\17\bin"
& "$bin\postgres.exe" --version                                  # must be 17.3 or later
& "$bin\pg_dump.exe" -h localhost -U sfr_loader -d school_flood_risk -Fc -f "$env:USERPROFILE\school_flood_risk_before_pgvector.dump"
```

Keep the dump outside the project folder. The database can also be rebuilt from the files with `scripts\load_postgis.py`.

**Step 1. Compiler** 🛡

```powershell
winget install --id Microsoft.VisualStudio.2022.BuildTools -e --override "--passive --wait --norestart --add Microsoft.VisualStudio.Component.VC.Tools.x86.x64 --add Microsoft.VisualStudio.Component.Windows11SDK.26100"
```

To see the size first, use `winget install --id Microsoft.VisualStudio.2022.BuildTools -e --interactive` and choose only these two under "Individual components". winget checks the hash of the installer itself.

**Step 2. Get the source and check it** (normal window)

```powershell
git clone --branch v0.8.7 --depth 1 https://github.com/pgvector/pgvector.git "$env:USERPROFILE\pgvector-0.8.7"
git -C "$env:USERPROFILE\pgvector-0.8.7" rev-parse HEAD
git ls-remote --tags https://github.com/pgvector/pgvector.git v0.8.7
```

Both values must be equal. On 17 December the tag was `f37c13f68b57d2c3472b2214fbcff699d6d34876`.

**Step 3. Build without administrator rights** in **x64 Native Tools Command Prompt for VS 2022**

```bat
set "PGROOT=C:\Program Files\PostgreSQL\17"
cd /d "%USERPROFILE%\pgvector-0.8.7"
nmake /F Makefile.win
dir vector.dll
certutil -hashfile vector.dll SHA256
```

Write down the SHA-256. Building as a normal user means the compiler never runs with administrator rights.

**Step 4. Copy into PostgreSQL** 🛡: the same prompt, this time "Run as administrator"

```bat
set "PGROOT=C:\Program Files\PostgreSQL\17"
cd /d "%USERPROFILE%\pgvector-0.8.7"
nmake /F Makefile.win install
```

PostgreSQL does not have to be restarted.

**Step 5. Switch it on**, only in our database, as the user `postgres` (pgAdmin, Query Tool on `school_flood_risk`)

```sql
CREATE EXTENSION vector;
```

## 5. Verification

```sql
SELECT extname, extversion FROM pg_extension WHERE extname IN ('vector', 'postgis');   -- 0.8.7 and 3.5.3
SELECT '[1,0]'::vector <=> '[0,1]'::vector;      -- 1   (right angle)
SELECT '[1,0]'::vector <=> '[2,0]'::vector;      -- 0   (same direction)
SELECT '[0,0]'::vector <-> '[3,4]'::vector;      -- 5   (straight distance)
SELECT count(*) FROM sfr.school;                 -- 323 (our data untouched)
```

```powershell
$env:SFR_VECTOR_BACKEND='postgis'; $env:SFR_VECTOR_FALLBACK='none'
.venv\Scripts\python -m pytest tests\test_postgis.py
```

Optional, pgvector's own tests: `nmake /F Makefile.win installcheck`. They create and delete a separate test database.

## 6. The second laptop

Copy from the first laptop, as administrator. Conditions: 64-bit PostgreSQL 17, version 17.3 or later. No compiler is needed there.

| File | Into |
| --- | --- |
| `vector.dll` (compare the SHA-256) | `C:\Program Files\PostgreSQL\17\lib` |
| `vector.control` and `sql\vector--*.sql` | `C:\Program Files\PostgreSQL\17\share\extension` |

The Windows makefile sets no processor-specific options, so the file is not tied to the first laptop's processor. If the DLL does not load, the Microsoft Visual C++ Redistributable (x64) is missing. Then repeat step 5 and section 5.

## 7. Going back

1. `DROP EXTENSION vector;`. PostgreSQL refuses if a table still uses it; do not add `CASCADE` without looking.
2. In the administrator prompt: `nmake /F Makefile.win uninstall`
3. Build Tools: Windows Settings → Apps → "Visual Studio Build Tools 2022" → Uninstall.

The document search is not affected at any point, because it reads its own index files until the code is changed.

## 8. If something fails

| Message | Cause |
| --- | --- |
| `nmake` is not recognized | a normal command window was used instead of the x64 Native Tools prompt |
| `Cannot open include file: 'postgres.h'` | `PGROOT` is wrong |
| `error C2196: case value '4' already used` | 32-bit prompt; open the **x64** one, run `nmake /F Makefile.win clean`, build again |
| `unresolved external symbol float_to_shortest_decimal_bufn` | PostgreSQL 17.0 to 17.2; update PostgreSQL first |
| `Access is denied` | step 4 was not run as administrator |

**Sources**, read on 17 December 2026: [pgvector v0.8.7 README](https://github.com/pgvector/pgvector/blob/v0.8.7/README.md) and [changelog](https://github.com/pgvector/pgvector/blob/master/CHANGELOG.md); Microsoft: [component IDs](https://learn.microsoft.com/en-us/visualstudio/install/workload-component-id-vs-build-tools?view=vs-2022), [command-line parameters](https://learn.microsoft.com/en-us/visualstudio/install/use-command-line-parameters-to-install-visual-studio?view=vs-2022), [system requirements](https://learn.microsoft.com/en-us/visualstudio/releases/2022/system-requirements). The 6.5 GB figure comes from a single user's post in Microsoft Q&A.
