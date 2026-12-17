# Decision: embedding model for the document search

**Written for:** the project team and the course examiners.
**Decided by:** Zaina, 17 December 2026. **Measurements:** Basmala, commit `28fab5e`.

## Decision

The final version keeps **Multilingual MiniLM with the existing hybrid search** (meaning of the text plus BM25 word search).

This is a **practical engineering decision**. It rests on three things: the current Arabic search results, the hardware of the project laptops, and the project deadline. It is **not** proof that MiniLM is the better model in general. It also does not say that the difference between the models is statistically insignificant: the sample is too small to show that.

No further comparison is made and no other embedding model is added.

## Exact configuration to keep

| Item | Value |
| --- | --- |
| Model | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` |
| Build that is used | `Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q`, file `model_optimized.onnx` |
| Revision | `faf4aa4225822f3bc6376869cb1164e8e3feedd0` |
| Library | fastembed 0.9.1, on the processor |
| Vector length | 384 |
| Longest input | 128 tokens; no prefix for questions or passages |
| Text windows | 90 words, a new one every 60 words |
| BM25 weight | 0.35 |
| Limits for "no match" | score 0.62, cosine 0.25 |
| Index | 253 passages, 1,223 windows, 10 documents |

## What was measured

65 questions on the index of 253 passages: 47 that the documents answer (24 Arabic, 23 English), 8 off-topic, 4 on the topic but not in the documents, and 6 about concepts.

| | MiniLM + BM25 (kept) | E5, vectors only | E5 + BM25 |
| --- | --- | --- | --- |
| Right passage first, all | 0.43 | 0.47 | 0.36 |
| Right passage in the first 3, all | 0.70 | 0.70 | 0.68 |
| Right passage in the first 5, all | 0.81 | 0.83 | 0.74 |
| **Arabic:** first / first 3 / first 5 | **0.38 / 0.54 / 0.67** | 0.21 / 0.46 / 0.71 | – |
| **English:** first / first 3 / first 5 | 0.48 / 0.87 / 0.96 | **0.74 / 0.96 / 0.96** | – |
| Off-topic questions refused | 6 of 8 | 8 of 8 | 7 of 8 |
| On-topic but unanswerable refused | **0 of 4** | 2 of 4 | 2 of 4 |
| Answerable questions answered | 46 of 47 | 42 of 47 | 39 of 47 |

E5 alone was clearly better for English questions and better at refusing. The users of this project ask in Arabic, and there MiniLM put the right passage first more often.

The raw results are unchanged, on Basmala's branch: `results/embedding_comparison/` (one row per question, and summaries) and her report `EMBEDDING_COMPARISON.md`.

## Limitations

1. **The comparison favours MiniLM with BM25.** The weight 0.35 was tuned for MiniLM only. E5 was tested with the same weight, not with its own.
2. **The limits for "no match"** were set on 14 development questions only.
3. **The glossary overlaps with the test.** Terms were added after two of the test questions (G-4 and K-4) had failed, so those two are no longer independent.
4. **The sample is small:** 47 answerable questions, 24 of them Arabic. One question changes an Arabic score by 4 points.
5. **Memory was not measured at the same time for the two models.** The memory of the complete application with MiniLM was measured later (`docs/STEP2_REPORT_2026-12-17.md`). There is no such measurement for E5.
6. MiniLM was evaluated on 1,221 windows; the final index has 1,223.
7. The exact revision of MiniLM was not written in the report, and the script does not enforce the revision of E5.
8. Search times come from another computer. The test measures whether the right passage is found, not whether the final answer is right.

## Consequence for the assistant

The search **never refuses** questions that are on the topic but not in the documents (0 of 4). It always returns the nearest passages. So the assistant has to notice this itself. The protection is described in `docs/AGENT_ARCHITECTURE.md`, section 3.2.
