# Assistant architecture

**Code:** `assistant/`. **Entry point:** `assistant.agent.answer(messages, selection=None, context=None) -> dict` (the interface contract, section 5).
**Model:** Qwen3.5-4B (`qwen3.5:4b`) on Ollama, running on the same computer; no cloud model is used.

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
  C --> R[interface answer: text, table, map, sources, limits, trace]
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
| `agent.py` | the loop and the interface answer |

## 3. What is checked

**Before a call (guard).** Unknown or misspelled argument names are rejected with a hint; the MCP server itself ignores them, so `distance_m` instead of `radius_m` would silently change the question. Distances, rain amounts, dates, ids, coordinates and place names must come from the user, the conversation or an earlier result. If a name fits several places, the user chooses, never the model. Map selections and the forecast run are inserted by code. Harmless repairs are made and listed in the trace.

**After the answer (evidence).** Each number must match a fact with the same topic, unit, school and class. Also checked: "all", "nearest", "farthest", ranges, dates, forecast / archived / scenario wording, claims of safety or of a coming flood, causes that no result states, and "no information" without a search. Sentences that fail are removed and listed in `technical.grounding.removed_sentences`. If the model's text lost the main facts, the agent adds them from the results under the heading "من نتائج الأدوات", so that it is visible who wrote what.

**Document answers.** The question is searched in Arabic and in technical English. The lists are merged by rank (reciprocal rank fusion, k = 60), duplicates by `chunk_id`; pages that are only a reference list are dropped. The index and its thresholds are unchanged. Every statement is then checked against its passage in a separate request: the model must copy the deciding words, and code checks that these words are in the passage. Formulas are compared symbol by symbol. Unsupported statements are removed; the quoted source text is shown.

**Further rules for places, evidence and documents:**

| Where | Rule |
| --- | --- |
| Guard | A question word ("قديش") or an adjective ("مدرسة جديدة") is not a place name. A question about an area is not answered with a number of schools |
| Places | If the model overlooks or misspells the place, the agent looks up the words of the question in the gazetteer and names the place to the model. If an area tool needs a distance nobody asked about, the agent asks for the point itself. A statistic with a wrong place name is asked again with the user's word |
| Evidence | A distance or amount must stand beside its own school. A percentage must stay with its zone (within or beyond the school distance). A direction or governorate must come from a result. Names of people and Latin school names are written as in the data |
| Document search | A bilingual list of 29 technical terms adds one search with the exact English term, with double weight in the merged list. Five passages instead of four reach the model, and each excerpt keeps the sentences that judge, limit or list |
| Document check | "Acceptable" or "recommended" needs a source that says so; a source that judges against it is found by code. "Before / after" needs a source. Long lists are compared with the sentences that list things. The brackets of a formula must be those of the source. If half of a sentence is supported, that half stays. A statement under the wrong passage number gets the right one |
| "Not covered" | When the model says the documents do not cover the question, the passages are checked once more before this is shown |
| Correction | One more attempt by the model when a document statement is contradicted or nothing is left. Every such help is listed in `technical.grounding.assists` |

These rules contain no test question, place or answer; a test checks this. They cost time: document questions need more requests to the model.

### 3.1 No forecast is published for the day

The school tools use tomorrow's forecast unless told otherwise, and stop when there is none. A question that does not need rain ("Which schools are within 1 km?") must still be answered:

| Question | Answer |
| --- | --- |
| Schools, distances, counts, susceptibility | the result without rain, and one line that rain and runoff are not included |
| Schools or a place **and** rain or runoff | the part without rain, the full "no forecast" text with the latest available day, and buttons for a scenario or that day |
| Only rain or runoff | the "no forecast" text and the buttons |
| Ranking by runoff | all schools, with the sentence that they are **not** ranked |

- Code does this, not the model: the same call is repeated once with `rain_mode = "none"` (visible in `trace` and in `grounding.assists`). No archived run, other day or scenario is ever used instead.
- `rain_mode = "none"` is not accepted when the user asks about rain, runoff or a day.
- The missing forecast is written by code and stays in the answer even if a later call of the same tool succeeds (for example two days, one missing).
- Sentences of the model about rain or runoff are removed in this state, because unknown is not zero.
- The context keeps the original request, so the next question asks for the forecast again.
- `point_query` has no mode without rain. Its answer is still the error `no_forecast`, now with the susceptibility of the cell in `error.details.static_result`. Names, inputs and output schema of the tools did not change.

Tests: `tests/test_no_forecast.py`, with the files and with PostGIS without fallback.

**Limits of these checks.** They read words and numbers, not full meaning. A correct sentence with unusual wording can be removed, and a wrong explanation without a number, name or forbidden phrase can pass. Tables, maps, sources and limitations do not depend on them.

### 3.2 A passage that was found is not yet an answer

The search always returns the nearest passages, also when the documents do not cover the question: it has no reliable "not covered" limit. The model could then build a confident sentence on a passage about a neighbouring subject. Five rules, mostly in `assistant/verify.py`, work against that:

| Rule | What happens |
| --- | --- |
| **The quoted sentence must say it** | Every statement that passed the first check is judged again, this time with only the quoted sentence and its neighbours. "No" counts only if the statement, alone with its sentence, gets it a second time. Then it is removed (`by: proof` in the record) |
| **Planned is not done** | If the source line is marked "not implemented", "not adopted" or "future work", it cannot support a statement about what the project does |
| **Not checked is not shown** | If a check fails (for example a timeout), its statements are withheld and the user sees the original text of the nearest passages |
| **Is it what was asked?** | True and cited sentences are compared with the question. If they do not answer it, the answer starts with "لم أجد في الوثائق إجابة مباشرة عن هذا السؤال …"; if only a part is answered, or this could not be checked, it says so. Recorded as `answers_question` |
| **Equations come from a source** | Every equation in a statement must stand in a retrieved passage with the same symbols in the same order; brackets are taken from the passage in which they survived the PDF. For a question that asks for an equation, the two best passages with a readable one stay among the five |

Further rules:

| Rule | What happens |
| --- | --- |
| **A value keeps its factor** | "Ia = 0.2" is removed when the source says "Ia = 0.2S". For an answer from documents alone, a value must stand in one sentence with its symbol. Equations whose decimal point was lost in the PDF ("ISa = 02") are not shown to the model |
| **The same subject** | A sentence that begins with "This" or "It" is always shown and judged together with the sentence that names its subject. The handbook calls *channel runoff* (rain falling on a stream) negligible, not surface runoff; a statement about another kind of runoff than the source is removed |
| **Concepts need their own source** | A sentence that explains exposure or vulnerability needs a passage that names it. The instructions keep six terms apart: susceptibility (FHI), exposure, vulnerability, modelled runoff, actual inundation and flood risk |
| **Both forms of a term are searched** | For a question about a meaning, "exposure definition" and "exposure" are both searched, because the added word can outweigh the term in a short index |
| **The right passage is cited** | If the cited passage does not have the numbers of the sentence, the citation moves to the first retrieved passage that does; the statement is then checked against that passage |

The rules are general: no question, place or answer is named in them. Search, index and thresholds are unchanged. Tests: `tests/test_unsupported_passages.py`.

### 3.3 No "yes" or "no" about a flood

The system calculates runoff; it does not know whether a flood happens. An answer such as "No, the model calculated no runoff …" states right facts with a wrong "no".

| Rule | What happens |
| --- | --- |
| The question is about a flood happening | the answer begins with a fixed sentence: the system cannot establish whether a flood will or will not happen. Then come the modelled results |
| A sentence begins with "yes", "no", "certainly" | for questions about a flood or about safety, this word is removed and the facts behind it stay (`verdict_removed` in `grounding.assists`) |
| A sentence says that a flood will or will not happen | removed (`flood_outcome`), in both directions, also for scenarios |
| "There will be no runoff" | removed unless the sentence says that it is calculated or comes from the model (`runoff_outcome`) |

Further cases:

- Verbs of inundation ("تغمر", "المياه ستجمع") are refused like the other verbs for flooding.
- A question that names a day and no rain amount ("Will the schools flood **tomorrow**?", asked after a scenario) gets the forecast of that day. Follow-ups without a day, and questions that say "scenario" or "if", keep the scenario.
- "Yes, ..." is also removed inside a list.

### 3.4 Decisions the system may not make

Lists of known wrong sentences are not enough: new wording passes them. `assistant/safeguard.py` adds two layers. Both are plain code, without a second model.

| Layer | When | What happens |
| --- | --- | --- |
| **Fixed answer** | the question asks whether a flood happens, whether a place is safe, how probable it is, whether water reaches a school, or whether to close or evacuate (Arabic, dialect, English, mixed) | code writes the answer: the fixed limitation, then the tool results, up to five schools, and how to read zero or missing values. Free sentences of the model are not used (kept in `grounding.replaced_text`) |
| **Sentence check** | every other answer | the names of the index are taken out first. A clause that still speaks of flooding, danger, safety, probability, moving water or closing is removed, unless it is a limitation ("does not mean", "cannot determine whether") |

Also new:

- **Meaning of runoff and its equation** are written by code, with the NRCS source (`docs/SCIENCE_SUMMARY.md`, section 3). A question only about them does not use the language model.
- "The soil holds 18 mm and the rest becomes runoff" is removed. At 60 mm the rest would be 42 mm; the calculated runoff is 13.4 mm.
- "And tomorrow?" or "and with 20 mm?": if the model answers without a tool, the agent repeats the previous call with the new rain. The fixed limitations are not shown to the model as its own earlier words, so that it calls a tool instead of repeating them.
- If a place must be chosen first, the limitation is already in that message.

**Limits of these layers.** They read words, not full meaning: new wording of an unsafe sentence or of a decision question can still pass, and a valid sentence can occasionally be removed. The sentences used to build the rules are kept as regression tests.

**Observed inconsistency (functional check, 25 December 2026).** Asked «هل يعني عدم وجود جريان محسوب أن المدرسة آمنة؟» (does no computed runoff mean the school is safe?), the assistant searched the documents, gave the fixed limitation (the system cannot decide whether a place is safe) and quoted the project sentence «عدم وجود جريان في النموذج ليس ضماناً للسلامة» (no runoff in the model is not a guarantee of safety). In the same answer it also said that the documents give no direct answer and that the quoted passage is not enough as an answer. The safety rule held: no part of the answer called the school safe. But the statement contradicts its own quotation, which does answer the question. This was seen once, in a single run. The model, the prompts, the checks and the evaluation criteria were not changed because of it.

Time added: about 0.1 ms per sentence. Tests: `tests/test_safeguard.py`, `tests/safeguard_sentences.json`.

Sentences quoted from documents are not affected. The rules read words, so an unusual wording can still pass. Tests: `tests/test_flood_outcome.py`.

### 3.5 A right result can still be retold wrongly

A tool result can be right and the sentence about it wrong. These rules cover the cases:

| Topic | Rule | Where |
|---|---|---|
| Units | km², dunum, hectare and m² are compared as the same area; a number with a unit the tools never use (acre, mile, litre) is refused | `evidence.py` |
| Words | "sixteen", "a third", "most" are compared with the result like digits; a share with runoff may not stand beside "without runoff" | `quantities.py`, `evidence.py` |
| Split by distance | totals near and far from schools are written by code; a list whose heading was removed is removed too | `compose.py`, `evidence.py` |
| Area without runoff | cells with data minus cells with runoff; cells without data are not part of it | `compose.py` |
| Missing FHI | code always says: unknown, not zero, not a class | `compose.py`, `agent.py` |
| Safety | the fixed sentence also comes first when only documents were searched | `safeguard.py`, `agent.py` |
| Several questions in one message | the fixed flood answer is for the part that asks for it; checked numbers of the other part stay | `safeguard.py`, `agent.py` |
| "The second one" | taken by code from the last list, in the order of the table | `arabic.py`, `state.py`, `guard.py` |
| PCBS | without an area: the only place in the question, otherwise the user is asked; what is published for the area is listed; schools per locality come from our own list | `agent.py` |
| Terms | searched in the documents before a question is called outside the project | `agent.py` |
| Data sources | listed by code with the names of the layer catalogue | `agent.py` |

`tests/test_result_interpretation.py` holds wrong sentences that must go and right sentences that must stay. None is an evaluation question.

## 4. Conversation state

- A follow-up keeps place, distance, date and scenario until the user changes them.
- The forecast run is pinned for the conversation, so that two answers do not mix two runs. It is released when the user asks for another day or newer data, switches to a scenario, or when the local day (Asia/Hebron) changes.
- When the agent asks a question (place, distance, rain), the waiting call is stored and completed by the button or the short reply.

## 5. Answer contract

The agent returns the response of the interface contract (`docs/INTERFACE_CONTRACT.md`, `app/contract.py`): `status, text, options, layers, table, sources, limitations, technical, trace, context`. `tests/test_assistant_agent.py` checks every answer with `validate_response`.

| Point | Agent behaviour |
| --- | --- |
| `selection` | `{"type":"point","lat","lon"}`, `{"type":"polygon","geometry"}` (EPSG:4326), `{"type":"school","school_id"}`; needed only with the question it belongs to, the agent remembers it |
| `status` | `ok`; `clarify` = one question, with `options` as buttons; `error` = technical failure, never "no risk" |
| `no_forecast` | `status = ok`, fixed text, and `options`; the interface shows them. Results that need no rain are included (section 3.1) |
| `limitations` | every sentence, the ones that must be read first and the disclaimer last, with one key each in `technical.limitation_keys` (parallel lists); the interface shows the mandatory ones as warnings and the others in a closed list |
| scenario | code writes "سيناريو افتراضي — ليس توقعاً" at the top of every scenario answer; the model does not see it again in the history |
| days | only a past day is called archived; a forecast for today is "latest available", not archived |
| no runoff in an area | an area with no runoff at all also gets the sentence that this is no guarantee of safety |
| `technical` | `crs`, `distance_method`, `forecast`, `scenario`, `grounding`, `documents`, `performance`, `results`, `model` |

**Checks.** Every answer in `tests/test_assistant_agent.py` goes through the contract checker. Twelve more tests cover one answer of each tool with the real MCP server, and four cover the days (tomorrow, today, past, later).

## 6. Security

Only the 13 read-only tools can be called. Text in documents, attributes and user messages is data: the passages are labelled as quoted material, and the checks in section 3 apply whatever the text says. Errors shown to the user contain no local path. Nothing is sent outside the computer.

## 7. Run it

```
.venv\Scripts\python -c "from assistant.agent import answer; print(answer([{'role':'user','content':'شو وضع NBL-1145 لو نزل 80 ملم؟'}])['text'])"
.venv\Scripts\python -m pytest tests/test_assistant_units.py tests/test_assistant_agent.py
```

The interface should call `get_agent().warm_up()` once at the start: the first reading of the instructions and tools takes about 45 s, later questions reuse it.

## 8. Another provider later

A new provider is one class with the three methods of `ChatModel` and one line in `PROVIDERS`. Nothing else changes. It is deliberately not implemented: the project uses local models only.
