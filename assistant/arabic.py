"""What the user's own words contain: distances, rain amounts, dates, school ids.

The guard uses this to check that a distance, a rain amount or a date in a tool call was really given by the
user. It understands Arabic-Indic digits, number words and everyday forms ("نص كيلو", "خمسمية متر", "بكرا").
It is not used to choose tools: the language model does that.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta

_DIGITS = str.maketrans({**{chr(0x0660 + i): str(i) for i in range(10)}, **{chr(0x06F0 + i): str(i) for i in range(10)},
                         "٫": ".", "٬": ",", "٪": "%"})


def digits(text: str) -> str:
    return str(text or "").translate(_DIGITS)


def plain(text: str) -> str:
    """Digits, letter forms and marks unified, for matching words (not for display)."""
    # ئ and ؤ stay: decomposed they would become ي and و, and no pattern with وثائق, فئة or مؤشر could ever match
    s = unicodedata.normalize("NFKC", digits(text)).replace("ئ", "\ue000").replace("ؤ", "\ue001")
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    s = s.replace("\ue000", "ئ").replace("\ue001", "ؤ")
    return s.replace("ـ", "").replace("ة", "ه").replace("ى", "ي").lower()


_HUNDREDS = {"ميه": 100, "مئه": 100, "مايه": 100, "ميتين": 200, "مئتين": 200, "مائتين": 200, "مئتا": 200,
             "تلاتميه": 300, "ثلاثميه": 300, "ثلاثمئه": 300, "ثلاثمائه": 300, "اربعميه": 400, "اربعمئه": 400,
             "اربعمائه": 400, "خمسميه": 500, "خمسمئه": 500, "خمسمائه": 500, "ستميه": 600, "ستمئه": 600, "ستمائه": 600,
             "سبعميه": 700, "سبعمئه": 700, "سبعمائه": 700, "تمنميه": 800, "ثمانميه": 800, "ثمانمئه": 800,
             "ثمانمائه": 800, "تسعميه": 900, "تسعمئه": 900, "تسعمائه": 900, "الف": 1000, "الفين": 2000}
_TENS = {"عشره": 10, "عشرين": 20, "عشرون": 20, "ثلاثين": 30, "ثلاثون": 30, "تلاتين": 30, "اربعين": 40, "اربعون": 40,
         "خمسين": 50, "خمسون": 50, "ستين": 60, "ستون": 60, "سبعين": 70, "سبعون": 70, "ثمانين": 80, "ثمانون": 80,
         "تمانين": 80, "تسعين": 90, "تسعون": 90}
_UNITS = {"واحد": 1, "اثنين": 2, "تنين": 2, "ثلاثه": 3, "ثلاث": 3, "تلاته": 3, "تلات": 3, "اربعه": 4, "اربع": 4,
          "خمسه": 5, "خمس": 5}
_WORDS = {**_HUNDREDS, **_TENS, **_UNITS}
_NUM = r"(?P<n>\d+(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)"
_WORD = "(?P<w>" + "|".join(sorted(_WORDS, key=len, reverse=True)) + ")"
_KM = r"(?:كم|كيلومتر(?:ات|ا)?|كيلو\s*متر|كيلوهات|كيلو|km|kilomet\w+)"
_M = r"(?:مترا?|امتار|م|m|met(?:er|re)s?)"
_MM = r"(?:ملم|مم|ملليمترا?|ملليمترات|مليمترا?|مليمترات|ميليمتر|مللي|ملي|mm|millimet\w+)"
_B = r"(?![\w])"
_HALVES = [(r"(?:نص|نصف)\s*" + _KM, 500.0), (r"(?:ربع)\s*" + _KM, 250.0), (_KM + r"\s*(?:ونص|ونصف|و\s*نصف?)", 1500.0),
           (r"(?:كيلومترين|كيلوين|2\s*كيلو)", 2000.0)]


def _value(m: re.Match) -> float:
    if m.groupdict().get("n"):
        n = m["n"]
        if re.fullmatch(r"\d+(?:,\d{3})+(?:\.\d+)?", n):
            n = n.replace(",", "")
        return float(n.replace(",", "."))
    return float(_WORDS[m["w"]])


def _amounts(text: str, unit: str, factor: float) -> set[float]:
    out = set()
    for num in (_NUM, r"(?<!\w)" + _WORD):
        for m in re.finditer(num + r"\s*" + unit + _B, text):
            out.add(round(_value(m) * factor, 6))
    return out


_ISO = re.compile(r"(?<!\d)(20\d\d)-(\d{1,2})-(\d{1,2})(?!\d)")
_DMY = re.compile(r"(?<!\d)(\d{1,2})[/.](\d{1,2})[/.](20\d\d)(?!\d)")
_DM = re.compile(r"(?<![\d/.])(\d{1,2})/(\d{1,2})(?![\d/])")
_MONTHS = {"كانون الثاني": 1, "يناير": 1, "شباط": 2, "فبراير": 2, "اذار": 3, "مارس": 3, "نيسان": 4, "ابريل": 4, "ايار": 5,
           "مايو": 5, "حزيران": 6, "يونيو": 6, "تموز": 7, "يوليو": 7, "اب": 8, "اغسطس": 8, "ايلول": 9, "سبتمبر": 9,
           "تشرين الاول": 10, "تشرين اول": 10, "اكتوبر": 10, "تشرين الثاني": 11, "تشرين ثاني": 11, "نوفمبر": 11,
           "كانون الاول": 12, "كانون اول": 12, "ديسمبر": 12, "december": 12, "november": 11, "january": 1}
_DMONTH = re.compile(r"(?<!\d)(\d{1,2})\s*(?:من\s+)?(?:شهر\s+)?(" + "|".join(sorted(_MONTHS, key=len, reverse=True))
                     + r")(?!\w)(?:\s+(20\d\d))?")
_DAY_WORDS = [(r"بعد\s+(?:ال)?(?:غدا?|بكرا|بكره|بكرة)", 2), (r"(?:غدا?|الغد|بكرا|بكره|tomorrow)", 1),
              (r"(?:اليوم|today)", 0), (r"(?:امبارح|مبارح|امس|البارحه|yesterday)", -1)]
_RUN_ID = re.compile(r"ecmwf_ifs_\d{10}_req\w+")


@dataclass
class UserValues:
    distances_m: set = field(default_factory=set)
    rain_mm: set = field(default_factory=set)
    bare: set = field(default_factory=set)            # numbers without a unit ("خليها 800")
    dates: set = field(default_factory=set)           # explicit calendar dates and day words, as datetime.date
    school_ids: set = field(default_factory=set)
    run_ids: set = field(default_factory=set)


def read(text: str, today: date) -> UserValues:
    t = plain(text)
    v = UserValues()
    v.school_ids = {f"NBL-{m}" for m in re.findall(r"nbl[\s-]?(\d{4})", t)}
    v.run_ids = set(_RUN_ID.findall(t))
    work = _RUN_ID.sub(" ", re.sub(r"nbl[\s-]?\d{4}", " ", t))

    def day(y, m, d):
        try:
            v.dates.add(date(int(y), int(m), int(d)))
        except ValueError:
            pass

    for rx, order in ((_ISO, (1, 2, 3)), (_DMY, (3, 2, 1))):
        for m in rx.finditer(work):
            day(*(m[i] for i in order))
        work = rx.sub(" ", work)
    for m in _DMONTH.finditer(work):
        day(m[3] or today.year, _MONTHS[m[2]], m[1])
    work = _DMONTH.sub(" ", work)
    for m in _DM.finditer(work):
        day(today.year, m[2], m[1])
    work = _DM.sub(" ", work)
    rest = work
    for rx, delta in _DAY_WORDS:
        pat = r"(?<!\w)(?:و|ف)?(?:ل|ب|من)?" + rx + r"(?!\w)"
        if re.search(pat, rest):
            v.dates.add(today + timedelta(days=delta))
            rest = re.sub(pat, " ", rest)

    v.rain_mm = _amounts(work, _MM, 1.0)
    no_mm = re.sub(_NUM.replace("?P<n>", "") + r"\s*" + _MM + _B, " ", work)
    for pat, metres in _HALVES:
        if re.search(r"(?<!\w)" + pat + r"(?!\w)", no_mm):
            v.distances_m.add(metres)
    v.distances_m |= _amounts(no_mm, _KM, 1000.0) | _amounts(no_mm, _M, 1.0)
    if not v.distances_m and re.search(r"(?<!\w)" + _KM + r"(?!\w)", no_mm):
        v.distances_m.add(1000.0)                                       # "ضمن كيلو"
    for m in re.finditer(r"(?<![\w.\-/])" + _NUM + r"(?![\w.\-/])", work):
        v.bare.add(_value(m))
    return v


def month_dates(text: str, known=()) -> str:
    """'12 ديسمبر 2026' -> '2026-12-12'. Without a year, the year of a known date with the same day is used."""
    def put(m):
        day = f"{_MONTHS[m[2]]:02d}-{int(m[1]):02d}"
        year = m[3] or next((d[:4] for d in sorted(known, reverse=True) if d[5:] == day), None)
        return f"{year}-{day}" if year else m[0]
    text = _DMY.sub(lambda m: f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}", text)
    return _DMONTH.sub(put, text)


# Question words and counted things that small models take for a place name ("قديش سكان ..." = "how many inhabitants ...").
NOT_A_NAME = set("قديش قديه قداش ادي اديش كديش شو ايش شنو وين فين كم هل كيف ليش لماذا ماذا ما اي مين متي عن في من عدد سكان مدارس المدارس مساحه وضع".split())


def strip_question_words(name: str) -> str:
    """'how many inhabitants X' -> 'X'; '' when nothing but question words is left."""
    words = str(name or "").split()
    while words and plain(words[0]).strip("؟?،,") in NOT_A_NAME:
        words = words[1:]
    return " ".join(words)


# Words of ordinary questions that are no place, so they are not looked up.
_COMMON = NOT_A_NAME | set("""بكرا بكره اليوم غدا الغد مبارح امبارح مدرسه المدرسه لمدارس للمدارس مطر امطار المطر شتت شتا نزل نزلت اذا لو حسب توقع التوقع
    بصير بيصير صار يعني وضع حاله قريبه القريبه قرب حول حوالي ضمن متر كيلو كم ملم مم امان خوف المي الميه مياه المياه جريان الجريان فيضان الفيضان قابليه القابليه
    مؤشر خطر محافظه المحافظه منطقه المنطقه قريه القريه بلده مدينه المدينه الوثائق بالوثائق تعداد احصاء هون هناك عند كانت كان اكثر اقل ابعد اقرب""".split())


def name_candidates(question: str) -> list[str]:
    """Words of the question that could be a place name, longest first, also without the attached "in" / "to" ("بX", "لX")."""
    words = [w for w in re.findall(r"[\u0621-\u064A]+", question)]
    out = []
    for size in (2, 1):
        for i in range(len(words) - size + 1):
            part = words[i:i + size]
            heads = [part[0]] + ([part[0][1:]] if part[0][0] in "بلو" and len(part[0]) > 4 else [])
            for head in heads:
                if len(head) > 2 and not any(plain(w) in _COMMON for w in [head, *part]):
                    name = " ".join([head, *part[1:]])
                    if name not in out:
                        out.append(name)
    return out[:10]


def mentions(text: str, *patterns: str) -> bool:
    t = plain(text)
    return any(re.search(p, t) for p in patterns)
