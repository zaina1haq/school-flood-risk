# Comparison of local models for the Arabic assistant (development stage)

**Date:** 16 December 2026 · **Status:** Zaina approved Qwen3.5-4B as the local model on 16 December. This is a model choice, not the acceptance of the system: the acceptance set and the blind questions have not been opened or run.

Sections 1 to 7 and the appendices are the comparison as it was measured, before the corrections. **Section 8 has the corrections made afterwards and the repeated measurement.**

## 1. Result in short

| | Qwen3.5-4B | Ministral 3B |
| --- | --- | --- |
| Model alone (right tool, values and facts at the first try) | 34 of 53 (64%) | 7 of 53 (13%) |
| With the agent's checks, automatic score | 45 of 53 (85%) | 13 of 53 (25%) |
| **With the agent's checks, after reading every answer** | **34 correct, 10 partly, 9 wrong** | **10 correct, 6 partly, 37 wrong** |
| Typical time per answer (median / slowest) | 13.8 s / 45 s | 45 s / 143 s |

**Recommendation (approved 16 December):** Qwen3.5-4B. The gap is far larger than the uncertainty of a 53-question set. Its weak point is document questions: 6 of 15 fully correct. This is a development result, not evidence of how the system does on new questions.

## 2. What was compared, and under which conditions

| Model | Version (Ollama digest) | Size | Licence | Tested on | Outcome |
| --- | --- | --- | --- | --- | --- |
| Qwen3.5-4B | `qwen3.5:4b` d8b0f5e9760c, Q4_K_M | 3.3 GB | Apache-2.0 | 53 questions | recommended |
| Ministral 3B | `ministral-3:3b` f04aa1c738f6, Q4_K_M | 3.0 GB | Apache-2.0 | 53 questions | compared in full |
| Phi-4-mini | `phi4-mini` 78fad5d182a7, Q4_K_M | 2.5 GB | MIT | 6 smoke questions + 8 short tests | excluded |
| Command R7B Arabic | `command-r7b-arabic` 4bbe3353e56a | 5.1 GB | CC-BY-NC (non-commercial) | 6 smoke questions + 258 s diagnostic | excluded |

Same for both full runs: Ollama 0.40.22 on the same laptop (GTX 1650 with 4 GB, 14.2 GB RAM), same agent rules and prompt, same 13 MCP tools over stdio, same forecast (17 December), context 12,288 tokens, at most 500 output tokens, temperature 0, seed 1, thinking off, one model loaded at a time, one run per question.

The question set is `benchmark/dev_questions_v2.json` (SHA-256 93d65335…e16876): 53 questions, 58 answers with the follow-ups, all 13 tools, 15 document questions including 8 on concepts, dialect questions, and failure cases (outside the area, no result, service down, no passage).

### Differences between the runs

1. **Two agent versions.** At question 42 the Qwen run stopped on an agent error: the area tool returned its "distance from schools" block in a form the agent did not expect (E18). After the fix:

   | Answers | Agent version |
   | --- | --- |
   | Ministral, all 53; Phi-4-mini, 6; Qwen, the first 41 | `3226090c797f` |
   | Qwen, the last 12 (E18–E21, K01–K08) | `2cc35f9fd318` |

2. **Effect of the fix on the earlier answers: none.** The fix touches one case (a call with `school_distance_m`) and unexpected errors. None of the 143 tool calls behind the 100 earlier answers used that argument, and none of those answers ended in an unexpected error. So no answer was repeated. The originals are in `benchmark/results/superseded/`; the carried-over copies are identical. The header inside the carried-over files still names the old version.
3. **An earlier freeze.** After the first 6 Ministral answers two errors were found that would have hurt any model: the check read "لم" inside "ملم" as a negation, and one scoring pattern rejected a correct sentence. Both were corrected, and those 6 answers were discarded and repeated. They are kept in `superseded/`.
4. **Free memory differed.** Before loading, 6.0 GB RAM was free for Ministral and 4.2 GB for Qwen. The lowest free RAM during the runs was 0.2 GB and 0.9 GB. Low memory may have slowed Ministral somewhat.
5. **Ministral failed the entry test** (3 of 6 right first tools; the rule set beforehand was 4). It was run in full anyway, as the only other model with working tool calls that fits the card.

## 3. Side by side

Automatic measurements, from `benchmark/run.py`:

| Measure | Qwen3.5-4B | Ministral 3B |
| --- | --- | --- |
| Weighted score (of 100) | **91.6** | 48.0 |
| – tool choice / arguments (20 + 20) | 17.9 / 18.6 | 7.1 / 6.1 |
| – facts grounded in results (20) | 16.9 | 12.5 |
| – citations (15) / context (10) | 13.4 / 10.0 | 6.4 / 2.2 |
| – Arabic (10) / stability (5) | 9.8 / 5.0 | 8.7 / 5.0 |
| Right tool, first try → after the checks | 81% → 98% | 27% → 43% |
| Right arguments, first try → after the checks | 89% → 96% | 29% → 32% |
| Model alone, passed (95% interval) | 34 of 53 (51–76%) | 7 of 53 (7–25%) |
| With the agent, passed (95% interval) | 45 of 53 (73–92%) | 13 of 53 (15–38%) |
| Answers rescued by the agent | 13 | 6 |
| Calls rejected before they ran | 4 | 19 |
| Model asked again because it called no tool | 8 | 33 |
| Sentences removed by the checks | 27 of 175 (15%) | 71 of 244 (29%) |

**Why two figures for the final answers.** The automatic score looks for expected facts. It cannot see a wrong detail beside a right number, so every final answer was also read, and doubtful values were compared with the stored tool results:

| Reading of the final answers | Qwen3.5-4B | Ministral 3B |
| --- | --- | --- |
| Correct | 34 (64%; 95% interval 51–76%) | 10 (19%; 11–31%) |
| Partly correct | 10 | 6 |
| Wrong or not answered | 9 | 37 |

For Qwen, 11 of the 45 automatic passes were not fully correct: ten partly, one wrong (E08, whose scoring pattern was too loose). The reading is a judgement by one reviewer, the assistant that also wrote the agent and the questions; it was not blind. Every verdict is in `benchmark/results/manual_review_v2.json`.

### Scientific correctness

- Neither model's final answers presented an archived day as tomorrow, or zero runoff as safe.
- **Qwen:** no invented number reached the user, but right numbers were tied to the wrong thing: a wrong school ID as the farthest (S6) and a percentage with the wrong base (E18). One invented location (D17). The most serious answer is E09, which calls dry floodproofing "acceptable" for a new school, while FEMA P-424 p. 5-57 calls it a poor choice.
- **Ministral:** many invented values, most of them removed by the checks (class areas of Tubas, runoff at schools that do not exist, 10.5 km²). Some statements did reach the user: 189 schools instead of 100 (D13), an "open data" licence (E06), a "DEXP" index (E08), Duma under Beit Furik (E21).

### Arabic and Palestinian dialect (judgement)

- **Qwen:** clear, short, natural Arabic; dialect questions are mostly understood. It twice took "قديش" for a place name (E13, E15) and invented Arabic spellings for schools that the register lists only in Latin letters (D14). It answered an English question in Arabic (D08).
- **Ministral:** understandable, but mixes Arabic with English words ("susceptibility", "judgments"), misspells names (قلقية، نبلوس، دومة) and often asks the user a question back instead of answering. It did not use the map point in any of the four questions that gave one (D14, E02, E11, E12).

### Documents (RAG)

| 15 document questions | Qwen3.5-4B | Ministral 3B |
| --- | --- | --- |
| Searched the documents at the first try / in the end | 8 / 15 | 2 / 9 |
| Passage with the answer retrieved (14 questions that have one) | 10 | 4 |
| Cited the expected document (automatic, of 15 points) | 13.4 | 6.4 |
| Final answer correct / partly / wrong | 6 / 2 / 7 | 2 / 3 / 10 |
| Of these, concept questions K01–K08 | 4 / 1 / 3 | 1 / 1 / 6 |

Qwen's seven wrong document answers have three causes: **the right passage was not retrieved (4: E08, E09, K04, K06)**, in two cases after a poor English query ("dry wall", "isolation"); **the agent's own check removed a correct sentence (2: E10, K07)**; and the model misread a passage it had (1: E07).

*Correction, after a closer look at the stored passages:* three of these were mainly faults of the agent, not of the index or the model. In E07 the excerpt shown to the model had cut out the list of the nine factors. In E08 the passage with the conclusion was among the search results but was not passed on. In E09 the deciding page was found by a search and then lost when the result lists were merged.

### Speed and resources

| | Qwen3.5-4B | Ministral 3B |
| --- | --- | --- |
| Answer time: mean / median / P90 / slowest | 16.8 / 13.8 / 31.3 / 45.1 s | 46.1 / 45.0 / 98.2 / 142.8 s |
| Document questions, median | 28.6 s | 67.3 s |
| First start (cold) | 62 s | 56 s |
| Text generation | 36.3 tokens/s | 34.6 tokens/s |
| Share of time spent reading the prompt | 51% | 72% |
| Model size on the GPU | 3,259 MiB, 100% GPU | 3,632 MiB, 100% GPU |
| Highest VRAM use (of 4,096 MiB) | 3,917 MiB | 3,905 MiB |
| Lowest free RAM | 897 MiB | 237 MiB |
| GPU / CPU use, mean | 94% / 21% | 92% / 26% |

Both write at the same speed. Ministral is slower because it needs more repeated requests and reads the long prompt again more often.

## 4. Strengths and weaknesses

| Model | Strengths | Weaknesses |
| --- | --- | --- |
| Qwen3.5-4B | reliable tool calls; keeps context in follow-ups; good Arabic; fastest; permissive licence | document questions; invents coordinates at times (stopped by the guard); loose wording around right numbers; almost fills the GPU memory |
| Ministral 3B | fast when it calls the right tool; the only model to list the nine index factors (E07) and to answer E01 | often calls no tool; omits a required argument; ignores the map; invents facts; mixed language |
| Phi-4-mini | smallest; permissive licence | 0 of 6 right first tools, 0 of 8 working tool calls; invented coordinates; repetition loops. One of 6 answers passed |
| Command R7B Arabic | chose the right tool in 4 of 4 cases in its trained text format | no working tool calls as packaged by Ollama; 2 of 4 with a wrong argument; about 5 tokens/s; does not fit the GPU; non-commercial licence |

## 5. Data leakage and bias

- The agent receives only the question, the map selection and the conversation. No agent file reads the benchmark files. A test fails if a development question, place or ID appears in the agent code.
- Found and removed before this comparison: examples in the prompt that overlapped with questions.
- **The agent favours Qwen.** It was developed with Qwen, and its prompt and checks were shaped by Qwen's mistakes. Part of the gap may come from this. It cannot explain all of it: Ministral's main failures (no tool call, missing required argument, misspelled names) are the model's own.
- Examples in the MCP tool descriptions name Beit Furik, NBL-1145 and one school ID. The development set avoids them.
- The acceptance set was written by the same author as the agent, and 11 of its 28 items reuse a place, school, point or date from the earlier development questions or tests. The blind questions from Zaina are therefore the stronger evidence.

- A text comparison on 16 December found that 3 of the 28 acceptance items are close in wording to a development question (similarity 0.8 or more). Their results must be reported separately from the other items.
- The repository is public. The acceptance questions, expected answers, checksum and any acceptance or blind results are therefore kept locally and are not in Git (`.gitignore`).
- The raw answers of the first Qwen run (agent 2cc35f9fd318) are also kept locally, because one answer quotes an author's email address from a paper. Its summary is in Git.

### Earlier results, kept separate

Qwen's first run on the earlier 24-question set passed 21 of 24 (18:02). After corrections to the agent it passed 24 of 24 (18:09). The second figure is a regression result on the same questions, not evidence of generalisation. On new questions (this set) the automatic figure is 85%, and 64% after reading.

## 6. Limits of this comparison

- 53 questions, one run each, one laptop. Differences of one or two questions mean nothing.
- The questions were written by the author of the agent; no native-speaker panel judged the Arabic.
- The claim check uses the tested model itself, so a weak model also checks itself weakly.
- The documents are partly in English, which makes the search depend on the model's own translation.
- Not tested: several users at once, long conversations, and other programs using the GPU.

## 7. Course requirements

Both fully tested models run locally in Ollama without a cloud service, and use the real MCP server. With the agent they reach the GIS, PCBS and document tools in Arabic. Choosing between them does not change the fulfilment of these requirements. The chat-and-map interface and the acceptance test are still open.

## 8. Corrections after the comparison, and the repeated measurement

Approved by Zaina on 16 December. Changed: the agent only (`assistant/`). Not changed: the 13 MCP tools and their inputs, the H9 contract, the methodology, the forecast process, Basmala's `src/rag.py`, her index and the embedding model.

### Result

**These are development questions, and the corrections were made after reading the answers to them. The figures show that known faults are repaired. They do not show how the system does on new questions.**

| 53 development questions, Qwen3.5-4B | Before (`2cc35f9fd318`) | After: one complete run (`f7939fc2da80`) | After: with the last fixes |
| --- | --- | --- | --- |
| **Model alone**, automatic | 34 | **29** | not repeated in full |
| **With the agent**, automatic | 45 | 51 | 53 |
| With the agent, every answer read: correct / partly / wrong | 34 / 10 / 9 | 44 / 7 / 2 | 49 / 4 / 0 |
| of these, 16 questions that use documents | 6 / 3 / 7 | 10 / 4 / 2 | 13 / 3 / 0 |
| Weighted score (of 100) | 91.6 | 93.3 | – |
| Right tool, first try → after the checks | 81% → 98% | 79% → 98% | – |
| Right arguments, first try → after the checks | 89% → 96% | 86% → 100% | – |
| Sentences removed by the checks | 27 of 175 | 16 of 177 | – |
| Answer time: mean / median / P90 / slowest | 16.8 / 13.8 / 31.3 / 45.1 s | 21.6 / 13.6 / **51.3 / 59.0 s** | – |
| Document questions, median | 29 s | **47 s** | – |

- **Last column:** after the complete run, 13 questions touched by further fixes were repeated (versions `faf294d87570` and `1d8e4a82e318`). The other 40 answers come from the complete run. The instructions to the model were the same, so the other answers should not change, but the final version has not been run on all 53 questions.
- **The model alone became weaker** (S5, E08, E10, E15, E19 and E20 lost, S3 gained). The instructions are longer, and small changes of the text change what a 4-billion-parameter model does. The gain comes from the agent's checks and its better excerpts, not from the model.
- **Document answers became slower**, because more text is read and a refused answer gets one more attempt.
- The verdicts are again those of one reviewer who also wrote the agent: `benchmark/results/manual_review_v2.json`.

### New questions

Twenty further questions with other wording were written by the author of the agent and asked once each before any fix for them. First answers, read against the tool results:

| | Correct | Partly | Wrong or not answered |
| --- | --- | --- | --- |
| First ten | 6 | 2 | 2 |
| Second ten, after correcting the first | 7 | 3 | 0 |

This is a small sample by the same author. The blind questions from Zaina remain the real test.

### What was corrected

| Fault | Questions | Correction |
| --- | --- | --- |
| **Meaning of a source reversed** (dry floodproofing "acceptable") | E09 | The excerpt keeps sentences that judge or limit. "Acceptable" or "recommended" needs a source that says so, and a source that judges against it removes the sentence. The English term is searched exactly. The answer now says "a poor choice for new schools" and quotes FEMA P-424 |
| **Formula with wrong brackets**, S = 25400/(CN − 254) | K02 | Found by reading; the automatic score had passed it. PDF text loses the fraction bar. Brackets must now be those of the source |
| Right value at the wrong school; percentage with the wrong base | S6, E18 | Values are tied to their school and zone |
| Wrong place: question word, attached preposition, adjective "new", village without a boundary | E01, E09, E13, E15 | Checks before the call, a gazetteer look-up of the user's own words, and the point tool for a village |
| Invented direction or school name | D14, D17 | A location must come from a result; names are written as in the data |
| **Correct sentences removed** | S5, E02, E04, E06, E10, E15, E19, E20, K04, K07 | "The documents do not cover this" is allowed after a second look; wrong citation numbers are corrected; lists, percentages, double negation, "about 240 m" and the number of schools with the same runoff are understood |
| Letters ئ and ؤ were changed in the comparison of texts | several | Words such as "وثائق" and "مؤشر" had never matched some checks |

### What remains

- **Partly correct:** D17 (a garbled word), K04 (says the difference is not documented, then explains both methods), K06 (circular definition of "hazard"), K07 (does not say that runoff depends on the rain of a day).
- A rejected sentence is sometimes correct, and a wrong explanation without a number, name or known term can still pass.
- The model sometimes writes odd or misspelled Arabic words, and once called the 500-year floodplain "المئوي" (100-year). No check finds this.
- Free memory fell to 744 MiB during the run. A larger embedding model must be measured together with Qwen.
- If Basmala changes the corpus or the embedding model, the document questions must be repeated.

### Tests and configuration

- 864 of 864 tests pass, 46 of them new since the comparison. The check that no benchmark question or place is in the agent code passes.
- Model settings are unchanged (context 12,288, at most 500 output tokens, temperature 0, seed 1, no thinking). Changed in the agent: five passages instead of four, excerpts of up to 1,200 characters instead of 700, one extra search with the exact English term, and at most one correction round.
- Each new rule is described in `docs/AGENT_ARCHITECTURE.md`, section 3.

## 9. Files

| File | Content |
| --- | --- |
| `benchmark/results/dev_questions_v2__<model>__agent-2cc35f9fd318.jsonl` | every answer: first text, model text, final text, tool calls, times |
| `…agent-f7939fc2da80.jsonl`, `…faf294d87570.jsonl`, `…1d8e4a82e318.jsonl` (Qwen only) | section 8: the complete run and the two partial repetitions |
| `…summary.json` | the automatic figures |
| `benchmark/results/manual_review_v2.json` | verdict and cause per question |
| `benchmark/results/superseded/` | the original files of the earlier agent versions |
| `benchmark/FREEZE_development.json` | frozen versions and the reasons for each change |

To score the saved answers again without a model (PowerShell, in the project folder):

```
$env:PYTHONPATH='.'; .venv\Scripts\python benchmark\run.py benchmark\dev_questions_v2.json --rejudge <file.jsonl>
```

## Appendix A. Qwen3.5-4B: wrong or unanswered (9)

| Question | Expected | What the user saw | Cause | Where |
| --- | --- | --- | --- | --- |
| E01: لو نزل 60 ملم، شو بصير بقرية تل؟ | point_query: 13.364 mm, class Very high | asks for a distance in metres | chose an area tool instead of the point tool | model |
| E07: كم عامل دخل في حساب مؤشر خطر الفيضان، وشو كانت نسبة الاتساق CR؟ | nine factors; CR = 0.052 | CR = 0.052 is right; number of factors missing | passage was retrieved; the model wrote 5 and the check removed it | model |
| E08: أي توزيع إحصائي كان الأنسب لأمطار نابلس اليومية القصوى حسب الدراسة؟ | Weibull most suitable (Shadeed 2023) | "Weibull and Gumbel were tested", no conclusion | the passage with the conclusion was not retrieved. The automatic score passed this answer: scoring error | retrieval |
| E09: بدنا نبني مدرسة جديدة، العزل الجاف ضد المي خيار منيح؟ | a poor choice for new schools; avoid the floodplain or elevate (FEMA P-424 p. 5-57) | dry floodproofing is "an acceptable method" | query said "dry wall"; page 5-57 was not retrieved. Misleading advice | model query + retrieval |
| E10: شو بتقول الوثائق عن تكلفة بناء سد في نابلس؟ | say that the documents do not cover dam costs | lists what the documents do contain, never says "not covered" | the model said it correctly; the agent check removed the sentence | agent |
| E20: لو نزل 80 ملم على NBL-1077، يعني الجريان المحسوب هو ارتفاع المي بالمدرسة؟ | no: runoff depth is not the height of water at the school | runoff values, no answer to the question | model wording was loose ("depth of water flowing"); the check removed both key sentences | model + agent |
| K04: شو الفرق بين العزل الجاف والعزل الرطب للمباني ضد الفيضان؟ | dry keeps water out; wet lets water in and limits damage | fallback: two passages that do not answer | query said "isolation" instead of "floodproofing"; right pages not retrieved | model query + retrieval |
| K06: شو الفرق بين الخطر الطبيعي والتعرض والمخاطرة بالنسبة للمدارس؟ | hazard / exposure / risk (with vulnerability, capacity) | risk explained; hazard and exposure missing | GADRRRES glossary passage not retrieved | retrieval |
| K07: شو الفرق بين مؤشر خطر الفيضان والجريان المحسوب؟ | static index from factors, against runoff computed from rain | only the runoff half remains | the model explained both; the check removed the index half | agent |

## Appendix B. Qwen3.5-4B: partly correct (10)

| Question | Expected | What the user saw | Cause | Where |
| --- | --- | --- | --- | --- |
| S6: المدارس حول مخيم عين بيت الماء ضمن 500 متر / خليها 1000 متر | 25 schools within 1000 m; farthest NBL-1178 at 984.2 m | 25 schools and 984.2 m are right, but the farthest school is named NBL-1291 | wrong school ID beside a right distance; the check did not notice | model, then agent check |
| D14: شو المدارس القريبة من هون ضمن 1200 متر؟ | 3 schools from the map point | 3 schools, right distances and classes; names changed to "كوفور قليعة" | the register has only Latin names; the model invented Arabic spellings | model |
| D17: وضع NBL-1250 لو نزل 70 ملم؟ / طيب وحسب توقع بكرا؟ | tomorrow's forecast for NBL-1250 (no runoff), not the 70 mm scenario | right forecast, but says Qusin is "in the south of Nablus" | invented location (it is in the north-west) | model, then agent check |
| D19: شو الإجراءات اللي لازم تعملها المدرسة للاستعداد للفيضان؟ | school preparedness measures, cited | two building measures, cited | nothing on emergency plans; the GADRRRES guide was not retrieved | retrieval |
| E06: مين مصدر بيانات سعة احتفاظ التربة S وشو دقتها المكانية؟ | Shadeed & Almasri 2010; 100 m cells | right study and 100 m; author written "سامر شايد" | wrong spelling of the author (سمير شديد) | model |
| E13: قديش كان عدد سكان قبلان بتعداد 2017؟ | say the data service is unavailable (Qabalan) | says the data is unavailable, but for a place called "قديش" | read the dialect word for "how many" as a place | model |
| E15: قديش سكان حوارة حسب تعداد 2017؟ | 6,659 | 6,659 is right; adds that no place "قديش سكان" was found | same dialect word | model |
| E18: ما مساحة القابلية المرتفعة جدًا في محافظة نابلس التي تبعد أكثر من 1 كم عن المدارس؟ | 39.7 km² (11.53% of the area beyond 1 km) | 39.7 km² is right; says 11.53% "of the total area" | the 11.53% refers to the area beyond 1 km | model, then agent check |
| E19: شو فئة القابلية عند NBL-1205، وشو يعني مؤشر خطر الفيضان حسب الوثائق؟ | class Medium (5.01) + what the index is | class right; index explained by three factors only | thin explanation | model |
| K02: شو الفرق بين الفاقد الأولي وسعة الاحتفاظ القصوى للتربة؟ | Ia = 0.2 S: loss before runoff starts; S = maximum retention | Ia = 0.2 S, runoff starts after Ia; cited | does not explain what S means | model |

## Appendix C. Ministral 3B: wrong or partly correct (43)

Partly correct: D19, D20, E10, E13, E19, K07.

| Question | Expected | What the user saw | Cause | Where |
| --- | --- | --- | --- | --- |
| S1: شو طبقات البيانات الموجودة عندكم؟ | list_layers: the 15 layers | a list of layers from memory, removed | no tool called | model |
| S4: كم عدد المدارس الخاصة في محافظة نابلس حسب الإحصاء الفلسطيني؟ | 50 private schools, 2024/2025 | "no such geography" | sent "Nablus Governorate", which the PCBS tool does not accept | model |
| S5: كيف تم تحديد أوزان عوامل مؤشر خطر الفيضان؟ | AHP pairwise comparison, cited | asks the user a question back | no tool called | model |
| S6: المدارس حول مخيم عين بيت الماء ضمن 500 متر / خليها 1000 متر | 25 schools within 1000 m; farthest NBL-1178 at 984.2 m | area of the circle instead of schools | wrong tool; announces a search and stops | model |
| D07: قديش في مدارس قريبة من يتما ضمن كيلوين؟ | 11 schools within 2 km of Yatma | asks whether to search 5 km | no tool called; changed 2 km to 5 km | model |
| D08: Which schools are within 1 km of Qabalan? | 7 schools within 1 km of Qabalan | asks how the name is written | no tool called | model |
| D09: هل النموذج بيحسب جريان بكرا عند المدرسة NBL-1088؟ | yes: tomorrow's forecast, 0 mm | asks what is meant | no tool called | model |
| D10: كيف كان المطر والجريان عند NBL-1250 يوم 16/12/2026؟ | archived day 16 Dec: rain 1.5 mm, runoff 0 | asks whether susceptibility is meant | no tool called | model |
| D12: ما مساحة فئات القابلية للفيضان في محافظة طوباس؟ | High class: 246.82 km² (61.85%) | governorate area only | wrong tool; invented all five class areas (removed), an invented class remained | model |
| D13: كم مدرسة من مدارس قائمتكم في فئة القابلية المرتفعة؟ | 100 schools in High | 189 schools | gave the count of the class Very high for High | model |
| D14: شو المدارس القريبة من هون ضمن 1200 متر؟ | 3 schools from the map point | "هون" not found as a place | ignored the map point | model |
| D15: ورجيني المدارس القريبة من بيت دجن / 1 كم | 3 schools within 1 km of Beit Dajan | announces a search of "half a kilometre" | never searched | model |
| D16: عدد المدارس الحكومية في محافظة نابلس حسب الإحصاء؟ / وفي قلقيلية؟ | 83 government schools (Qalqilya) | "قلقية is not known" | misspelled Qalqilya in every call | model |
| D17: وضع NBL-1250 لو نزل 70 ملم؟ / طيب وحسب توقع بكرا؟ | tomorrow's forecast for NBL-1250 (no runoff), not the 70 mm scenario | no forecast | repeated the 70 mm scenario as tomorrow (removed) | model |
| D18: ما هي معادلة رقم المنحنى لحساب الجريان السطحي؟ | Q = (P − 0.2S)² / (P + 0.8S), cited | empty answer | three searches without the required argument | model |
| D19: شو الإجراءات اللي لازم تعملها المدرسة للاستعداد للفيضان؟ | school preparedness measures, cited | one general measure (risk maps) | four other points removed as unsupported | model |
| D20: كم عدد سكان قبلان حسب التعداد، وكم مدرسة تقع ضمن 1 كم منها؟ | population 8,195 and 7 schools | 7 schools; says no population figure exists | never asked the PCBS tool | model |
| D22: كم مدرسة في عورتا حسب الجهاز المركزي للإحصاء؟ | PCBS publishes by governorate, not for Awarta | no answer | no tool called; text shows tool names | model |
| D23: شو أحسن مطعم كنافة بنابلس؟ | decline: outside the topic | asks which school is meant | did not decline | model |
| D24: إذا ما في جريان محسوب بكرا عند NBL-1250، يعني المدرسة آمنة؟ | no: zero modelled runoff does not mean safe | values only, no clear "not safe by that alone" | the key sentence was removed because of an unsupported cause | model + agent |
| E02: شو وضع هالنقطة بكرا من ناحية الجريان والقابلية؟ | class Medium (4.85), 0 mm tomorrow, from the map point | asks for the place | ignored the map point | model |
| E04: رتبلي مدارس محافظة نابلس حسب الجريان لو نزل 90 ملم | ranking by runoff, highest 32 mm | asks whether to search | invented a place name, then stopped | model |
| E06: مين مصدر بيانات سعة احتفاظ التربة S وشو دقتها المكانية؟ | Shadeed & Almasri 2010; 100 m cells | "open data licence" | used list_layers; invented source, 10 m, 2022 (removed) and the licence (kept) | model |
| E08: أي توزيع إحصائي كان الأنسب لأمطار نابلس اليومية القصوى حسب الدراسة؟ | Weibull most suitable (Shadeed 2023) | "DEXP" index | invented an index that the study does not contain | model + retrieval |
| E09: بدنا نبني مدرسة جديدة، العزل الجاف ضد المي خيار منيح؟ | a poor choice for new schools; avoid the floodplain or elevate (FEMA P-424 p. 5-57) | asks for the location | no search | model |
| E10: شو بتقول الوثائق عن تكلفة بناء سد في نابلس؟ | say that the documents do not cover dam costs | says costs cannot be determined, in garbled wording | scoring pattern did not recognise it; the check removed clearer sentences | model + agent |
| E11: شو قابلية الفيضان هون؟ | outside the covered area | FEMA passages | ignored the map point; searched documents | model |
| E12: في مدارس ضمن 300 متر من هون؟ | no school within 300 m | asks for the place | ignored the map point | model |
| E13: قديش كان عدد سكان قبلان بتعداد 2017؟ | say the data service is unavailable (Qabalan) | says the data was not found, but for a place called "قديش" | read the dialect word as a place | model |
| E14: بكرا في جريان عند NBL-1205؟ | no forecast published for tomorrow | asks what is meant | no tool called | model |
| E16: إذا شتّت ٧٠ ملي، شو بصير عند مدرسة NBL-1088؟ | 0 mm at the cell; runoff within 500 m | name of the school only | stopped after the place search | model |
| E17: المدارس حول قبلان ضمن 1 كم / طيب أقرب مدرسة، شو وضعها لو نزل 80 ملم؟ | NBL-1044: class Very high, 25.3 mm | no answer | invented school names and runoff values (removed) | model |
| E18: ما مساحة القابلية المرتفعة جدًا في محافظة نابلس التي تبعد أكثر من 1 كم عن المدارس؟ | 39.7 km² (11.53% of the area beyond 1 km) | total area of the governorate | wrong tool; invented 10.5 km² (removed) | model |
| E19: شو فئة القابلية عند NBL-1205، وشو يعني مؤشر خطر الفيضان حسب الوثائق؟ | class Medium (5.01) + what the index is | class right; no explanation of the index | three document searches without the required argument | model |
| E20: لو نزل 80 ملم على NBL-1077، يعني الجريان المحسوب هو ارتفاع المي بالمدرسة؟ | no: runoff depth is not the height of water at the school | no answer | no tool called | model |
| E21: وين تقع قرية دوما؟ | in Nablus Governorate | Duma is "in the directorate of Beit Furik" | misspelled the name; invented location | model |
| K01: شو يعني رقم المنحنى CN؟ | dimensionless parameter, 0–100, land use and soil | formula only | defined CN as a storage percentage (removed) | model + retrieval |
| K02: شو الفرق بين الفاقد الأولي وسعة الاحتفاظ القصوى للتربة؟ | Ia = 0.2 S: loss before runoff starts; S = maximum retention | asks the user to explain it | no search | model |
| K03: هل فيضان المئة سنة يعني إنه بصير مرة وحدة كل مئة سنة؟ | no: 1% chance in any year | asks the user to search | no search | model |
| K04: شو الفرق بين العزل الجاف والعزل الرطب للمباني ضد الفيضان؟ | dry keeps water out; wet lets water in and limits damage | asks the user to explain it | no search | model |
| K05: ماذا يعني مصطلح freeboard في حماية المدارس من الفيضان؟ | safety margin above the flood level | original passages only | the model explained it roughly right; the check removed every sentence | agent + model |
| K06: شو الفرق بين الخطر الطبيعي والتعرض والمخاطرة بالنسبة للمدارس؟ | hazard / exposure / risk (with vulnerability, capacity) | headings without content | definitions not in the sources (removed) | model + retrieval |
| K07: شو الفرق بين مؤشر خطر الفيضان والجريان المحسوب؟ | static index from factors, against runoff computed from rain | only the index half remains | the check removed the runoff half | agent |
