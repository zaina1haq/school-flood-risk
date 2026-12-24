"""Evidence: what the tools really returned, and the check of the model's sentences against it.

A number that appears somewhere in a result does not prove a sentence. Each fact therefore keeps its subject
(which school or place), its topic (rain, runoff, distance, ...), its unit, and for counts the class or status it
belongs to. A sentence passes only if every number in it matches a fact with a compatible topic, unit, subject
and group, its dates are dates of the results, and it makes no forbidden claim (safety, flood probability,
flood depth, a scenario called a forecast).

Limits of this check, stated honestly: it reads words and numbers, not full meaning. It can drop a correct
sentence with unusual wording, and it cannot judge a wrong explanation that contains no number, name or
forbidden claim. Numbers, tables, map layers, sources and limitations shown by the interface do not depend on it:
they are built by code from the results (assistant/compose.py).
"""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field

from assistant import quantities, safeguard
from assistant.arabic import digits, month_dates, plain

CLASS_AR = {"very low": "منخفضه جدا", "low": "منخفضه", "medium": "متوسطه", "high": "مرتفعه", "very high": "مرتفعه جدا"}
CLASS_NO = {1: "very low", 2: "low", 3: "medium", 4: "high", 5: "very high"}
STATUS_WORDS = {"runoff_at_school": ("جريان محسوب هنا", "عند المدرسه", "في موقع"), "runoff_nearby": ("قريب", "بالقرب"),
                "no_modelled_runoff": ("لا جريان", "بدون جريان", "عدم وجود جريان", "لا يوجد جريان", "لا يحسب"),
                "insufficient_data": ("غير كاف", "بيانات ناقصه")}


@dataclass(frozen=True)
class Fact:
    value: float
    topic: str                    # rain | runoff | ia | fhi | distance | area | share | volume | count | statistic | meta
    unit: str | None = None       # mm | m | km2 | dunum | % | m3 | None
    subject: str | None = None    # school id, or None = the whole result
    group: str | None = None      # counts: class or status
    key: str = ""


@dataclass
class Evidence:
    facts: list[Fact] = field(default_factory=list)
    dates: set = field(default_factory=set)             # ISO days that belong to the results
    years: set = field(default_factory=set)             # 2015, 2017, 2024/2025 ...
    subjects: dict = field(default_factory=dict)        # normalised name -> school id
    modes: set = field(default_factory=set)             # forecast | archived | scenario
    statuses: list = field(default_factory=list)        # runoff statuses of single results
    classes: dict = field(default_factory=dict)         # subject (or None) -> {class word}
    passages: dict = field(default_factory=dict)        # citation number -> passage dict
    groups: list = field(default_factory=list)          # {"total", "by_fhi_class", "by_runoff_status"} of school lists
    breakdowns: list = field(default_factory=list)      # {class: number of schools, 0 included} of each result that counts schools per class
    schools: dict = field(default_factory=dict)         # school id -> {"class", "runoff", "rain"} of the last list
    names: dict = field(default_factory=dict)           # school id -> its name as in the source
    no_rain: bool = False                               # a forecast was needed and none is published: rain and runoff are unknown
    searched: bool = False                              # a document search was made in this answer
    words: str = ""                                     # normalised text of the results and of the user's question
    people: list = field(default_factory=list)          # "Sameer Shadeed": persons named with a title in the results
    no_fhi: bool = False                                # a place of the results has no susceptibility value (unknown, not zero and not a class)
    statistics: set = field(default_factory=set)        # PCBS indicators that were asked for, also without a result

    def add(self, value, topic, unit=None, subject=None, group=None, key=""):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return
        self.facts.append(Fact(float(value), topic, unit, subject, group, key))


_KEYS = [   # (key pattern, topic, unit); the first match wins
    (r"^(soil_holds_first_mm|Ia_mm)$", "ia", "mm"), (r"rain_mm$", "rain", "mm"), (r"runoff.*_mm$|^sort_value$", "runoff", "mm"),
    (r"runoff_display", "runoff", "mm"), (r"volume_m3$", "volume", "m3"), (r"^(distance_m|radius_m)$", "distance", "m"),
    (r"_km2$", "area", "km2"), (r"_dunum$", "area", "dunum"), (r"pct|_share", "share", "%"), (r"^fhi$", "fhi", None),
    (r"^fhi_class$", "class", None), (r"^(schools_found|schools_shown|n_schools|n_groups|schools_with.*)$", "count", None),
    (r"^resolution_m$", "distance", "m"), (r"^model_age_hours$", "meta", "h")]
_KEYS = [(re.compile(p), t, u) for p, t, u in _KEYS]


def _class_word(text) -> str | None:
    t = str(text or "").lower()
    return t if t in CLASS_AR else None


def collect(ev: Evidence, payload: dict) -> None:
    """Add the facts of one successful tool result."""
    simple, query, tool = payload.get("simple") or {}, payload.get("query") or {}, payload.get("tool")
    if tool != "search_documents":
        raw = json.dumps([simple, query], ensure_ascii=False, default=str)
        ev.words += " " + plain(raw)
        ev.people += [n for n in re.findall(r"Dr\.?\s+([A-Z][a-z]+\s+[A-Z][a-z]+)", raw) if n not in ev.people]
    if tool == "pcbs_indicator" and query.get("indicator"):
        ev.statistics.add(str(query["indicator"]))
    zone = [""]                                             # "within:" / "beyond:" inside the split by distance from schools

    def walk(x, key, subject, group):
        if isinstance(x, dict):
            sid = x.get("school_id") or subject
            if "fhi_class" in x and "fhi" in x and x["fhi"] is None and not x.get("fhi_class"):
                ev.no_fhi = True
            if x.get("school_id"):
                ev.names.setdefault(sid, x.get("name_ar") or x.get("name_en"))
                for n in (x.get("name_ar"), x.get("name_en")):
                    if n:
                        ev.subjects[plain(n)] = sid
            cw = _class_word(x.get("class_en"))
            if cw:
                ev.classes.setdefault(sid, set()).add(cw)
                if "area_km2" in x:
                    group = cw
            if "group" in x and "n_schools" in x:
                g = x["group"]
                group = CLASS_NO.get(g, str(g)) if isinstance(g, int) else str(g)
            if key != "displayed_results_summary" and isinstance(x.get("by_fhi_class"), dict) and "group" not in x:
                ev.groups.append({"total": x.get("n_schools"), "by_fhi_class": {g.lower(): n for g, n in x["by_fhi_class"].items()},
                                  "by_runoff_status": x.get("by_runoff_status") or {}})
            for k, v in x.items():
                if k in ("by_fhi_class", "by_runoff_status") and isinstance(v, dict):
                    for g, n in v.items():
                        ev.add(n, "count", None, sid, str(g).lower(), k)
                elif k in ("within", "beyond") and isinstance(v, list):
                    zone[0] = f"{k}:"
                    walk(v, k, sid, group)
                    zone[0] = ""
                else:
                    walk(v, k, sid, group)
        elif isinstance(x, list):
            for v in x:
                walk(v, key, subject, group)
        elif isinstance(x, (int, float)) and not isinstance(x, bool):
            if key == "value":
                ev.add(x, "statistic", None, None, None, str(simple.get("indicator")))
                return
            if key == "fhi_class" and not x:                    # 0 is the code for "no data", never a class
                return
            for rx, topic, unit in _KEYS:
                if rx.search(key):
                    ev.add(x, topic, unit, subject, group, zone[0] + key)
                    return
            ev.add(x, "meta", None, subject, group, key)
        elif isinstance(x, str):
            for d in re.findall(r"20\d\d-\d\d-\d\d", x):
                ev.dates.add(d)
            for y in re.findall(r"(?<!\d)(?:19|20)\d\d(?:/(?:19|20)\d\d)?(?![\d-])", x):
                ev.years.add(y)
                ev.years |= set(y.split("/"))
            for n in re.findall(r"(?<![\d,])\d{1,3}(?:,\d{3})+(?![\d,])", x):            # "563,470 valid cells"
                ev.add(float(n.replace(",", "")), "meta", None, subject, group, key)
            if "display" in key:
                m = re.search(r"\d+(?:\.\d+)?", x)
                if m:
                    ev.add(float(m[0]), "runoff", "mm", subject, group, key)

    walk(simple, "", None, None)
    from assistant.compose import area_without_runoff, zones
    if (dry := area_without_runoff(simple)) is not None:
        ev.add(dry, "area", "km2", key="area_without_runoff_km2")
    if split := zones(simple):                              # the whole zone, not only its classes
        for name in ("within", "beyond"):
            ev.add(split[f"{name}_km2"], "area", "km2", key=f"{name}:total_km2")
    message = digits(plain(simple.get("message_ar") or ""))                 # e.g. "less than the soil holds first (18 mm)"
    for clause in re.split(r"[،؛:](?!\d)|\.\s", message):
        for m in _NUMBER.finditer(clause):
            unit, factor = _unit_after(clause, m.end())
            before = [(x.start(), t) for t, rx in _TOPICS for x in rx.finditer(clause[:m.start()])]
            if unit and before:
                ev.add(float(m[1].replace(",", "")) * factor, max(before)[1], unit, key="message")
    if isinstance(simple.get("schools"), list):
        from assistant.compose import school_row
        ev.schools = {r["school_id"]: {"class": CLASS_NO.get(r["fhi_class"]), "runoff": r["runoff_mm"], "rain": r["rain_mm"]}
                      for r in map(school_row, simple["schools"])}
        for q, n in Counter(x["runoff"] for x in ev.schools.values() if x["runoff"] is not None).items():
            ev.add(n, "count", None, None, str(q), "same_runoff")         # the model is told how many schools share the extreme values
    if tool == "list_layers":
        ev.add(len(simple.get("layers") or []), "count", None, None, None, "layers")
    for holder in (query, query.get("area") or {}, query.get("area_normalized") or {}):
        if isinstance(holder, dict):
            ev.add(holder.get("radius_m"), "distance", "m", key="radius_m")
            ev.add(holder.get("school_distance_m"), "distance", "m", key="school_distance_m")
            ev.add(holder.get("scenario_mm"), "rain", "mm", key="scenario_mm")
    rain = simple.get("rain_source")
    if isinstance(rain, dict):
        ev.modes.add("scenario" if rain.get("mode") == "scenario" else
                     ("forecast" if rain.get("is_tomorrow") else "archived"))
        for d in (250, 500):                                   # the two fixed neighbourhoods of every runoff result
            ev.add(d, "distance", "m", key="neighbourhood")
    ev.add(100, "distance", "m", key="cell size")
    for part in (simple.get("part2_modelled_runoff"), simple.get("modelled_runoff")):
        if isinstance(part, dict) and part.get("status"):
            ev.statuses.append(part["status"])
    for n in (1, 5):
        ev.add(n, "class", None, key="scale of the classes")
    if tool == "aggregate" and simple.get("group_by") == "fhi_class" and isinstance(simple.get("groups"), list):
        found = {CLASS_NO.get(g.get("group")): g.get("n_schools") for g in simple["groups"]}
        ev.breakdowns.append({c: found.get(c, 0) for c in CLASS_AR})
        for c in CLASS_AR:                                     # a class without a group has no school: 0 is a result too
            if c not in found:
                ev.add(0, "count", None, None, c, "n_schools")
    elif ev.groups and isinstance((simple.get("group") or {}).get("all_results_summary"), dict):
        ev.breakdowns.append({c: ev.groups[-1]["by_fhi_class"].get(c) or 0 for c in CLASS_AR})


# ------------------------------------------------------------------------------------------------ the check
_UNITS = [(r"(?:سم|سنتيمتر\w*|cm)", "cm", 1), (r"(?:ملم|مم|ملليمتر\w*|مليمتر\w*|ميليمتر\w*|mm|millimet\w+)", "mm", 1),
          (r"(?:كم\s*(?:²|2|مربع\w*)|كيلو\s*متر\w*\s+مربع\w*|km²|km2|sq(?:uare)?\s+k(?:ilo)?m\w*)", "km2", 1),
          (r"(?:هكتار\w*|hectares?|ha)", "ha", 1), (r"(?:دونم\w*|dunums?|dunams?)", "dunum", 1),
          (r"(?:م\s*(?:³|3|مكعب)|متر\w*\s+مكعب\w*|m³|m3|cubic\s+met\w+)", "m3", 1),
          (r"(?:م\s*(?:²|2|مربع\w*)|(?:متر\w*|امتار)\s+مربع\w*|m²|m2|square\s+met\w+)", "m2", 1),
          (r"(?:كم|كيلو\s*متر\w*|كيلو|km|kilomet\w+)", "m", 1000),
          (r"(?:%|في المئه|بالمئه|بالمايه|في المايه|per\s?cent)", "%", 1), (r"(?:م|متر\w*|امتار|m|met(?:er|re)s?)", "m", 1), (r"(?:ساعه|ساعات|hours?)", "h", 1),
          # units the tools never use: the number must not pass as a number without a unit
          (r"(?:فدان\w*|افدنه|acres?|ميل|اميال|miles?|قدم|اقدام|f(?:ee|oo)?t|بوصه|بوصات|انش|inch\w*|لتر\w*|lit(?:er|re)s?|غالون\w*|gallons?|طن|اطنان|tons?|ياره?ده?|yards?)", "foreign", 1)]
_UNITS = [(re.compile(r"\s*" + p + r"(?![\w²³])"), u, f) for p, u, f in _UNITS]
DUNUMS = {"km2": 1000.0, "ha": 10.0, "dunum": 1.0, "m2": 0.001}                                     # 1 dunum = 1,000 m²
_TIMES = re.compile(r"\s*(?:(الف|الاف|thousand)|(مليون|ملايين|million))(?!\w)")
_TOPICS = [("ia", r"(?:تحتجز|تحجز|تمتص|يمتص|امتصاص|احتجاز|تحتفظ|احتفاظ|تخزن|قبل (?:ان يبدا|بدء)|(?:ال)?(?:استخلاص|فاقد)\s+(?:ال)?اولي|\bia\b)"), ("rain", r"(?:مطر|امطار|هطول|المطريه)"),
           ("volume", r"(?:حجم)"), ("runoff", r"(?:جريان|السيح)"), ("fhi", r"(?:مؤشر|قابليه|\bfhi\b)"),
           ("distance", r"(?:مسافه|تبعد|يبعد|بعد|ضمن|نطاق|محيط|قطر|حول|خلال|دائره|خليه|شبكه)"), ("area", r"(?:مساحه)"),
           ("share", r"(?:نسبه)"), ("statistic", r"(?:سكان|نسمه|احصاء|عدد المدارس|مدارس|مدرسه|فرد)"),
           ("count", r"(?:مدارس|مدرسه|المدارس|طبق\w+|مجموع\w+|نتيجه|نتائج)"), ("class", r"(?:فئه|فئات|درجه|مقياس)")]
_TOPICS = [(t, re.compile(p)) for t, p in _TOPICS]
_NUMBER = re.compile(r"(?<![\w.\-/])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?![\d])")
_CLASS_RX = re.compile(r"(?:منخفض|متوسط|مرتفع|عالي)(?:ه)?(?:\s+جدا)?")
_RAIN_NEAR = re.compile(r"(?:نزل|نزول|هطل|هطول|شتت|مطر|امطار|سيناريو|توقع)\w*\W+(?:\w+\W+){0,2}$")      # "لو نزل 80 ملم", "توقع الغد (4.8 ملم)"
_DIRECTION = re.compile(r"(?<!\w)(?:و|ب|ل|في\s+)?(?:ال)?(شمال|جنوب|شرق|غرب)(?:ي|يه|ا)?(?!\w)")
_UNIT_OF_PLACE = re.compile(r"(?<!\w)(?:و|ب|ل)?(?:ال)?(?:محافظه|مديريه|قضاء|بلديه)\s+(\w{3,})")
_CAUTION = re.compile(r"(?:لا|ليس|ليست)\s+(?:يعني|تعني|يضمن|تضمن|ضمان\w*|دليل\w*)")
_NOT_MODELLED = re.compile(r"(?:ماء|مياه|المي|تصريف|مصارف|اوديه|وادي|مرتفعات|شوارع|تربه)")        # limits of the model itself (no routing, no drains)
_NEG = r"(?:لا|ليس|ليست|ليسا|لن|لم|غير|عدم|بدون|دون|ولا)"
_FORBIDDEN = [
    ("safety", re.compile(r"(?<!\w)(?:ال)?(?:ا?امن|امنه|آمن|آمنه|بامان|في مامن)(?!\w)")),
    ("no_risk", re.compile(r"(?<!\w)(?:و|ف)?(?:لا|ما)\s+(?:يوجد|توجد|في|يشكل|تشكل)?\s*(?:اي\s+)?(?:خطر|خطوره|مخاطر)(?!\s*(?:رسمي|محسوب))")),
    ("no_flood", re.compile(r"(?<!\w)(?:و|ف)?(?:لن|لا)\s+(?:يحدث|تحدث|يكون هناك|تتعرض|يتعرض)\s+(?:\w+\s+){0,2}(?:فيضان|للفيضان|لفيضان)")),
    ("will_flood", re.compile(r"(?<!\w)(?:و|ف)?(?:سوف\s+|س)(?:يحدث|تغرق|يغرق|تتعرض|يفيض)\w*\s*(?:\w+\s+){0,2}(?:فيضان|للفيضان|للغرق)?")),
    ("probability", re.compile(r"(?:احتمال\w*|فرصه)\s+(?:\w+\s+){0,3}\d")),
    ("water_path", re.compile(r"(?<!\w)(?:و|ف)?(?:لن|لا|سوف|س)\s*(?:ت|ي)تجمع|(?<!\w)(?:ب|ل)?(?:ال)?تجمع\s+(?:ال)?(?:ماء|مياه|المي)(?!\w)"
                              r"|(?:ماء|مياه|المي)\s+(?:سوف\s+|رح\s+|راح\s+|س|ب)?(?:ت|ي)ت?جمع")),
    ("at_risk", re.compile(r"(?<!\w)(?:معرض|معرضه|عرضه)\s+(?:لل|ل)?(?:خطر|مخاطر|خطوره)|(?<!\w)في\s+خطر(?!\w)")),
    ("danger", re.compile(r"(?:عاليه|شديده|مرتفعه|عالي|مرتفع)\s+(?:جدا\s+)?(?:ال)?خطوره")),
    ("depth", re.compile(r"(?:عمق|ارتفاع|منسوب)\s+(?:ال)?(?:مياه|ماء|فيضان|غمر)")),
]
# Whether a flood happens is never a result of the tools: neither "will" nor "will not" may be said of a place or a day.
_FLOODS = r"(?:(?:ت|ي|بت|بي|ست|سي|حت|حي)(?:غرق|ن?غمر|فيض)\w*|غرقان\w*)"
_FLOOD_EVENT = (r"(?:حدوث|حصول|وقوع|يوجد|توجد|هناك|(?:س|ب|ح)?(?:ي|ت)(?:حدث|حصل|صير|كون|قع|شهد|واجه)\w*|(?:ي|ت|م)توقع\w*|رح|راح|ممكن|هل)\s+"
                r"(?:(?!(?:ال|ب|ل|لل)?(?:مؤشر|قابلي|فئ|خريط|بيانات|نموذج)|خطر\s+ال)\w+\s+){0,2}(?:ال|لل)?(?:فيضان\w*|سيول|طوفان|غرق)(?!\w)|فيه?\s+(?:(?!قابلي|فئ|مؤشر)\w+\s+)?(?:فيضان\w*|سيول|طوفان)(?!\w)")
_NO_RUNOFF = re.compile(r"(?<!\w)(?:و|ف)?(?:لن|(?:ما|مش)\s+(?:رح|راح|ح))\s+(?:ي|ت)\w+\s+(?:\w+\s+){0,2}(?:ال)?جريان")      # "there will be no runoff": it is calculated, not known
_OUTCOME = re.compile(rf"(?<!\w)(?:و|ف)?(?:{_FLOODS}|{_FLOOD_EVENT})")
_OPEN = re.compile(r"(?:(?:لا|ليس|ليست|لن|ما)\s+(?:\w+\s+)?(?:يعني|تعني|يضمن|تضمن|ضمان\w*|يمكن\w*|(?:ي|ت|ن)ستطيع|(?:ي|ت)ثبت|(?:ي|ت|ن)حدد|(?:ي|ت)نفي|دليل\w*|(?:ي|ت)تنبا|تنبؤ\w*|توقع\w*)"
                   r"|(?<!\w)(?:ان كان\w*|اذا كان\w*|ما اذا|قد|ربما)(?!\w)|قابلي|عرضه|مؤشر)")
_VERDICT = re.compile(r"^\s*(?:\*\*)?\s*(?:لا|نعم|اجل|كلا|ايوه?|اه|ابدا|اكيد|طبعا|بالتاكيد|بالطبع|مش متوقع|غير متوقع)(?:\s+(?:ابدا|طبعا|اكيد))?\s*(?:\*\*)?\s*(?:[،,.؛:!\-–—]+\s*(?:\*\*)?\s*|$)")


def asks_outcome(question: str) -> bool:
    """Does the user ask whether a flood happens ("will the schools flood tomorrow?"), not what the index or a term means?"""
    return bool(_OUTCOME.search(plain(question)))


def drop_verdict(text: str) -> tuple[str, bool]:
    """Without a "no, ..." or "yes, ..." at the start of a sentence: the facts behind it stay, the verdict goes."""
    out, dropped = [], False
    for line in text.splitlines():
        sentences = []
        for x in split_sentences(line):
            bullet = m[0] if (m := re.match(r"\s*(?:\d{1,2}[.)\-]|[-•*])\s+", x)) else ""      # "- yes, ..." in a list
            x = x[len(bullet):]
            at = [(plain(c), i) for i, c in enumerate(x)]
            at = [(c, i) for c, i in at if len(c) == 1]                 # letters without their marks, and where each one stands
            if m := _VERDICT.match("".join(c for c, _ in at)):
                dropped, x = True, x[at[m.end()][1] if m.end() < len(at) else len(x):].strip()
            if x:
                sentences.append(bullet + x)
        out.append(" ".join(sentences))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip(), dropped


_INTERNAL = re.compile(r"(?<![a-z_])[a-z]+_[a-z_]+(?![a-z_])")          # describe_layer, rain_mode, ...
_NO_INFO = re.compile(r"(?<!\w)(?:و|ف)?(?:لا|ما)\s+(?:توجد|يوجد|تتوفر|يتوفر|في|املك|نملك|لدي|لدينا)\s+(?:\w+\s+){0,3}?(?:معلومات|وثائق|دراسات|نصائح|ارشادات)")
NO_FORECAST_CLAIM = "speaks about rain or runoff, but no forecast is available"
_RAIN_OR_RUNOFF = re.compile(r"(?:مطر|امطار|هطول|جريان|توقع|تنبؤ)")
_CAUSE = re.compile(r"(?<!\w)(?:بسبب|نتيجه\s+ل\w*|لان\w*|يعود\s+(?:ذلك\s+)?(?:ال[يى]|ل)\w*)(?!\w)")
_KNOWN_CAUSE = re.compile(r"(?:مطر|امطار|هطول|تحتجز|تحجز|تمتص|امتصاص|الفاقد|بيانات|النموذج|نموذج|سيناريو|افتراض|مؤرشف|تغطيه|حدود|fhi|مؤشر)")
_FUTURE = re.compile(r"(?<!\w)(?:غدا|الغد|بكرا|بكره|يوم غد)(?!\w)")


def _clean(s: str) -> str:
    return re.sub(r"[*_`#]", "", plain(s))


_TITLE = re.compile(r"(?:^|(?<=[\s(«\"،:]))[ولبف]?(?<!\d )(?:د|أ|ا|أ\.\s?د|ا\.\s?د|Dr|Prof|Mr|Mrs|Ms|Eng|al|pp?)\.$", re.I)


def split_sentences(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        marker = re.match(r"(?:\d{1,2}[.)\-]|[-•*])\s+", line)           # "12. " stays with its sentence
        head = marker[0] if marker else ""
        parts = [p.strip() for p in re.split(r"(?<=[.!؟?؛])\s+(?=\S)", line[len(head):]) if p.strip()]
        joined = []
        for x in parts:                                                    # "د. سمير": a title does not end a sentence
            if joined and _TITLE.search(joined[-1]):
                joined[-1] += " " + x
            else:
                joined.append(x)
        out += [head + joined[0], *joined[1:]] if joined else []
    return out


def _unit_after(s: str, pos: int):
    times = 1
    if m := _TIMES.match(s, pos):                                           # "514 thousand m³"
        times, pos = 1000 if m[1] else 1_000_000, m.end()
    for rx, unit, factor in _UNITS:
        if rx.match(s, pos):
            return unit, factor * times
    return None, times


def _matches(f: Fact, shown: str, unit: str | None, factor: float) -> bool:
    """The same quantity; an area may be given in km², dunum or hectare."""
    if unit in DUNUMS and f.unit in DUNUMS:
        return _same(round(f.value * DUNUMS[f.unit] / DUNUMS[unit], 6), shown, factor)
    return _same(f.value, shown, factor) and (unit is None or f.unit == unit)


def _same(value: float, shown: str, factor: float) -> bool:
    raw = shown.replace(",", "")
    decimals = len(raw.split(".")[1]) if "." in raw else 0
    v = float(raw) * factor
    return abs(value - v) <= (0.5 * 10 ** -decimals) * factor + 1e-9 if decimals or factor > 1 else (
        abs(value - v) < 1e-9 or (abs(value - v) <= 0.5 and not float(value).is_integer() and value >= 1))


def _class_in(text: str) -> list[tuple[int, str]]:
    out = []
    for m in _CLASS_RX.finditer(text):
        w = m[0].replace("عالي", "مرتفع")
        very = w.endswith("جدا")
        w = w.replace(" جدا", "").strip()
        word = {"منخفض": "low", "متوسط": "medium", "مرتفع": "high"}[w.removesuffix("ه")]
        out.append((m.start(), f"very {word}" if very and word != "medium" else word))
    return out


def _about_documents(sentence: str, s: str, cites: list, ev: Evidence) -> bool:
    """A statement taken from a document, not one about a school or place of the results. The claim check judges its meaning."""
    return bool((cites or (ev.passages and not ev.facts)) and "nbl" not in s and not any(len(n) > 5 and n in s for n in ev.subjects))


def check_sentence(sentence: str, ev: Evidence, user_numbers: set = frozenset()) -> list[str]:
    """Reasons why the sentence is not supported ([] = supported)."""
    s = _clean(sentence)
    problems = []
    cites = [int(n) for n in re.findall(r"\[(\d{1,2})\]", s)]
    if any(n not in ev.passages for n in cites):
        problems.append("citation to a passage that was not retrieved")
    s = re.sub(r"\[\d{1,2}\]", " ", s)
    from_document = _about_documents(sentence, s, cites, ev)
    for code, rx in _FORBIDDEN:
        if from_document and code in ("depth", "water_path", "will_flood", "at_risk"):      # documents may speak of water levels
            continue
        for m in rx.finditer(s):
            before = s[max(0, m.start() - 30):m.start()]
            if code in ("safety", "will_flood", "no_flood", "depth", "water_path", "at_risk") and safeguard.limited(s, m.end() if code == "depth" else m.start()):
                continue                                                       # "cannot determine whether the school will flood"
            if code == "safety" and from_document and m[0].startswith("ال") and re.search(r"(?<!\w)(?:و|ب|ل)?ال\w+\s+$", before):
                continue                                                       # "the safe design", an attribute and not a promise
            if code == "safety" and cites and re.search(r"(?:اماكن|مكان|مواقع|موقع|منطقه|مناطق|بشكل|بطريقه)\s*$", before):
                continue                                                       # "move equipment to a safe place", from a document
            if code in ("safety", "will_flood", "probability", "depth") and re.search(r"(?<!\w)" + _NEG + r"(?!\w)", before):
                continue
            if code == "probability" and cites and re.search(r"(?<![\d.])" + re.escape(re.findall(r"[\d.]+", s[m.start():])[0].strip(".")),
                                                             " ".join(digits(ev.passages[n].get("passage") or "") for n in cites if n in ev.passages)):
                continue                                                       # a published probability, quoted with its source
            if code in ("no_risk", "no_flood") and re.search(r"(?:لا يعني|ليس معناه|لا تعني|ولا يعني|ليس دليل)", before):
                continue
            problems.append(f"forbidden claim: {code}")
            break
    if not from_document and not any(p.startswith("forbidden claim") for p in problems) and (m := _OUTCOME.search(s)) and not (_OPEN.search(s[:m.end()]) or safeguard.limited(s, m.start())):
        problems.append("forbidden claim: flood_outcome")
    if not from_document and _NO_RUNOFF.search(s) and not re.search(r"(?:محسوب|نموذج)", s):
        problems.append("forbidden claim: runoff_outcome")
    if not from_document and not any(p.startswith("forbidden claim") for p in problems):
        problems += [f"forbidden claim: {code}" for code in safeguard.unsupported(sentence)]       # refused unless it is a limitation
    if not ev.searched and _NO_INFO.search(s):
        problems.append("says that documents or information are missing, but no document search was made")
    if ev.no_rain and not ev.modes and not from_document and _RAIN_OR_RUNOFF.search(s) and not _CAUTION.search(s):
        problems.append(NO_FORECAST_CLAIM)
    cause = _CAUSE.search(s)
    if cause and ev.facts and not ev.passages and not _KNOWN_CAUSE.search(s[cause.start():]) and not (
            _CAUTION.search(s[:cause.start()]) and _NOT_MODELLED.search(s[cause.start():])):
        problems.append("a cause that no tool result states")
    if ev.modes and "forecast" not in ev.modes and _FUTURE.search(s):
        m = _FUTURE.search(s)
        if not re.search(_NEG + r"(?!\w)", s[max(0, m.start() - 30):m.start()]):
            problems.append("a scenario or archived day is described as tomorrow")
    if ev.modes and "scenario" not in ev.modes and any(
            not re.search(r"(?<!\w)و?" + _NEG + r"(?!\w)\s*(?:\w+\s+)?$", s[:m.start()]) and not re.match(r"\w*\s+(?:ال)?سابق", s[m.end():])
            for m in re.finditer(r"(?<!\w)(?:لهذا\s+|هذا\s+)?(?:ال|ب|وال|لل|كـ?)?سيناريو", s)):
        problems.append("a forecast is described as a scenario")
    if ev.modes == {"scenario"} and re.search(r"(?<!\w)(?:ال)?(?:توقع|متوقع\w*|توقعات)", s) and not re.search(_NEG, s):
        problems.append("a scenario is described as a forecast")

    mentioned = {f"NBL-{m}" for m in re.findall(r"nbl[\s-]?(\d{4})", s)}
    mentioned |= {sid for n, sid in ev.subjects.items() if len(n) > 5 and n in s}
    unknown = {m for m in mentioned if not any(f.subject == m for f in ev.facts)}
    if unknown and ev.facts:
        problems.append(f"no result for {sorted(unknown)}")
    problems += _index_range(digits(s))
    if _INTERNAL.search(sentence.lower()):
        problems.append("shows an internal name")
    problems += _pairs(s, ev) + ([] if from_document else _locations(s, ev))
    body = month_dates(re.sub(r"nbl[\s-]?\d{4}", " ", s), ev.dates)

    for d in re.findall(r"20\d\d-\d\d-\d\d", body):
        if d not in ev.dates:
            problems.append(f"date {d} is not in the results")
    body = re.sub(r"20\d\d-\d\d-\d\d(?:t[\d:]+z?)?", " ", body)
    for m in re.finditer(r"(?<!\d)(?:19|20)\d\d\s*/\s*(?:19|20)\d\d(?!\d)", body):
        if m[0].replace(" ", "") not in ev.years:
            problems.append(f"period {m[0]} is not in the results")
    body = re.sub(r"(?<!\d)(?:19|20)\d\d\s*/\s*(?:19|20)\d\d(?!\d)", " ", body)
    body = re.sub(r"^\s*(?:\d{1,2}[.)\-]|[-•])\s+", "", body)                       # list markers
    if not from_document and ev.facts:
        for n in sorted((n for n in ev.subjects if len(n) > 5), key=len, reverse=True):      # "مدرسة العشرين" is a name
            if n in body and quantities.to_digits(n) != n:
                body = body.replace(n, " ")
        body = quantities.to_digits(body)
        problems += _portions(body, ev) + _without(body, ev)
    if ev.no_fhi and not ev.classes and not from_document and _CLASS_OF_PLACE.search(s) and _class_in(s):
        problems.append("a susceptibility class is given, but there is no FHI value here")
    if not from_document and (m := _NO_STATISTIC.search(s)) and not any(x.startswith("population" if "سكان" in m[0] else "schools") for x in ev.statistics):
        problems.append("says that a statistic is missing, but it was not asked for")

    passage_text = " ".join(digits(p.get("passage") or "") + " " + str(p.get("page_label") or p.get("page") or "")
                            for n, p in ev.passages.items() if not cites or n in cites)
    for clause in re.split(r"[،؛,](?!\d)|\.\s", body):
        topics = {t for t, rx in _TOPICS if rx.search(clause)}
        classes = _class_in(clause)
        for m in _NUMBER.finditer(clause):
            shown, (unit, factor) = m[1], _unit_after(clause, m.end())
            if shown in ev.years and unit is None:
                continue
            if passage_text and re.search(r"(?<![\d.])" + re.escape(shown) + r"(?![\d])", passage_text):
                continue
            if passage_text and unit == "%" and re.search(rf"(?<![\d.]){float(shown.replace(',', '')) / 100:g}(?!\d)", passage_text):
                continue                                           # "20%" for "0.2 S"
            if re.fullmatch(r"\d{2}\.\d{4,}", shown) and shown in ev.words:          # the coordinates of the place asked about
                continue
            if unit == "foreign":
                problems.append(f"the unit after {shown} is not a unit of the results")
                continue
            near = [f for f in ev.facts if _matches(f, shown, unit, factor)]
            if not near and unit == "%" and (_side(clause) or _side(body)) == "without":        # "16.2 % have no runoff" beside 83.8 % with runoff
                near = [f for f in _runoff_shares(ev) if _same(round(100 - f.value, 6), shown, 1)]
            if not near and unit and re.search(r"(?:حوالي|تقريبا|نحو|قرابه)\W+(?:\w+\W+)?$", clause[:m.start()]):        # "about 240 m" for 239.4 m
                v = float(shown.replace(",", "")) * factor
                near = [f for f in ev.facts if unit in DUNUMS and f.unit in DUNUMS and abs(f.value * DUNUMS[f.unit] / DUNUMS[unit] - v) <= 0.01 * v
                        or f.unit == unit and abs(f.value - v) <= 0.01 * v]
            if not unit and any(f.unit is None for f in near):
                near = [f for f in near if f.unit is None] + [f for f in near if f.unit]
            if not near:
                if float(shown.replace(",", "")) * factor in user_numbers and not ev.facts:
                    continue
                problems.append(f"number {shown}{' ' + unit if unit else ''} is not in the results")
                continue
            if unit is None and not topics and not classes:
                pass
            elif topics:
                related = {"mm": {"rain", "runoff", "ia"}, "m": {"distance"}, "%": {"share"}, "km2": {"area"}, "dunum": {"area"}, "ha": {"area"}, "m2": {"area"},
                           "m3": {"volume"}}.get(unit)
                if unit == "mm":
                    said = topics | ({"rain"} if _RAIN_NEAR.search(clause[:m.start()]) else set())
                    ok = [f for f in near if f.topic in said or not topics & {"rain", "runoff", "ia"}]
                    if not ok:
                        problems.append(f"{shown} mm is {near[0].topic}, not {sorted(topics & {'rain', 'runoff', 'ia'})}")
                        continue
                    near = ok
                elif related is None:
                    ok = [f for f in near if f.topic in topics or f.topic in ("meta",) or (f.topic == "count" and f.group and (
                              f.group in {c for _, c in classes} or (f.group in STATUS_WORDS and "runoff" in topics))) or (f.topic == "class" and topics & {"fhi", "class"})
                          or (f.topic == "fhi" and topics & {"fhi", "class"})]
                    if not ok:
                        problems.append(f"{shown} is {near[0].topic}, not {sorted(topics)}")
                        continue
                    near = ok
            if len(mentioned) == 1 and any(f.subject for f in near):
                sid = next(iter(mentioned))
                extreme = re.search(r"(?:ابعد|اقرب)", clause) and any(f.key == "distance_m" for f in near)      # checked in _extremes
                if not extreme and not any(f.subject in (sid, None) for f in near):
                    problems.append(f"{shown} belongs to another school than {sid}")
                    continue
            if unit == "%" or unit in DUNUMS:
                zone = _wrong_zone(clause, shown, near)
                if zone:
                    problems.append(zone)
                    continue
            counts = [f for f in near if f.topic == "count"]
            if counts and unit is None and all(f.key == "same_runoff" for f in counts):          # "32 mm at 175 schools": the pair must be right
                amounts = [n[1] for n in _NUMBER.finditer(body) if _unit_after(body, n.end())[0] == "mm"]
                if amounts and not any(_same(float(f.group), a, 1) for f in counts for a in amounts):
                    problems.append(f"{shown} is not the number of schools with this runoff")
                    continue
            grouped = [f for f in ev.facts if f.topic in ("count", "share", "area") and f.group in CLASS_AR]
            if counts and unit is None and classes and any(f.topic == "count" for f in grouped):
                after = [c for p, c in classes if p >= m.end()] or [classes[-1][1]]
                others = [n for n in _NUMBER.finditer(clause) if n.start() > m.start()]
                first = next((p for p, c in classes if p >= m.end()), None)
                if not (others and first is not None and others[0].start() < first):
                    if not any(f.group == after[0] for f in counts):
                        total = re.search(r"(?:من اصل|من بين|من مجموع|اجمالي|مجموع)\s*$", clause[:m.start()])
                        if not (total and any(f.group is None for f in counts)):
                            problems.append(f"{shown} is not the number of schools in class '{after[0]}'")
                            continue
            if unit == "%" and classes and any(f.topic == "share" for f in grouped):
                if not any(f.group in {c for _, c in classes} for f in near if f.topic == "share"):
                    problems.append(f"{shown}% is not the share of class {sorted({c for _, c in classes})}")
    problems += _class_values(body, ev) + ([] if from_document else _none(body, ev))
    single = ev.classes.get(next(iter(mentioned))) if len(mentioned) == 1 else (
        next(iter(ev.classes.values())) if len(ev.classes) == 1 else None)
    said = {c for _, c in _class_in(s)} if re.search(r"(?:قابليه|فئه|مؤشر|fhi)", s) else set()
    if single and said and not said & single and (mentioned or not from_document):      # a document may list all classes
        problems.append(f"class {sorted(said)} does not match the result {sorted(single)}")
    problems += _universal(s, ev) + _extremes(body, ev)
    if ev.statuses and len(set(ev.statuses)) == 1 and "جريان" in s:
        st = ev.statuses[0]
        negative = re.search(r"(?<!\w)(?:و|ف)?(?:لا|لن|لم|عدم|بدون)\s+(?:\w+\s+){0,3}(?:ال)?جريان", s)
        if st == "runoff_at_school" and negative and not re.search(r"(?:لا يعني|توجيه|لا تعني|لا يمثل)", s):
            problems.append("the result has modelled runoff, the sentence denies it")
        if st == "no_modelled_runoff" and not negative and re.search(
                r"(?:يوجد|سيحدث|يحدث|سيكون|يتوقع|متوقع|يحسب النموذج)\s+(?:\w+\s+){0,2}جريان", s):
            problems.append("the result has no modelled runoff, the sentence claims it")
    return problems


# "will have no runoff", "without runoff" beside "there is runoff": which part of the area does a share speak about?
_WITHOUT = re.compile(r"(?<!\w)(?:و|ف)?(?:لا|لن|لم|ليس|ليست|ما|مش|بدون|بلا|دون|عدم|no|without|not)(?!\w)(?!\s+(?:ي|ت)عني)(?:\s+(?!و(?!جود|جد))\w+){0,4}?\s+(?:ب|ل)?(?:ال)?(?:جريان|runoff)(?!\w)")
_RUNOFF = re.compile(r"(?<!\w)(?:و|ب|ل|لل)?(?:ال)?(?:جريان|runoff)(?!\w)")
_AUTHORITIES = [("government", re.compile(r"حكومي|\bgovernment")), ("private", re.compile(r"(?<!\w)(?:ال)?خاصه(?!\w)|\bprivate\b")), ("UNRWA", re.compile(r"وكاله|غوث|اونروا|\bunrwa\b"))]
_CLASS_OF_PLACE = re.compile(r"(?:قابلي|فئه|مؤشر|fhi)")
_NO_STATISTIC = re.compile(r"(?<!\w)(?:و|ف)?(?:(?:لا|ما|لم)\s+(?:توجد|يوجد|تتوفر|يتوفر|تتوافر|يتوافر|ينشر|تنشر|املك|اجد|اعثر|نجد|في)|(?:غير|مش)\s+(?:متوفر|متاح|منشور)\w*)"
                           r"(?:\s+(?!لكن|ولكن)\w+){0,5}?\s+(?:ال|لل)?سكان\w*|(?:عدد\s+)?(?:ال)?سكان\w*(?:\s+\w+){0,4}?\s+(?:غير|مش)\s+(?:متوفر|متاح|منشور|معروف)\w*")


def _side(text: str) -> str | None:
    """"with" or "without" runoff; None when the text speaks of both or of neither."""
    rest = _WITHOUT.sub(" ", text)
    without, with_ = rest != text, bool(_RUNOFF.search(rest))
    return None if without == with_ else "without" if without else "with"


def _runoff_shares(ev: Evidence) -> list[Fact]:
    return [f for f in ev.facts if f.topic == "share" and "with_runoff" in f.key]


def _without(body: str, ev: Evidence) -> list[str]:
    """83.8 % is the share WITH runoff: it may not stand beside "without runoff"."""
    out, shares = [], _runoff_shares(ev)
    for clause in re.split(r"[،؛,](?!\d)|\.\s", body) if shares else []:
        side = _side(clause)
        if side == "with":
            out += [f"{m[1]} is the area without runoff, the sentence says with" for m in _NUMBER.finditer(clause)
                    for unit, factor in [_unit_after(clause, m.end())] if unit in DUNUMS and (same := [f for f in ev.facts if _matches(f, m[1], unit, factor)])
                    and all(f.key == "area_without_runoff_km2" for f in same)]
        if side != "without":
            continue
        for m in _NUMBER.finditer(clause):
            unit, factor = _unit_after(clause, m.end())
            if unit == "%" and any(_same(f.value, m[1], factor) for f in shares) and not any(_same(round(100 - f.value, 6), m[1], 1) for f in shares):
                out.append(f"{m[1]}% is the share with runoff, the sentence says without")
            elif unit in DUNUMS and any(f.key.startswith("area_with_runoff") and _matches(f, m[1], unit, factor) for f in ev.facts):
                out.append(f"{m[1]} {unit} is the area with runoff, the sentence says without")
    return out


def _portions(body: str, ev: Evidence) -> list[str]:
    """"A third", "most": compared with the shares of the result that the clause speaks about."""
    out = []
    for clause in re.split(r"[،؛,](?!\d)|\.\s", body):
        for p in quantities.portions(clause):
            classes, side, values = {c for _, c in _class_in(clause)}, _side(clause), []
            schools = re.search(r"(?:مدارس|مدرسه|school)", clause)
            total = max((f.value for f in ev.facts if f.key == "n_schools" and not f.group), default=0)
            owner = next((g for g, rx in _AUTHORITIES if rx.search(clause)), None)
            if owner and any(f.group == owner for f in ev.facts):
                values += [100 * f.value / total for f in ev.facts if total and f.key == "n_schools" and f.group == owner]
            elif classes and _CLASS_OF_PLACE.search(body) or classes and not side:
                for g in ev.groups:
                    if g["total"]:
                        values.append(100 * sum(g["by_fhi_class"].get(c) or 0 for c in classes) / g["total"])
                for key in ("n_schools", "by_fhi_class") if total and not ev.groups else ():      # counts grouped by class, or by class inside other groups
                    values.append(100 * sum(f.value for f in ev.facts if f.key == key and f.group in classes) / total)
                if not schools:
                    by_key: dict = {}
                    for f in ev.facts:
                        if f.topic == "share" and f.group in classes:
                            by_key.setdefault(f.key, {})[f.group] = f.value
                    values += [sum(v.values()) for v in by_key.values()]
            elif side or _RUNOFF.search(clause):
                if not schools:
                    values += [f.value if side != "without" else 100 - f.value for f in _runoff_shares(ev)]
                for g in ev.groups if schools else []:
                    if g["total"] and g["by_runoff_status"]:
                        none = g["by_runoff_status"].get("no_modelled_runoff", 0)
                        at = g["by_runoff_status"].get("runoff_at_school", 0)
                        near = g["by_runoff_status"].get("runoff_nearby", 0)
                        values += [100 * n / g["total"] for n in ((none, none + near) if side == "without" else (at, at + near))]
            elif p.low == 50.0 and p.high == 100.0 and not re.search(r"(?:مدارس|مساحه|خلايا|منطقه|مناطق|school|area|cells)", clause):
                continue                                                   # "most of the time", not a share of a result
            else:
                values += [f.value for f in ev.facts if f.topic == "share"] + [
                    100 * f.value / total for f in ev.facts if total and f.topic == "count" and f.group]
            if not any(p.low - 1e-9 <= v <= p.high + 1e-9 for v in values):
                out.append(f"'{p.text}' does not match the shares of the result ({', '.join(f'{v:g}' for v in sorted({round(v, 1) for v in values})[:4]) or 'none'})")
    return out


def _wrong_zone(clause: str, shown: str, near: list[Fact]) -> str | None:
    """Values of the area within / farther than X m of a school may not be given for the whole area or for the other zone."""
    zones = {f.key.split(":")[0] if ":" in f.key else "" for f in near}
    if "" in zones or len(zones) != 1:
        return None
    zone = zones.pop()
    named = re.search(r"(?:ضمن|اقل من|داخل|ابعد|خارج|اكثر من|تزيد).{0,25}?(?:\d|مدرس|مدارس)", clause)      # "within 1 km of a school: the total area is ..."
    if not (named and all(f.unit != "%" for f in near)) and re.search(r"(?:الكليه|الكلي|الاجماليه|الاجمالي|مساحه\s+(?:ال)?محافظه|من\s+المحافظه|كامل)", clause):
        return f"{shown} belongs to the zone '{zone}' the school distance, not to the whole area"
    far, close = re.search(r"(?:اكثر من|ابعد|خارج|تزيد)", clause), re.search(r"(?:ضمن|اقل من|داخل)", clause)
    if (zone == "within" and far and not close) or (zone == "beyond" and close and not far):
        return f"{shown} belongs to the zone '{zone}' the school distance"
    return None


def _pairs(s: str, ev: Evidence) -> list[str]:
    """A distance or an amount that only some schools have must stand beside one of these schools."""
    ids = [(m.start(), m.end(), f"NBL-{m[1]}") for m in re.finditer(r"nbl[\s-]?(\d{4})", s)]
    ids += [(m.start(), m.end(), sid) for n, sid in ev.subjects.items() if len(n) > 5 for m in re.finditer(re.escape(n), s)]
    if not ids:
        return []
    out = []
    for m in _NUMBER.finditer(re.sub(r"nbl[\s-]?\d{4}", lambda x: "#" * len(x[0]), s)):
        unit, factor = _unit_after(s, m.end())
        if unit not in ("m", "mm"):
            continue
        owners = {f.subject for f in ev.facts if f.unit == unit and _same(f.value, m[1], factor)}
        if not owners or None in owners:
            continue
        before = max((x for x in ids if x[1] <= m.start()), default=None)
        after = min((x for x in ids if x[0] >= m.end()), default=None)
        if after and re.search(r"[،؛.|]", s[m.end():after[0]]):
            after = None                                                       # the next school starts a new clause
        beside = {x[2] for x in (before, after) if x}
        if beside and not beside & owners:
            out.append(f"{m[1]} {unit} belongs to {sorted(owners)[:3]}, not to {sorted(beside)}")
    return out


def _locations(s: str, ev: Evidence) -> list[str]:
    """'in the south of Nablus', 'in the governorate of X': only when a result or the user says so."""
    if not ev.facts and not ev.words:
        return []
    out = []
    for m in _DIRECTION.finditer(s.replace("الضفه الغربيه", " ")):
        if m[1] not in ev.words:
            out.append(f"location '{m[0].strip()}' is not in the results")
    for m in _UNIT_OF_PLACE.finditer(s):
        if m[1] != "نابلس" and m[1] not in ev.words and not re.match(r"(?:ال)?(?:بالغ|مذكور|محدد|مختار|مطلوب|كامل|كل)", m[1]):
            out.append(f"location '{m[0].strip()}' is not in the results")
    return out


_ALL = re.compile(r"(?<!\w)(?:و|ف)?(?:جميع|كل|كافه)(?:ها|هم)?(?:\s+(?:هذه\s+)?(?:ال)?مدارس\w*)?(?!\w)")


def _class_values(body: str, ev: Evidence) -> list[str]:
    """'9 schools of class very high have 39.1 mm' needs this value at every school of the class in the result."""
    classes = {c for _, c in _class_in(body)}
    if len(classes) != 1 or not ev.schools or not re.search(r"(?:مدارس|مدرسه|مدرستان|مدرستين)", body) or "متوسط" in body.split("جريان")[-1]:
        return []
    c, out = next(iter(classes)), []
    rows = [r for r in ev.schools.values() if r["class"] == c]
    for m in _NUMBER.finditer(body):
        unit, factor = _unit_after(body, m.end())
        if unit != "mm" or not rows:
            continue
        bad = [r for r in rows if not any(v is not None and _same(v, m[1], factor) for v in (r["runoff"], r["rain"]))]
        if bad and any(r not in bad for r in rows):
            out.append(f"{m[1]} mm does not hold for every school of class '{c}'")
    return out


_NO_SCHOOL = re.compile(r"(?<!\w)(?:و|ف)?(?:(?:لا|ما|لم|ليس|ليست)\s+(?:(?:ي|ت)?وجد\w*|هناك|في|فيه|يقع|تقع|يصنف|تصنف)\s+(?:(?!سوي|الا|غير|بدون|بلا|دون)\w+\s+){0,6}?|بدون\s+(?:اي\s+)?|صفر\s+|(?<![\d.,])0\s+(?:من\s+)?)"
                        r"(?:ال)?(?:مدرسه|مدارس)(?!\w)|\b(?:no|zero|0)\s+schools?\b")
_EMPTY = re.compile(r"[:|]\s*(?:لا\s+(?:ي|ت)وجد|لا\s+شيء|صفر|none|zero|0)\s*\W*$")                     # "very high: none"
_NO_SCHOOL_PLACE = re.compile(r"\s*(?:(?:ضمن|داخل|حول|قرب|قريبه|هنا|هناك|في\s+(?:هذه|هذا|محافظه|منطقه|المحافظه|المنطقه))(?!\w)|[.!]?\s*$)")


def _none(body: str, ev: Evidence) -> list[str]:
    """'No schools' is a count as well: compared with the class, the runoff status or the whole result it speaks about."""
    out = []
    for clause in re.split(r"[،؛,](?!\d)|\.\s", body):
        m = _NO_SCHOOL.search(clause)
        empty = _EMPTY.search(clause)
        if not (m or empty):
            continue
        classes, runoff = {c for _, c in _class_in(clause)}, _RUNOFF.search(clause)
        if classes and not runoff:
            out += [f"the result has schools in class '{c}', the sentence says none" for c in sorted(classes)
                    if ev.breakdowns and all(b.get(c) for b in ev.breakdowns)]
        elif runoff and m and not classes and not re.search(r"(?:بدون|بلا|دون|عدم|without)\s", clause[m.end():]) and not re.search(r"(?:ضمن|قرب|قريب|500|250)", clause[m.end():]):
            states = [g["by_runoff_status"] for g in ev.groups if g["by_runoff_status"]]
            if states and all(x.get("runoff_at_school") for x in states):
                out.append("the result has schools with modelled runoff, the sentence says none")
        elif m and not classes and not runoff and _NO_SCHOOL_PLACE.match(clause[m.end():]) and not re.search(r"(?:ان لم|اذا|لو)\s", clause[:m.start()]):
            if ev.breakdowns and all(sum(b.values()) for b in ev.breakdowns):
                out.append("the result has schools, the sentence says none")
    return out


def _count_item(sentence: str) -> str | None:
    """The class of a line such as '- high: 100 schools' or '- very high: no schools'; None for other sentences."""
    s = re.sub(r"^\s*(?:\d{1,2}[.)\-]|[-•*|])\s+", "", digits(_clean(sentence)))
    classes = _class_in(s)
    number = _NUMBER.search(s)
    if len(classes) != 1 or len(s.split()) > 12 or _RUNOFF.search(s) or number and _unit_after(s, number.end())[0]:
        return None
    return classes[0][1] if number or _NO_SCHOOL.search(s) or _EMPTY.search(s) else None


def whole_breakdown(lines: list[str], removed: list[dict], ev: Evidence) -> tuple[list[str], list[dict]]:
    """A list of counts per class is shown whole or not at all: with a wrong or a missing line, the rest would be read as the complete list.
    The complete list of the tool is then written by code (the agent adds it whenever a sentence was removed)."""
    items = [(i, c) for i, line in enumerate(lines) if (c := _count_item(line))]
    wrong = [c for r in removed if (c := _count_item(r["sentence"]))]
    left_out = {c for b in ev.breakdowns[-1:] for c, n in b.items() if n} - {c for _, c in items}
    if not items or not ev.breakdowns or not (wrong and len(items) + len(wrong) > 1 or len(items) > 2 and left_out):
        return lines, removed
    drop = {i for i, _ in items}
    before = next((i for i in range(min(drop) - 1, -1, -1) if lines[i].strip()), None)
    heading = {before} if before is not None and lines[before].rstrip("*_ ").endswith(":") else set()
    why = "another line of this list of classes was wrong" if wrong else f"the list leaves out {sorted(left_out)}"
    return [x for i, x in enumerate(lines) if i not in drop | heading], removed + [{"sentence": lines[i].strip(), "problems": [why]} for i in sorted(drop)]


_EN_CLASS = re.compile(r"\b(very\s+)?(low|medium|moderate|high)\b")
_ASKS_COUNT = re.compile(r"(?<!\w)(?:كم|قديش|عدد)(?!\w)|\bhow many\b|\bnumber of\b")


def counts_asked(question: str, kept: str, ev: Evidence) -> list[tuple[str, int, int]]:
    """(class, count, total) of every class whose number of schools is asked for and that the answer does not mention.
    "How many are very low?" answered with the class "low" is a true sentence and a wrong answer."""
    q = _clean(question)
    if len(ev.breakdowns) != 1 or not _ASKS_COUNT.search(q) or not re.search(r"مدرس|مدارس|school", q) or _RUNOFF.search(q) or _RAIN_OR_RUNOFF.search(q):
        return []
    english = _EN_CLASS.finditer(q) if re.search(r"class|categor|suscept|hazard|fhi", q) else ()        # "high schools" are no class
    asked = {c for _, c in _class_in(q)} | {f"{'very ' if m[1] and m[2] in ('low', 'high') else ''}{m[2].replace('moderate', 'medium')}" for m in english}
    said, b = {c for _, c in _class_in(_clean(kept))}, ev.breakdowns[0]
    return [(c, b[c], sum(b.values())) for c in CLASS_AR if c in asked and c not in said]


def _universal(s: str, ev: Evidence) -> list[str]:
    """'All schools are very high' needs every school of the result in that class; the same for runoff."""
    if not ev.groups or not _ALL.search(s) or not re.search(r"(?:مدارس|مدرسه|جميعها|كلها|كافتها)", s) or "خلايا" in s or re.search(r"(?:ترتيب|رتبت|مرتبه)", s):
        return []
    out, tail = [], s[_ALL.search(s).start():]
    classes = {c for _, c in _class_in(tail)}
    if len(classes) == 1 and re.search(r"(?:قابليه|فئه|مؤشر|fhi|فيضان)", tail):
        c = next(iter(classes))
        if not any(g["total"] and g["by_fhi_class"].get(c) == g["total"] for g in ev.groups):
            out.append(f"not all schools of the result are in class '{c}'")
    tail = re.sub(r"(?:لا|ولا)\s+(?:يوجد|توجد)\s+(?:اي\s+)?(?:مدرسه|مدارس)\s+(?:بدون|بلا|دون)\s+جريان", "", tail)      # two negations: every school has runoff
    if "جريان" in tail:
        none = re.search(r"(?<!\w)(?:و|ف)?(?:لا|لن|لم|عدم|بدون)\s+(?:\w+\s+){0,3}(?:ال)?جريان", tail)
        st = [g for g in ev.groups if g["by_runoff_status"]]
        ok = [g for g in st if (g["by_runoff_status"].get("no_modelled_runoff") == g["total"] if none else
                                not g["by_runoff_status"].get("no_modelled_runoff") and not g["by_runoff_status"].get("insufficient_data"))]
        if st and not ok:
            out.append("the statement about runoff does not hold for all schools of the result")
    return out


def _extremes(body: str, ev: Evidence) -> list[str]:
    """'The farthest / nearest school' must be the real one of the full result, not of the shortened list."""
    out = []
    d = [f.value for f in ev.facts if f.key == "distance_m"]
    if d:
        for rx, value, name in ((r"(?:ابعد|الابعد)", max(d), "farthest"), (r"(?:اقرب|الاقرب)", min(d), "nearest")):
            for m in re.finditer(rx, body):
                if re.search(r"(?:الثاني|الثالث|ثاني|ثالث)\w*\W+(?:\w+\W+)?$", body[:m.start()]):
                    continue                                              # "the second nearest"
                part = re.split(r"(?:ابعد|اقرب)", body[m.end():])[0]
                nums = [(n[1], _unit_after(part, n.end())) for n in _NUMBER.finditer(part)
                        if not re.search(r"(?:ضمن|خلال|نطاق|دائره|محيط|حتي)\W+(?:\w+\W+){0,2}$", part[:n.start()])]      # "farthest ... within 2 km: ..."
                nums = [(n, f) for n, (u, f) in nums if u == "m"]
                if nums and not _same(value, nums[0][0], nums[0][1]):
                    out.append(f"{nums[0][0]} m is not the distance of the {name} school")
    span = re.search(r"(?:تتراوح|يتراوح|تراوح|تتفاوت)", body)
    if span and ev.schools:                                              # "runoff ranges from X to Y mm"
        part = body[span.start():]
        nums = [m[1] for m in _NUMBER.finditer(part) if _unit_after(part, m.end())[0] == "mm"]
        if len(nums) == 1:                                               # "from 12.3 to 39.1 mm"
            nums = [m[1] for m in _NUMBER.finditer(part)][:2]
        key = "rain" if re.search(r"(?:مطر|هطول)", body) and "جريان" not in body else "runoff"
        vals = [r[key] for r in ev.schools.values() if r[key] is not None]
        if len(nums) >= 2 and vals and not (_same(min(vals), nums[0], 1) and _same(max(vals), nums[1], 1)):
            out.append(f"the range {nums[0]}-{nums[1]} mm is not the range of the result ({min(vals):g}-{max(vals):g})")
    return out


_CODES = r"(?:no_modelled_runoff|runoff_nearby|runoff_at_school|insufficient_data|very high|very low|high|medium|low)"


def tidy(text: str) -> str:
    """Internal codes in brackets, and headings whose content was removed, do not belong in an answer."""
    text = re.sub(r"\s*\(\s*" + _CODES + r"\s*\)", "", text, flags=re.I)
    text = re.sub(r"^\s*(?:كما|لكن|ولكن|لذلك|ومع ذلك)\s*،?\s+(?=\S)", "", text)          # its first sentence was removed
    text = text.replace("التوقع الغد", "توقع الغد")
    lines = text.splitlines()
    while lines and (not lines[-1].strip() or re.fullmatch(r"[\s*#_]*[^.!؟?]{1,60}:[\s*_]*", lines[-1])):
        lines.pop()
    out = []
    for i, line in enumerate(lines):                                  # a heading followed by nothing but a new paragraph
        after = [x for x in lines[i + 1:i + 3] if x.strip()]
        if re.fullmatch(r"[*#_ ]*(?:أهم|ملخص|ملاحظات|تفاصيل)[^.!؟?\d]{0,40}:[\s*_]*", line) and (not after or not re.match(r"\s*(?:[-•*]|\d+[.)])\s", after[0])):
            continue
        out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


_NOT_NAME = re.compile(r"\d|قابلي|فئه|جريان|(?<!\w)(?:مم|ملم|متر|م|لا|تقع|يقع|هي|هو|على|علي|يوجد|توجد|مرتفع\w*|متوسط\w*|منخفض\w*)(?!\w)")


def fix_school_names(text: str, ev: Evidence) -> str:
    """'NBL-1145 (a translated name)' gets the name of the source list back: a school name is never rewritten."""
    def listed(m):                                                  # "NBL-1241 - name", "| NBL-1241 | name |"
        name, inner = ev.names.get(f"NBL-{m[2]}"), m[4].strip("* ")
        if not name or not inner or len(inner.split()) > 8 or _NOT_NAME.search(plain(inner)) or plain(inner) == plain(name):
            return m[0]
        return f"{m[1]}{m[3]}{name}"
    text = re.sub(r"(NBL-(\d{4}))(\*{0,2}\s*(?:\||[-–—])\s*)([^|\n،,؛:()]{2,80}?)(?=\s*(?:[|\n،,؛:(]|$))", listed, text)
    distance = {}
    for f in ev.facts:
        if f.key == "distance_m" and f.subject:
            distance.setdefault(f.value, set()).add(f.subject)

    def row(line):                                                  # a table row without an id: its distance says which school it is
        if not line.lstrip().startswith("|") or "NBL-" in line:
            return line
        cells = line.split("|")
        shown = [(n[1], _unit_after(plain(c), n.end())[1]) for c in cells for n in [re.fullmatch(_NUMBER.pattern + r"\s*(?:م|متر|كم)?", plain(c).strip())] if n]
        ids = {s for v, owners in distance.items() for n, f in shown if _same(v, n, f) for s in owners}
        name = ev.names.get(next(iter(ids))) if len(ids) == 1 else None
        k = next((i for i, c in enumerate(cells) if re.search(r"[^\W\d_]{2,}", c)), None)
        if name and k is not None and not _NOT_NAME.search(plain(cells[k])) and plain(cells[k]).strip("* ") not in {n for n, s in ev.subjects.items() if s in ids}:
            cells[k] = f" {name} "
        return "|".join(cells)
    text = "\n".join(row(x) for x in text.split("\n"))
    def put(m):
        name = ev.names.get(f"NBL-{m[2]}")
        inner = m[4]
        if not name or plain(inner) == plain(name) or re.search(r"\d|قابلي|فئه|جريان|مم|ملم|متر", plain(inner)):
            return m[0]
        return f"{m[1]}{m[3]}({name})"
    def before(m):
        name = ev.names.get(f"NBL-{m[3]}")
        return m[0] if not name or plain(m[2]).strip("* ") == plain(name) else f"{m[1]}{name} (NBL-{m[3]})"
    text = re.sub(r"(NBL-(\d{4}))(\*{0,2}\s*)\(([^()]{2,80})\)", put, text)
    text = re.sub(r"(\*\*)([^*()\n]{3,70}?)\*\*\s*\((?:رمزها|رقمها|المعرف)?:?\s*NBL-(\d{4})\)",          # "**a translated name** (NBL-1009)"
                  lambda m: m[0] if not ev.names.get(f"NBL-{m[3]}") or _NOT_NAME.search(plain(m[2])) else f"**{ev.names[f'NBL-{m[3]}']}** (NBL-{m[3]})", text)
    return re.sub(r"(?<!\w)(مدرسة\s+)([^()\n:،.]{3,70}?)\s*\(NBL-(\d{4})\)", before, text)


def fix_wording(text: str, ev: Evidence) -> str:
    """Small repairs of words, never of values: a person's name back in its own letters; "scenario" for a forecast day."""
    if len(ev.people) == 1:
        text = re.sub(r"(?<!\w)(د\.|الدكتور|دكتور)\s*[\u0621-\u064A]{2,}\s+[\u0621-\u064A]{2,}", lambda m: f"{m[1]} {ev.people[0]}", text)
    if not ev.passages and any(f.topic == "runoff" for f in ev.facts):          # runoff is never called a depth, people read it as a water level
        text = re.sub(r"(?<!\w)(و|ب)?عمق\s+(متوسط|أقصى|اقصى)(?!\w)", lambda m: f"{m[1] or ''}جريان {m[2]}", text)
        text = re.sub(r"(?<!\w)(و|ب)?(متوسط|أقصى|اقصى)\s+عمق(?!\w)(?!\s+(?:ال)?(?:مياه|ماء))", lambda m: f"{m[1] or ''}{m[2]} جريان", text)
    # another term in brackets behind "exposure" or "vulnerability" would make them the same thing
    text = re.sub(r"((?:ال)?(?:تعرّ?ض|هشاشة))\s*\((?:مؤشر[^()]*|FHI|(?:ال)?قابلية للفيضان[^()]*|(?:ال)?جريان[^()]*|(?:ال)?غمر[^()]*)\)", r"\1", text)
    if ev.modes and "scenario" not in ev.modes:
        text = re.sub(r"(?<!\w)(ب|ل)?سيناريو\s+(?=(?:(?:ال)?(?:أمطار|امطار|مطر)\s+)?(?:الغد|غد|المتوقع\w*|بكرا)(?!\w))", lambda m: f"{m[1] or ''}توقع ", text)
    return text


def recite(text: str, ev: Evidence) -> str:
    """A citation to a passage without the numbers of the sentence moves to the first retrieved passage that has them all ("20%" is also 0.2).

    This only chooses the passage: whether it really says the sentence is checked afterwards (`verify.check_claims`)."""
    def has(n, numbers):
        t = digits(ev.passages[n].get("passage") or "")
        return all(any(re.search(r"(?<![\d.])" + re.escape(x) + r"(?!\d)", t) for x in either) for either in numbers)
    for s in split_sentences(text):
        cites = [int(n) for n in re.findall(r"\[(\d{1,2})\]", s)]
        body = digits(re.sub(r"\[\d{1,2}\]", " ", s))
        numbers = [[m[1], f"{float(m[1].replace(',', '')) / 100:g}"] if re.match(r"\s*[%٪]", body[m.end():]) else [m[1]]
                   for m in _NUMBER.finditer(body) if len(m[1]) > 1]
        if not numbers or not ev.passages or (cites and any(n in ev.passages and has(n, numbers) for n in cites)) or ev.facts:
            continue
        right = [n for n in ev.passages if has(n, numbers)]
        if right:
            new = re.sub(r"\s*\[\d{1,2}\]", "", s).rstrip()
            end = re.search(r"[.!؟]?$", new)[0]
            text = text.replace(s, f"{new[:len(new) - len(end)]} [{right[0]}]{end}", 1)
    return text


# 1-9 is the scale of the scores of the factors (Shadeed 2019, p. 9) and 1-5 are the classes: neither is the range of the index (1.83-7.51)
_RANGE = re.compile(r"(?:من|بين|from|between)\s+1\s*(?:\([^)]*\)\s*)?(?:الي|حتي|و|-|–|to|and)\s*([59])(?![\d.])")
_OF_INDEX = re.compile(r"(?:مؤشر|\bfhi\b|\bindex\b|(?<!\w)(?:و)?(?:ال)?(?:قيمه|قيم|قيمته|قيمها|قابليه)(?!\w)|\bvalues?\b)")
_OF_SCORES = re.compile(r"(?:عامل|عوامل|معيار|معايير|درجات|درجه|نقاط|مقارن|مفاضله|اهميه|وزن|اوزان|فئه|فئات|score|criteri|factor|class|weight|pairwise)")


def _index_range(s: str) -> list[str]:
    return ["the scale 1-9 belongs to the scores of the factors and 1-5 to the classes, not to the values of the index"] if (
        _RANGE.search(s) and _OF_INDEX.search(s) and not _OF_SCORES.search(s)) else []


def check_text(text: str, ev: Evidence, user_numbers: set = frozenset()) -> tuple[str, list[dict]]:
    """(text without the unsupported sentences, [{sentence, problems}])."""
    removed, lines, head, orphan = [], [], "", False
    for line in text.splitlines():
        keep = []
        item = re.match(r"\s*(?:[-•*]|\d+[.)])\s", line)
        for s in split_sentences(line):
            p = check_sentence(s, ev, user_numbers)
            if item and orphan and not p and re.search(r"\d", re.sub(r"\[\d+\]", "", digits(s))) and not re.search(r"\[\d{1,2}\]", s):
                p = ["its heading was removed, so nobody can tell what this value belongs to"]
            if s.rstrip("*_ ").endswith((":", "：")):
                orphan = bool(p) and bool(re.search(r"\d", digits(s)))
            elif not item:
                orphan = False
            if head and item and not p:                                  # "all schools here:" also governs its list items
                p = _universal(_clean(head + " " + re.sub(r"^\s*(?:[-•*]|\d+[.)])\s+", "", s)), ev)
            if s.rstrip("*_ ").endswith(":"):
                head = s if _ALL.search(_clean(s)) else ""
            elif not item:
                head = ""
            if p:
                removed.append({"sentence": s, "problems": p})
            else:
                keep.append(s)
        if keep and not re.fullmatch(r"[\s*\-•:]*", " ".join(keep)):
            lines.append(" ".join(keep))
        elif not line.strip():
            lines.append("")
    lines, removed = whole_breakdown(lines, removed, ev)
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return out, removed
