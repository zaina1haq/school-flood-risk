"""Bilingual glossary: one plain explanation per technical term.

Why this file exists
--------------------
The final users are parents, students and school staff. They must never need to know what
FHI, S, Ia, Q or I2 mean. Every tool result therefore carries, for each field it returns,
a short plain explanation in English and Arabic taken from THIS table, so that

- the future AI agent explains every value with the same words every time, and
- the website can show a simple label next to a technical value.

The technical names stay in the results (scientific traceability); this table only adds
plain-language descriptions. Changing a text here changes it in every tool.
"""
from __future__ import annotations

# term -> name / plain explanation in English and Arabic, and the unit (None = no unit)
TERMS: dict[str, dict] = {
    "fhi": {
        "name_en": "Flood Hazard Index (FHI)",
        "name_ar": "مؤشر خطر الفيضان",
        "plain_en": "A long-term score (about 1.8 to 7.5) of how prone a place is to flooding, "
                    "from terrain, soil, land use and rainfall climate (Shadeed 2019). "
                    "It does not change from day to day.",
        "plain_ar": "درجة طويلة الأمد (من 1.8 تقريبًا إلى 7.5) تبيّن مدى قابلية المكان للتعرض للفيضان، "
                    "محسوبة من التضاريس والتربة واستخدام الأراضي ومناخ الأمطار (شديد 2019). "
                    "لا تتغير من يوم إلى آخر.",
        "unit": None,
    },
    "fhi_class": {
        "name_en": "Flood susceptibility class",
        "name_ar": "فئة القابلية للتعرض للفيضان",
        "plain_en": "The FHI grouped into five classes: Very low, Low, Medium, High, Very high. "
                    "It describes the place in general, not what will happen on a given day.",
        "plain_ar": "تصنيف مؤشر الخطر في خمس فئات: منخفضة جدًا، منخفضة، متوسطة، مرتفعة، مرتفعة جدًا. "
                    "تصف المكان بشكل عام، لا ما سيحدث في يوم محدد.",
        "unit": None,
    },
    "S_mm": {
        "name_en": "Soil water storage (S)",
        "name_ar": "قدرة التربة على حجز الماء",
        "plain_en": "How much rain the ground can soak up at most, in millimetres. "
                    "Low values (rock, built-up land) mean water runs off quickly.",
        "plain_ar": "أقصى كمية من المطر يمكن للأرض امتصاصها، بالمليمتر. "
                    "القيم المنخفضة (صخر، مناطق مبنية) تعني أن الماء يجري على السطح بسرعة.",
        "unit": "mm",
    },
    "Ia_mm": {
        "name_en": "Initial abstraction before runoff starts (Ia)",
        "name_ar": "الفاقد الأولي قبل بدء الجريان (Ia)",
        "plain_en": "The rain that does not become runoff at the start: early infiltration into the soil, interception "
                    "by plants and water kept in small surface depressions (Ia = 0.2 × S). Runoff is modelled only "
                    "when the day's rain is larger than this.",
        "plain_ar": "كمية المطر التي لا تصبح جريانًا في البداية: ما يتسرّب في التربة، وما يعلق بالنبات، وما يتجمّع في "
                    "الحفر الصغيرة على سطح الأرض (Ia = 0.2 × S). لا يُحسب جريان إلا إذا كان مطر اليوم أكبر من هذه الكمية.",
        "unit": "mm",
    },
    "R_mm": {
        "name_en": "Rainfall (R)",
        "name_ar": "كمية المطر",
        "plain_en": "Rain expected during one whole local day (forecast) or chosen by the user "
                    "(hypothetical scenario), in millimetres.",
        "plain_ar": "كمية المطر المتوقعة خلال يوم محلي كامل (توقع جوي) أو التي يختارها المستخدم "
                    "(سيناريو افتراضي)، بالمليمتر.",
        "unit": "mm",
    },
    "Q_mm": {
        "name_en": "Modelled runoff (Q)",
        "name_ar": "الجريان السطحي المحسوب",
        "plain_en": "Water that the model says would run off the surface instead of soaking in, "
                    "in millimetres (SCS-CN method). 0 means the model generates no runoff here; "
                    "it is not a guarantee of safety.",
        "plain_ar": "كمية الماء التي يقدّر النموذج أنها تجري على السطح بدل أن تتسرب في التربة، "
                    "بالمليمتر (طريقة SCS-CN). القيمة 0 تعني أن النموذج لا يحسب جريانًا هنا، "
                    "وهذا ليس ضمانًا للسلامة.",
        "unit": "mm",
    },
    "R_minus_Ia_mm": {
        "name_en": "Rain above the initial abstraction (R − Ia)",
        "name_ar": "المطر الزائد عن الفاقد الأولي (R − Ia)",
        "plain_en": "How far the rain is above (positive) or below (negative) the initial "
                    "abstraction. Negative means no modelled runoff.",
        "plain_ar": "الفرق بين المطر والفاقد الأولي: موجب يعني أن المطر أكبر منها، "
                    "وسالب يعني أنه أقل منها فلا يُحسب جريان.",
        "unit": "mm",
    },
    "runoff_status": {
        "name_en": "Modelled runoff situation",
        "name_ar": "حالة الجريان المحسوب",
        "plain_en": "A factual description of the model result for one school: runoff at the school, "
                    "runoff only nearby (within 500 m), no modelled runoff, or not enough data. "
                    "It is not a warning level.",
        "plain_ar": "وصف واقعي لنتيجة النموذج عند مدرسة: جريان عند المدرسة، أو جريان قريب فقط "
                    "(ضمن 500 م)، أو لا جريان محسوب، أو بيانات غير كافية. ليست درجة إنذار.",
        "unit": None,
    },
    "neighbourhood": {
        "name_en": "Surroundings within 250 m / 500 m (I2)",
        "name_ar": "المحيط ضمن 250 م / 500 م",
        "plain_en": "The 100 m cells whose centre lies within 250 m (21 cells) or 500 m (81 cells) "
                    "of the school's cell. Runoff 'generated within' this distance; the model does "
                    "not say the water flows to the school.",
        "plain_ar": "خلايا الشبكة (100 م) التي يقع مركزها ضمن 250 م (21 خلية) أو 500 م (81 خلية) "
                    "من خلية المدرسة. الجريان «المتولد ضمن» هذه المسافة؛ النموذج لا يقول إن الماء "
                    "يصل إلى المدرسة.",
        "unit": None,
    },
    "coverage": {
        "name_en": "Data coverage",
        "name_ar": "تغطية البيانات",
        "plain_en": "The share of cells that have data. Below 50 % no statistics are given.",
        "plain_ar": "نسبة الخلايا التي تتوفر لها بيانات. إذا كانت أقل من 50% لا تُعطى إحصاءات.",
        "unit": "%",
    },
    "area_m2": {"name_en": "Area", "name_ar": "المساحة",
                "plain_en": "Area in square metres.", "plain_ar": "المساحة بالمتر المربع.", "unit": "m²"},
    "area_dunum": {"name_en": "Area", "name_ar": "المساحة",
                   "plain_en": "Area in dunums (1 dunum = 1,000 m²).",
                   "plain_ar": "المساحة بالدونم (الدونم = 1000 م²).", "unit": "dunum"},
    "area_km2": {"name_en": "Area", "name_ar": "المساحة",
                 "plain_en": "Area in square kilometres.", "plain_ar": "المساحة بالكيلومتر المربع.",
                 "unit": "km²"},
    "pct_of_valid_area": {
        "name_en": "Share of the area with data", "name_ar": "النسبة من المساحة ذات البيانات",
        "plain_en": "Percentage of the part of the study area that has data.",
        "plain_ar": "النسبة المئوية من جزء منطقة الدراسة الذي تتوفر له بيانات.", "unit": "%"},
    "distance_m": {"name_en": "Straight-line distance", "name_ar": "المسافة المستقيمة",
                   "plain_en": "Distance in a straight line (not along roads), in metres.",
                   "plain_ar": "المسافة بخط مستقيم (وليس عبر الطرق)، بالمتر.", "unit": "m"},
    "runoff_volume_m3": {
        "name_en": "Modelled runoff volume", "name_ar": "حجم الجريان المحسوب",
        "plain_en": "Total modelled runoff water in the area, in cubic metres "
                    "(1 mm on one 100 m cell = 10 m³).",
        "plain_ar": "مجموع ماء الجريان المحسوب في المنطقة، بالمتر المكعب "
                    "(1 مم على خلية 100 م = 10 م³).", "unit": "m³"},
    "forecast_freshness": {
        "name_en": "Forecast date and freshness", "name_ar": "تاريخ التوقع وحداثته",
        "plain_en": "Which day the rainfall forecast is for, and whether it is tomorrow's forecast "
                    "or an older, archived one.",
        "plain_ar": "اليوم الذي يخصه توقع المطر، وهل هو توقع الغد أم توقع أقدم مؤرشف.", "unit": None},
    "scenario": {
        "name_en": "Hypothetical scenario", "name_ar": "سيناريو افتراضي",
        "plain_en": "The same rain amount on every cell, chosen by the user to explore 'what if'. "
                    "It is not a forecast.",
        "plain_ar": "كمية مطر واحدة على كل الخلايا يختارها المستخدم لاستكشاف «ماذا لو». ليست توقعًا جويًا.",
        "unit": "mm"},
    "cell": {
        "name_en": "Grid cell", "name_ar": "خلية الشبكة",
        "plain_en": "The 100 m × 100 m square of the master grid that contains the point.",
        "plain_ar": "المربع 100 م × 100 م من الشبكة الأساسية الذي تقع فيه النقطة.", "unit": None},
    "governorate": {"name_en": "Governorate", "name_ar": "المحافظة",
                    "plain_en": "Administrative governorate (official COD-AB boundary).",
                    "plain_ar": "المحافظة الإدارية (حدود رسمية من COD-AB).", "unit": None},
    "named_point": {
        "name_en": "Named point (not a boundary)", "name_ar": "نقطة مسماة (ليست حدودًا)",
        "plain_en": "A place known only by one point (for example a village centre). It has no "
                    "boundary; to analyse an area around it, a distance must be chosen.",
        "plain_ar": "مكان معروف بنقطة واحدة فقط (مثل مركز قرية)، وليس له حدود؛ "
                    "لتحليل منطقة حوله يجب اختيار مسافة.", "unit": None},
}


def describe(fields) -> dict:
    """Plain descriptions for the given field names (unknown names are skipped, never invented)."""
    out = {}
    for f in fields:
        t = TERMS.get(f)
        if t:
            out[f] = {k: t[k] for k in ("name_en", "name_ar", "plain_en", "plain_ar", "unit")}
    return out
