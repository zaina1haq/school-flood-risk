# Assistant architecture (Step 9.1)

**Code:** `assistant/`. **Entry point:** `assistant.agent.answer(messages, selection=None, context=None) -> dict` (contract H9, section 5).
**Written for:** both team members, and the discussion. Model choice and measurements: `docs/MODEL_EVALUATION.md`.

## 1. Idea

A small local language model understands the question, chooses the tools and writes the Arabic sentences. **Code decides everything that must be exact.** A 4-billion-parameter model makes mistakes, so the system is built to catch them, record them and never hide them.

```mermaid
flowchart LR
  U[Question, map selection, context] --> A[Agent loop]
  A <--> M[Local model, Ollama]
  A --> G[Guard: is this call allowed?]
  G -->|rejected, with the reason| A
  G -->|unclear for the user| Q[One question to the user]
  G -->|allowed| T[MCP server: 13 read-only tools]
  T --> E[Evidence: facts with subject, unit, class, date]
  A --> C[Check of every sentence]
  E --> C
  C --> R[H9 answer: text, table, map, sources, limits, trace]
  T --> R
```

One agent, plain Python, no agent framework. The loop is short enough to read and explain, and every step is in the trace.

## 2. Modules

| Module | Task |
| --- | --- |
| `settings.py` | all settings, from `SFR_LLM_*` variables; refuses any host that is not this computer and any Ollama cloud model |
| `llm.py` | provider interface `ChatModel` (`chat`, `structured`, `describe`) and the Ollama adapter; no cloud provider exists |
| `mcp_client.py` | one real MCP stdio session; restart after a loss; time limits |
| `arabic.py` | distances, rain amounts and dates in the user's words ("نص كيلو", "بكرا", ٨٠٠) |
| `guard.py` | checks every tool call before it runs |
| `state.py` | conversation state, carried in `context` |
| `evidence.py` | facts of the results, and the check of the model's sentences |
| `documents.py` | bilingual document search and fusion |
| `verify.py` | second check of statements taken from documents |
| `compose.py` | table, map layers, sources, limitations, headline facts |
| `prompt.py` | the instructions (English; answers are in Arabic) |
| `agent.py` | the loop and the H9 answer |

## 3. What is checked

**Before a call (guard).** Unknown or misspelled argument names are rejected with a hint; the MCP server itself ignores them, so `distance_m` instead of `radius_m` would silently change the question. Distances, rain amounts, dates, ids, coordinates and place names must come from the user, the conversation or an earlier result. If a name fits several places, the user chooses, never the model. Map selections and the forecast run are inserted by code. Harmless repairs are made and listed in the trace.

**After the answer (evidence).** Each number must match a fact with the same topic, unit, school and class. Also checked: "all", "nearest", "farthest", ranges, dates, forecast / archived / scenario wording, claims of safety or of a coming flood, causes that no result states, and "no information" without a search. Sentences that fail are removed and listed in `technical.grounding.removed_sentences`. If the model's text lost the main facts, the agent adds them from the results under the heading "من نتائج الأدوات", so that it is visible who wrote what.

**Document answers.** The question is searched in Arabic and in technical English. The lists are merged by rank (reciprocal rank fusion, k = 60), duplicates by `chunk_id`; pages that are only a reference list are dropped. The index and its thresholds are unchanged. Every statement is then checked against its passage in a separate request: the model must copy the deciding words, and code checks that these words are in the passage. Formulas are compared symbol by symbol. Unsupported statements are removed; the quoted source text is shown.

**Added on 16 December after the model comparison** (measurements in `docs/MODEL_EVALUATION.md`, section 8):

| Where | Rule |
| --- | --- |
| Guard | A question word ("قديش") or an adjective ("مدرسة جديدة") is not a place name. A question about an area is not answered with a number of schools |
| Places | If the model overlooks or misspells the place, the agent looks up the words of the question in the gazetteer and names the place to the model. If an area tool needs a distance nobody asked about, the agent asks for the point itself. A statistic with a wrong place name is asked again with the user's word |
| Evidence | A distance or amount must stand beside its own school. A percentage must stay with its zone (within or beyond the school distance). A direction or governorate must come from a result. Names of people and Latin school names are written as in the data |
| Document search | A bilingual list of 29 technical terms adds one search with the exact English term, with double weight in the merged list. Five passages instead of four reach the model, and each excerpt keeps the sentences that judge, limit or list |
| Document check | "Acceptable" or "recommended" needs a source that says so; a source that judges against it is found by code. "Before / after" needs a source. Long lists are compared with the sentences that list things. The brackets of a formula must be those of the source. If half of a sentence is supported, that half stays. A statement under the wrong passage number gets the right one |
| "Not covered" | When the model says the documents do not cover the question, the passages are checked once more before this is shown |
| Correction | One more attempt by the model when a document statement is contradicted or nothing is left. Every such help is listed in `technical.grounding.assists` |

These rules contain no benchmark question, place or answer; a test checks this. They cost time: document questions need more requests to the model.

**Limits of these checks.** They read words and numbers, not full meaning. A correct sentence with unusual wording can be removed, and a wrong explanation without a number, name or forbidden phrase can pass. Tables, maps, sources and limitations do not depend on them.

## 4. Conversation state

- A follow-up keeps place, distance, date and scenario until the user changes them.
- The forecast run is pinned for the conversation, so that two answers do not mix two runs. It is released when the user asks for another day or newer data, switches to a scenario, or when the local day (Asia/Hebron) changes.
- When the agent asks a question (place, distance, rain), the waiting call is stored and completed by the button or the short reply.

## 5. Answer contract H9 (agent side: compatibility issues pending)

**Status, 16 December:** the agent development work is complete. The integrated system is not approved: Basmala's final contract (`docs/INTERFACE_CONTRACT.md` on branch `basmala`, `e7a4e48`) has rules that the agent does not yet meet (section 5.1).

Keys as in her contract `app/contract.py` on branch `basmala`: `status, text, options, layers, table, sources, limitations, technical, trace, context`. `tests/test_assistant_agent.py` checks the rules of her earlier proposal, not yet her final `validate_response`.

| Point | Agent behaviour |
| --- | --- |
| `selection` | `{"type":"point","lat","lon"}`, `{"type":"polygon","geometry"}` (EPSG:4326), `{"type":"school","school_id"}`; needed only with the question it belongs to, the agent remembers it |
| `status` | `ok`; `clarify` = one question, with `options` as buttons; `error` = technical failure, never "no risk" |
| `no_forecast` | `status = ok`, fixed text, and `options`. **To agree:** her interface shows `options` only for `clarify` |
| `limitations` | only the sentences that must be shown; the full list is in `technical.limitations_all` |
| `technical` | `crs`, `distance_method`, `forecast`, `scenario`, `grounding`, `documents`, `performance`, `results`, `model` |

### 5.1 Pending H9 compatibility issues

On 16 December, eight answers of the agent were passed to `validate_response` of her final contract, with the real MCP tools and a scripted model. **Two passed (missing distance, no forecast published) and six failed.** The six failures have three causes. None is fixed in this checkpoint.

| Answer checked | H9-1 | H9-2 | H9-3 |
| --- | --- | --- | --- |
| One school, tomorrow's forecast | fails | | |
| One school, scenario of 80 mm | fails | fails | |
| Schools near a place | fails | | |
| Schools of a governorate | fails | | |
| Document question | fails | | |
| One school, forecast for today (16 December) | fails | | fails |

| Issue | Cause | Planned correction |
| --- | --- | --- |
| **H9-1** `technical.limitation_keys` is not parallel to `limitations` | the agent shows only the mandatory sentences but lists the keys of all limitations; the sentence "no modelled runoff is not a guarantee of safety" has no key | one key per shown sentence, including `no_runoff_not_safe`; all keys move to a separate field beside `limitations_all` |
| **H9-2** the scenario label is not in the text | the contract requires the exact label "سيناريو افتراضي — ليس توقعاً"; the agent puts similar wording in the limitations | the agent adds the exact label to the text by code, not by the model |
| **H9-3** a forecast for today is treated as archived | the validator asks for `archived_forecast` whenever `targets_tomorrow` is false; the MCP tools report today's forecast as `forecast_today`, not as archived | **to agree with Basmala:** calling today's forecast archived would be wrong, so either the rule excludes `forecast_today` or a sentence for today is added |

The eight answers are a sample. Before her interface is connected, the tests must pass every type of answer through her final validator: point, polygon, class areas, PCBS, archived day, errors and follow-ups included. Her files are not changed from this side.

## 6. Security

Only the 13 read-only tools can be called. Text in documents, attributes and user messages is data: the passages are labelled as quoted material, and the checks in section 3 apply whatever the text says. Errors shown to the user contain no local path. Nothing is sent outside the computer.

## 7. Run it

```
.venv\Scripts\python -c "from assistant.agent import answer; print(answer([{'role':'user','content':'شو وضع NBL-1145 لو نزل 80 ملم؟'}])['text'])"
.venv\Scripts\python -m pytest tests/test_assistant_units.py tests/test_assistant_agent.py
.venv\Scripts\python -m benchmark.run benchmark/dev_questions.json --smoke
```

The interface should call `get_agent().warm_up()` once at the start: the first reading of the instructions and tools takes about 45 s, later questions reuse it.

## 8. Another provider later

A new provider is one class with the three methods of `ChatModel` and one line in `PROVIDERS`. Nothing else changes. It is deliberately not implemented: it needs the professor's permission and the team's approval.
