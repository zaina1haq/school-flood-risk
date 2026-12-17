# Three scientific corrections of the assistant (17 December 2026, night)

**Written for:** the project team and the examiners. Approved by Zaina on 17 December.

## What was wrong

| # | Wrong statement the assistant could make | What the source says |
| --- | --- | --- |
| 1 | "ISa = 0.2" or "Ia = 0.2" | NRCS NEH 630 ch. 10, eq. 10-10: **Ia = 0.2 S**. The PDF text reads "ISa = 02": the decimal point and the layout were lost |
| 2 | "Surface runoff is generally negligible in floods" | The handbook says this of **channel runoff** (rain that falls on a flowing stream). Surface runoff (overland flow) is the runoff the curve number equation is made for |
| 3 | Exposure confused with FHI, or "calculated when it rains"; the definition not found | UNISDR (2009) terminology, PDF page 19 (Arabic edition page 16): exposure = people, property, systems or other elements present in hazard zones that are thereby subject to potential losses |

## Causes and corrections

The causes were in grounding and retrieval, not in single questions. No question or answer is written into the code.

1. **Damaged equations are hidden from the model.** A number that starts with 0 and another digit ("02") means that the PDF
   lost a decimal point; the equation around it is replaced by "(equation not readable in the PDF text)". A value without the
   factor that the source gives ("Ia = 0.2" where the source has "Ia = 0.2S") is removed. In an answer from documents alone,
   a value must stand in one sentence with its symbol. The excerpt keeps a sentence that relates the question's symbols.
2. **A sentence is never read without its subject.** "This type of runoff is negligible" is always shown and judged with the
   sentence that names it ("Channel runoff occurs when rain falls on a flowing stream"). A statement about another kind of
   runoff than the source (direct, channel, subsurface, surface) is removed.
3. **Exposure.** For a question about a meaning, the bare term is searched besides "term definition". A sentence that
   explains exposure or vulnerability needs a quoted passage that names it. "التعرض (FHI)" loses the bracket. The
   instructions no longer describe the project as "flood exposure" screening, and keep six terms apart: susceptibility
   (FHI), exposure, vulnerability, modelled runoff, actual inundation and flood risk.
4. **Citations.** A citation moves to the first retrieved passage that has the numbers of the sentence ("20%" also matches
   0.2); the statement is then checked against that passage. A definition sentence for every term of a question about
   meaning counts as a direct answer.

Search settings, index, thresholds, MCP tools and the H9 contract are unchanged.

## Checks

- 31 new regression tests in `tests/test_unsupported_passages.py`; the whole suite passes (1031 tests, files store).
- Live development answers: `benchmark/results/step3_corrections_2026-12-17/`. After the corrections, exposure is
  defined from the UN source and kept apart from vulnerability and risk; the negligible statement is removed with the
  channel-runoff sentence as the reason; Ia = 0.2 S is given correctly where the right passage is cited.

## Limits that remain

- The checks are stricter, so some right sentences are removed as well (for example a correct sentence on channel runoff
  whose model quote was from the neighbouring sentence). The answer is then shorter or marked as partial.
- A question whose answer needs reasoning across passages can still end with "not a direct answer".
- One answer (FHI and exposure) said the sources do not explain FHI, although the project methodology does. It made no
  wrong scientific statement, but it is not helpful.
- These are development questions; the independent test is still the frozen acceptance and blind evaluation.
