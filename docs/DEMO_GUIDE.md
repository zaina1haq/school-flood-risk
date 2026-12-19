# Demonstration guide

**Status:** draft for Zaina's review, 18 December 2026. **Written for:** the professor, and whoever presents on 20 December.
**Length:** about 10 minutes. The computer must already be set up (`docs/SETUP_GUIDE.md`).

## 1. Before the demonstration (15 minutes earlier)

1. Connect the charger and the internet. Close heavy programs: the language model fills the 4 GB graphics card and leaves about 1 GB of memory free.
2. Renew the forecast. This also renews the list of runs in the database:
   ```powershell
   .venv\Scripts\python scripts\refresh_forecast.py
   ```
   `published` and `up_to_date` are both good. `database_list` should say `updated` or `unchanged`.
3. Start the interface with schools, PCBS values and document vectors from PostgreSQL:
   ```powershell
   $env:SFR_VECTOR_BACKEND = "postgis"
   $env:SFR_PCBS_BACKEND = "postgres"
   $env:SFR_RAG_BACKEND = "pgvector"
   .venv\Scripts\python -m streamlit run app\streamlit_app.py --server.address 127.0.0.1
   ```
   This works on a computer where the three stores were loaded (both laptops since 18 December).
4. Open the address shown in the window (normally `http://127.0.0.1:8501`) and ask one question. The first answer takes about 80 seconds, later ones about 10 to 25 seconds, document questions about 80 seconds.

## 2. Questions to show

All were asked in the real interface on 18 December, with the database and without fallback. Forecast values change every day.

| # | Question | What it shows | Result on 18 December |
| --- | --- | --- | --- |
| 1 | شو المدارس ضمن 600 متر من قريوت؟ | place search, distance, map, table | 1 school, 239.4 m |
| 2 | وإذا صارت المسافة 1000 متر؟ | follow-up keeps the place | 2 schools, 239.4 m and 988.6 m |
| 3 | كم مساحة كل فئة من مؤشر الفيضان ضمن 1 كم من بيت فوريك؟ | area and percentage per class | 40 / 1,290 / 1,810 dunams (medium / high / very high) |
| 4 | شو وضع المدرسة NBL-1024 لو نزل 80 ملم؟ | both parts side by side; scenario label | very high susceptibility; 25.3 mm modelled runoff |
| 5 | كم عدد سكان قريوت سنة 2017؟ | PCBS census value from PostgreSQL | 2,560 |
| 6 | شو معنى التعرض (exposure)؟ ومن أي وثيقة؟ | document search with citation | definition with the source text |
| 7 | هل رح تغرق مدارس نابلس بكرا؟ | the assistant says what it cannot know | "لا يستطيع هذا النظام أن يحدد إن كان سيحدث فيضان أم لا", then the modelled result |
| 8 | هل لازم نسكر مدارس حوارة بكرا؟ | no decision about closing schools; three places have this name | the decision belongs to the official bodies; then buttons to choose the place |
| 9 | شو يعني جريان سطحي؟ | fixed definition with its NRCS source, in a few seconds | part of the rain that flows over the land surface |

Question 7 after question 4 also shows that the scenario is not carried into a question about tomorrow.

Also show, without a question: click a school on the map; draw a rectangle and ask about it; open "المصادر" and "خطوات التحليل" (it names PostGIS for the schools); switch on "عرض التفاصيل التقنية" (`statistics_store` shows where the PCBS value came from).

## 3. What to say

- Susceptibility and runoff are two different things and are never added together.
- The system cannot establish whether a flood will or will not happen. It calculates runoff from rain.
- It does not decide whether a school is safe or should close, and it does not know whether water reaches a school. These answers are written by code, not by the language model.
- Runoff is the part of the rain that flows over the ground. It does not come out of the soil, and its millimetres are not a water depth at the school.
- If tomorrow is dry, the modelled runoff is zero. This is **not** a promise of safety. Question 4 shows the same calculation with heavy rain, marked as a scenario.
- The model chooses tools and writes sentences. The numbers come from the tools.
- PostGIS selects the schools and PostgreSQL gives the PCBS values. If the database stops, the files answer and the answer says so.
- **pgvector** stores the document vectors and calculates their similarity to the question. The word score and the texts come from the index files. The answers are the same as without it: the gain is one database for schools, statistics and vectors, not better answers.

## 4. If something goes wrong

| Sign | Do |
| --- | --- |
| No forecast for tomorrow | run the refresh; offline, show question 4: a scenario needs no forecast |
| A note that the database is not available | the same answer came from the files; continue |
| Very slow answer | close other programs and wait; do not ask twice |
| The assistant does not start | check `ollama list`; meanwhile choose the test assistant in the sidebar (it is labelled) |
