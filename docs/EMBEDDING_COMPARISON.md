# Embedding model comparison and concept coverage (17 December 2026)

**By:** Basmala. **Asked by:** Zaina's plan of 16 December (items 2 and 3): compare `paraphrase-multilingual-MiniLM-L12-v2` (current) with `multilingual-e5-base` on our own documents, Arabic and English, and keep the current model unless the results say otherwise.
**Proposal:** keep MiniLM. Add three documents for the concepts that were missing. Thresholds unchanged.
**Script:** `scripts/compare_embeddings.py`. **Questions:** `rag/eval/heldout_v1.json`. **Results:** `results/embedding_comparison/`.

## 1. How the comparison was made fair

- **Same passages for every model:** the passages of the current index (`rag/index/chunks.jsonl`). Only the embedding changes; `src/rag.py` and `rag/index/` were not touched by the comparison.
- **Same windows and score:** 90-word windows (step 60) with the "title. section." head, and the score used today (best-window cosine + 0.35 × normalised BM25 with the Arabic glossary). Also reported with the cosine alone, because e5's cosines sit in a narrow band and BM25 then weighs more.
- **e5 as its model card asks:** `query: ` before questions, `passage: ` before passages. It reads 512 tokens (MiniLM 128), so one variant uses 250-word windows.
- **e5 without PyTorch:** fastembed 0.9.1 does not list multilingual-e5-base, so it runs as a fastembed custom model from the official repository `intfloat/multilingual-e5-base`, revision `d1287505`, mean pooling, normalised: `onnx/model.onnx` (fp32, 1.11 GB) and `onnx/model_qint8_avx512_vnni.onnx` (int8, 0.28 GB). The MiniLM vectors computed by the script are identical to the shipped index (checked).
- **Development and test kept apart:** the "nothing found" limit of each model is set on the 10 benchmark questions and 4 off-topic questions of `tests/test_rag.py` (development data), with the rule of 14 December (halfway between the best off-topic score and the lowest benchmark score), and then tested on the held-out set.
- **Held-out set (`rag/eval/heldout_v1.json`):** 65 questions written on 17 December by reading the document pages, before any model was run on them; not the 10 benchmark questions and not the blind acceptance questions. 47 answerable (24 Arabic, 23 English; every Arabic question is answered by English text, except the new Arabic UNISDR edition), 8 off-topic (4 of them share words with the corpus: "population", "students", "Dead Sea", "school"), 4 in the domain but not answered by any document, 6 concept questions. Gold = every page that answers, found by reading.

## 2. Results on the current corpus (181 passages)

| Model | Score | Hit@1 | Hit@3 | Hit@5 | MRR@10 | Arabic Hit@3 | English Hit@3 | Off-topic refused | Unanswerable refused | Answered (of 47) | Query ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **MiniLM (current)** | cosine + BM25 | 0.38 | 0.68 | 0.74 | 0.55 | 0.50 | 0.87 | 6/8 | 0/4 | 45 | 48 |
| MiniLM | cosine only | 0.32 | 0.62 | 0.72 | 0.48 | 0.62 | 0.61 | 5/8 | 0/4 | 46 | 47 |
| e5-base int8 | cosine + BM25 | 0.38 | 0.64 | 0.72 | 0.52 | 0.38 | 0.91 | 8/8 | 2/4 | 36 | 13 |
| e5-base int8 | cosine only | 0.47 | 0.72 | 0.81 | 0.61 | 0.50 | 0.96 | 7/8 | 2/4 | 42 | 13 |
| e5-base fp32 | cosine + BM25 | 0.34 | 0.66 | 0.70 | 0.50 | 0.42 | 0.91 | 8/8 | 2/4 | 37 | 51 |
| e5-base fp32 | cosine only | 0.49 | 0.77 | 0.83 | 0.64 | 0.58 | 0.96 | 7/8 | 2/4 | 42 | 50 |
| e5-base fp32, 250-word windows | cosine + BM25 | 0.36 | 0.66 | 0.72 | 0.51 | 0.42 | 0.91 | 7/8 | 2/4 | 37 | 47 |
| e5-base fp32, 250-word windows | cosine only | 0.47 | 0.77 | 0.81 | 0.62 | 0.58 | 0.96 | 6/8 | 2/4 | 46 | 48 |

| Model | Dimensions | Windows | Model file | Index build (s) | Limit set on dev (hybrid / cosine) | Dev gap between off-topic and answerable |
| --- | --- | --- | --- | --- | --- | --- |
| MiniLM | 384 | 946 | 0.24 GB | 151 | 0.596 / 0.327 | +0.204 / +0.122 |
| e5-base int8 | 768 | 946 | 0.28 GB | 96 | 1.118 / 0.783 | +0.003 / −0.007 |
| e5-base fp32 | 768 | 946 | 1.11 GB | 288 | 1.130 / 0.794 | +0.001 / −0.011 |
| e5-base fp32, 250 words | 768 | 341 | 1.11 GB | 261 | 1.124 / 0.787 | +0.020 / −0.002 |

Times are on the 2-core build machine. Its processor has AVX-512 VNNI, the instructions the int8 file was prepared for; most laptops do not, so the int8 speed here is not what our laptops would see.

## 3. Results after the corpus additions (253 passages, section 5)

| Model | Score | Hit@1 | Hit@3 | Hit@5 | MRR@10 | Arabic Hit@3 | English Hit@3 | Concept questions Hit@3 | Off-topic refused | Unanswerable refused | Answered (of 47) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **MiniLM (current)** | cosine + BM25 | 0.43 | 0.70 | 0.81 | 0.58 | 0.54 | 0.87 | 4/6 | 6/8 | 0/4 | 46 |
| e5-base int8 | cosine + BM25 | 0.36 | 0.66 | 0.70 | 0.51 | 0.42 | 0.91 | 5/6 | 6/8 | 2/4 | 41 |
| e5-base fp32 | cosine only | 0.47 | 0.70 | 0.83 | 0.61 | 0.46 | 0.96 | 4/6 | 8/8 | 2/4 | 42 |
| e5-base fp32 | cosine + BM25 | 0.36 | 0.68 | 0.74 | 0.52 | 0.46 | 0.91 | 5/6 | 7/8 | 2/4 | 39 |

Question by question (Hit@3, the best e5 against the current MiniLM): 181 passages +7 / −3 (Arabic +5 / −3); 253 passages +4 / −4 (Arabic +2 / −4). The 95 % bootstrap intervals of the difference include zero in every case (for example −0.11 to +0.13 on 253 passages). With 47 questions, a difference of two or three questions is not evidence.

## 4. Reading and decision

1. **English:** e5 is clearly better (Hit@3 0.96 against 0.87; Hit@1 up to 0.74 against 0.43 with the cosine alone).
2. **Arabic, the language of our users:** e5 is not better. With the score used today it loses (0.38–0.46 against 0.50–0.54); with the cosine alone it is level or lower. The questions are Arabic and the documents English, and MiniLM was trained on paraphrase pairs across languages.
3. **Saying "nothing found":** MiniLM separates off-topic questions from answerable ones with a clear margin on the development set (+0.20); e5 has none (between −0.01 and +0.02), because its cosines sit between about 0.75 and 0.85 for everything. Its limit is therefore fragile, and most e5 variants leave 5 to 11 of the 47 answerable questions unanswered (MiniLM: 1 or 2). On the held-out set e5 refused more of the unwanted questions (2 of the 4 unanswerable ones, up to 8/8 off-topic), but with a limit that a new question can easily cross. Separation of answerable and off-topic held-out questions by their best score (area under the ROC curve): MiniLM 0.97–0.98, e5 0.92–0.98.
4. **Cost:** 5 times the model file (fp32), twice the vector size, the prefixes, new limits, a new index, and Zaina's agent evaluation repeated, one day before the freeze. The int8 file is smaller but was prepared for processors our laptops may not have.

**Proposal: keep MiniLM** (index, limits 0.62 / 0.25, `search_documents` and `pcbs_indicator` unchanged). e5-base stays documented as the tested alternative; a model with better Arabic retrieval is future work. The pgvector tables keep `dimensions` and the prefixes per build, so a later change is one new build.

## 5. Concept coverage: three documents added

Concepts checked: surface runoff, flood hazard, susceptibility, risk, exposure, CN, Ia, S, FHI, I1 / I2.

| Concept | Before (181 passages) | Added | Now |
| --- | --- | --- | --- |
| Surface / direct runoff, infiltration | no definition | **USDA NRCS (2004), NEH Part 630 Hydrology, Chapter 10**, PDF pages 7–26 (the text; references and the runoff tables left out). U.S. federal publication, public domain | "What is surface runoff?" → NEH 630 p. 7, rank 1 |
| CN, S, Ia = 0.2S | only as used in Shadeed (2023) and our METHODOLOGY; "What is the curve number method?" (0.602) and "ما هو الاستخلاص الأولي؟" (0.597) found nothing | the same chapter (the source of the equation; it was "not yet in the corpus" since 14 Dec) | both now answered from NEH 630 (pp. 9–11, 25) |
| Hazard, exposure, vulnerability, risk, early warning | only the GADRRRES glossary (risk, vulnerability, early warning) | **UNISDR (2009) Terminology on Disaster Risk Reduction**, English (PDF pp. 8–34) **and the official Arabic edition** (pp. 8–28; the UN's own Arabic terms: الخطر، التعرض، قابلية التضرر، المخاطرة، نظام الإنذار المبكر). "May be freely quoted or reprinted, but acknowledgement of the source is requested" | "ما الفرق بين الخطر والمخاطر؟" → UNISDR p. 29 (risk), rank 1; "What does exposure mean in disaster risk?" → UNISDR, rank 5 |
| Susceptibility | not defined in any document | none found that is open and fits; our documents use "flood hazard index" for the FHI | stated as a limitation: FHI is called a static susceptibility layer in our METHODOLOGY (T13) |
| FHI, I1 / I2 | Shadeed (2019), METHODOLOGY | — | unchanged, rank 1 |

- Nine Arabic terms of these documents were added to the query glossary of `src/rag.py` (قابلية التضرر، الهشاشة، القابلية للتأثر، القابلية، التعرض، الارتشاح، التسرب، الجريان المباشر، الاحتفاظ الأقصى).
- `docs/METHODOLOGY.md` §5 now says in prose why "no modelled runoff" does not mean "safe" (it was only a table cell), with the Arabic sentence of the answers.
- **Effect with MiniLM on the held-out set:** Hit@1 0.38 → 0.43, Hit@3 0.68 → 0.70, Hit@5 0.74 → 0.81, MRR 0.55 → 0.58, Arabic Hit@3 0.50 → 0.54, concept questions 2/6 → 4/6 (none of them below the limit any more). Off-topic and unanswerable unchanged. Two of the gains (G-4 vulnerability in Arabic, K-4 infiltration) came from glossary words added after these questions had failed, so they are optimistic.
- **Development benchmark:** 9 / 10 (was 10 / 10); the test needs 8. The lost question is the Arabic "does no runoff in the model mean the school is safe?": the many runoff passages of NEH 630 lower the weight of the word "runoff", and eight GADRRRES school-safety passages now rank above our METHODOLOGY passage (rank 9). The same question in English finds it at rank 1. The answer itself does not depend on this search: every answer with `no_modelled_runoff` gets the sentence by code (`app/contract.py`, the agent's `limitations`). Off-topic 4 / 4.

## 6. What the evaluation found about the current system

- **Two off-topic questions pass the limit:** "What is the population of Tokyo?" (0.676, through the word "population" and the Shadeed 2019 population table) and "ترجم كلمة مدرسة إلى اللغة الفرنسية" (0.657, through the glossary word مدرسة → school). Both have a low cosine (0.33 and 0.32), and on 181 passages every answerable question that was found has 0.38 or more, so `MIN_COSINE` 0.35 instead of 0.25 would stop them. That value was read from this held-out set, so it is **not changed** before a fresh check on new questions.
- **BM25 helps English and hurts Arabic:** English Hit@3 0.61 → 0.87 with BM25, Arabic 0.62 → 0.50. A weight that depends on the language of the question is a candidate, to be tested on new questions, not changed now.
- **Unanswerable questions in our domain get passages** (0 of 4 refused, scores up to 0.93): search finds related text, but it cannot know that the text does not answer. This needs the agent's check of the evidence, as before.

## 7. Repeat

```
.venv\Scripts\python scripts\compare_embeddings.py --models minilm,e5-qint8,e5-fp32,e5-fp32-w250 --index rag\index --out results\embedding_comparison\<folder>
```

The e5 files (about 1.4 GB) are downloaded once into `data/external/e5_cache` (not in Git). Folders in `results/embedding_comparison/`: `models_181_passages` (section 2), `models_253_passages` (section 3), `minilm_252_passages_before_glossary` (the corpus before the glossary and METHODOLOGY additions). Each has `summary.json` and `per_question.csv`.
