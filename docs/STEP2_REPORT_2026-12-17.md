# Step 2: document answers, memory, and a trial of the combined version (17 December 2026)

**Written for:** Zaina and Basmala.

## 1. What was done

1. The embedding decision is recorded: `docs/EMBEDDING_DECISION_2026-12-17.md`.
2. The assistant no longer gives a confident answer from a passage that does not support it (section 2).
3. Basmala's branch (`8b8d6e0`) and the current work were combined **in a separate test folder**. Nothing was merged. They fit together without conflicts.
4. Memory was measured with the complete application running (section 4).
5. The pgvector preparation was checked for vectors of length 384 (section 5).

Nothing was committed, pushed, merged or installed. Search, index and thresholds were not changed.

## 2. Passages that do not support an answer

**Problem.** The search always returns the nearest passages. The language model then accepted passages on the same topic, or only a table label, as proof.

**Rules now** (`assistant/verify.py`, `assistant/agent.py`, `assistant/documents.py`):

| Rule | Example of what it stops |
| --- | --- |
| The quoted sentence itself must say the statement; a refusal needs a second look | A definition of surface runoff "proved" by a sentence about empirical models |
| A source line marked "not implemented" cannot describe the method | Upslope runoff described as if the project calculated it |
| If the check itself fails, the statement is not shown | Unchecked statements used to stay in the answer |
| The answer is compared with the question, and marked if it is not, or only partly, what was asked | "Which paint is best?" answered with general remarks about paint |
| Every equation must stand in a source with the same symbols, in the same order, with its brackets | "Ia × S = 0.2" instead of Ia = 0.2 S |
| If an equation is asked for, passages with a readable equation are kept | The formula of the 2023 study had dropped out after the NRCS handbook was added |

The last two rules were added after reading the live answers. They correct wrong equations that the first version still let through.

## 3. Live results

Real model (Qwen3.5-4B), new index of 253 passages, PostGIS. The questions are Basmala's evaluation questions, known development questions, and five new ones. They were used **for development**, so they are no longer an independent test. The confidential questions were not used. The table comes from the run before the two equation rules; after them, the equation questions and two of the unanswerable ones (U-3, N5) were run again.

| Questions | Result after the change |
| --- | --- |
| 8 off-topic | 7 declined. One (students at An-Najah University) asks which of two places is meant; no claim is made |
| 4 on topic, not in the data or documents | All say so or decline. Two add a true but unnecessary PCBS number |
| 5 new unanswerable ones | All say that it is not covered |
| Runoff equation (Arabic, English) | Correct, with the source |
| "What is surface runoff?" | Now correct, with the right sentence as source (before: an unrelated one) |

Document answers took on average 55 s instead of 49 s (the same 6 questions before and after).

**Still weak:**

- **Susceptibility and exposure (K-2):** the answer still gives its own meaning of "exposure" and quotes only a label. The project documents do not define the term as the project uses it. A short definition in the methodology would solve this; that is a team decision.
- **True sentences are sometimes lost.** For example, "dry floodproofing is not allowed in V zones" was removed once although the source says it.
- **Some answers stay incomplete.** The question on the consistency ratio gives the formula but not the value 0.052, because that passage is not found; the answer is marked. The reason for not averaging S (P-1) is not found either.
- **Forecast accuracy (N5):** the size of a model cell (7–9 km) is called "accuracy". The answer is marked as not answering the question.
- The same small model writes and checks. The rules lower the risk; they do not remove it. The quoted source text is therefore always shown.

Raw answers of every run, including the earlier versions: `benchmark/results/step2_unsupported_passages_2026-12-17/`.

## 4. Memory of the complete application

Zaina's laptop (13.9 GB memory, graphics card with 4 GB). Four questions in the real interface, through a browser: a scenario for one school, two document questions, and schools near a place. One measurement every 2 seconds.

| Part | Highest use |
| --- | --- |
| Ollama with Qwen3.5-4B | 2.9 GB, plus the graphics card |
| MCP server, with the embedding model | 0.8 GB (0.23 GB before the first document question, so the model and index need about 0.6 GB) |
| Interface with the assistant | 0.3 GB |
| PostgreSQL | under 0.1 GB |
| **Together** | **4.0 GB** |
| Graphics card | 3.9 of 4.0 GB |
| **Lowest free memory** | **4.7 GB** |

**Result:** the application fits. The graphics card is full, so no other program should use it during the discussion. With many other programs open, only 0.3 GB of memory was free at one moment earlier that day. Close browsers and editors before the presentation.

Limits: one laptop, one user, four questions. The numbers are the memory that is really in use; the programs reserve more. Raw data: `results/memory_2026-12-17/`.

## 5. pgvector

Basmala's loader was run up to the point where the database begins: 10 documents, 253 passages, 1,223 vectors of length 384, with the model revision `faf4aa42…`. After loading, her check compares the length and the value of every vector. It is ready for 384.

**Version:** her build script uses pgvector 1.0.0, released on 8 December. `docs/PGVECTOR_INSTALL_PROCEDURE.md` recommends 0.8.7, the last release of the older series. Both do what we need. **Decided later the same day (Zaina): 1.0.0, with the build that Basmala tested.**

## 6. Tests

| Version | Files | PostGIS, no fallback |
| --- | --- | --- |
| Project folder | 1001 of 1001 passed | 1001 of 1001 passed |
| Combined test folder | not repeated with the final code | 1049 passed, 7 skipped |

The 7 skipped tests need pgvector. `tests/test_unsupported_passages.py` is new. The simulated models in two existing test files were taught to answer the new checks; no existing expectation was changed.

## 7. For Basmala

1. The official index (253 passages): received. The index built here on Windows begins: `chunks.jsonl` `5e11227e9be0c45d`, `embeddings.npy` `6d4971c11604b748`, `window_owner.npy` `1910d3309683d711`.
2. pgvector: done. Version 1.0.0 was chosen, and the built package has arrived.
3. Please write the model revision into `index_meta.json` too. At the moment only the database stores it.
4. In the embedding report, replace "no significant difference" with "the sample is too small to show a difference".
5. The NRCS handbook has garbled formulas in its text and now fills the first places for equation questions. The assistant works around it.
