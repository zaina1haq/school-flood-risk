"""Quantities written in words: "sixteen schools", "ستة عشر مدرسة", "ثلث المساحة", "most of the schools".

The sentence check (assistant/evidence.py) compares numbers with the tool results. A quantity in words is the same statement
as one in digits, so it is checked in the same way: `to_digits` writes spelled-out numbers as digits, `portions` finds
fractions. All functions work on the text of `arabic.plain` (no marks, one form of each letter).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_ONES = {"واحد": 1, "واحده": 1, "اثنان": 2, "اثنين": 2, "اثنتان": 2, "اثنتين": 2, "ثلاثه": 3, "ثلاث": 3, "اربعه": 4, "اربع": 4, "خمسه": 5, "خمس": 5,
         "سته": 6, "ست": 6, "سبعه": 7, "سبع": 7, "ثمانيه": 8, "ثماني": 8, "ثمان": 8, "تسعه": 9, "تسع": 9, "عشره": 10, "عشر": 10}
_TEENS = {f"{w} {t}": n + 10 for w, n in {**{k: v for k, v in _ONES.items() if v < 10}, "احد": 1, "احدي": 1, "اثنا": 2, "اثني": 2, "اثنتا": 2, "اثنتي": 2}.items()
          for t in ("عشر", "عشره")}
_TENS = {w + e: n for w, n in {"عشر": 20, "ثلاث": 30, "اربع": 40, "خمس": 50, "ست": 60, "سبع": 70, "ثمان": 80, "تسع": 90}.items() for e in ("ون", "ين")}
_HUNDREDS = {"مئه": 100, "مائه": 100, "مئتان": 200, "مئتين": 200, "مائتان": 200, "مائتين": 200,
             **{w + h: n * 100 for w, n in {"ثلاث": 3, "اربع": 4, "خمس": 5, "ست": 6, "سبع": 7, "ثمان": 8, "ثماني": 8, "تسع": 9}.items() for h in ("مئه", "مائه", " مئه", " مائه")}}
_EN_ONES = dict(zip("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), range(1, 20)))
_EN_TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))


def _alt(words) -> str:
    return "(?:" + "|".join(sorted(map(re.escape, words), key=len, reverse=True)) + ")"


_SMALL = rf"(?:{_alt(_TEENS)}|{_alt(k for k, v in _ONES.items() if v < 10)}\s+و(?:ال)?{_alt(_TENS)}|{_alt(_TENS)}|{_alt(_ONES)})"
_AR = re.compile(rf"(?<!\w)(?P<pre>[وبلف]?(?:ال)?)(?P<n>{_alt(_HUNDREDS)}(?:\s+و{_SMALL})?|{_SMALL})(?!\w)")
_EN = re.compile(rf"\b(?P<n>{_alt(_EN_TENS)}(?:[- ]{_alt(k for k, v in _EN_ONES.items() if v < 10)})?|{_alt(_EN_ONES)})\b")
_COUNTED = re.compile(r"\s+(?:(?:من\s+)?(?:ال)?(?:مدارس|مدرسه)|(?:\w+\s+)?schools?)(?!\w)")
_THE_COUNTED = re.compile(r"(?:(?<!\w)(?:ال)?مدارس|\bschools)\s+$")                                # "the schools, the sixteen"
_CHOSEN = re.compile(r"(?:اقرب|ابعد|اول|اخر|اعلي|اكبر|اكثر|اقل|ادني|احدي|احد|اي|هذه|تلك|nearest|closest|first|last|top|these|highest|farthest|of)\s+$")
_PER_CENT = re.compile(r"(?:في|ب|per)\s*(?:ال)?$")


def _value(words: str) -> int:
    words, total = re.sub(r"\s+", " ", words), 0
    for table in (_TEENS, _HUNDREDS):
        if words in table:
            return table[words]
    for part in re.split(r"\s+و(?:ال)?", words):
        total += {**_ONES, **_TEENS, **_TENS, **_HUNDREDS}[part]
    return total


def to_digits(s: str) -> str:
    """Spelled-out numbers above ten as digits; smaller ones only as a number of schools ("five classes" is a way of speaking, not a result)."""
    def put(m, value, pre=""):
        before, after = s[:m.start()], s[m.end():]
        if value == 100 and (pre.endswith("بال") or _PER_CENT.search(before + pre)):        # "per cent"
            return m[0]
        counted = _COUNTED.match(after) or pre.endswith("ال") and _THE_COUNTED.search(before)
        if value <= 10 and (not counted or _CHOSEN.search(before)):
            return m[0]
        return f"{pre.removesuffix('ال')} {value}".strip() if pre.removesuffix("ال") else str(value)
    out = _AR.sub(lambda m: put(m, _value(m["n"]), m["pre"]), s)
    s = out
    return _EN.sub(lambda m: put(m, sum({**_EN_ONES, **_EN_TENS}[w] for w in re.split(r"[- ]", m["n"]))), out)


# ------------------------------------------------------------------------------------------------ fractions
@dataclass(frozen=True)
class Portion:
    low: float                    # per cent, the values this wording allows
    high: float
    text: str
    start: int
    end: int


NEAR = 4.0                        # "a third" of 30 to 37 %
_P = r"(?<!\w)(?:[وبلف]|لل)?(?:ال)?"
_FRACTIONS = [(rf"{_P}(?:ثلاثه|ثلاث)\s+(?:ال)?ارباع|\b(?:three|3)[- ]quarters?\b", 75.0), (rf"{_P}(?:ثلثي|ثلثين|ثلثا|ثلثان)(?!\w)|\btwo[- ]thirds?\b", 200 / 3),
              (rf"{_P}ثلث(?!\w)|\b(?:a|one)[- ]third\b", 100 / 3), (rf"{_P}(?:نصف|نص)(?!\w)|\bhalf\b", 50.0), (rf"{_P}ربع(?!\w)|\b(?:a|one)[- ]quarter\b", 25.0)]
_FRACTIONS = [(re.compile(p), v) for p, v in _FRACTIONS]
_MOST = re.compile(rf"{_P}(?:معظم|اغلب|اغلبيه|غالبيه)(?!\w)|\bmost\s+(?:of|schools|cells|area)\b|\bmajority\b")
_NO_PART = re.compile(r"\s*(?:ال)?(?:قطر|كم|كيلو\w*|ساع\w*|متر|مليون|الف|an?\s+hour|hour|k(?:ilo)?m\w*)(?!\w)")          # half a kilometre, radius
_MORE, _LESS = re.compile(r"(?:اكثر\s+من|يزيد\s+عن|تزيد\s+عن|يفوق|more than|over)\s*$"), re.compile(r"(?:اقل\s+من|دون|less than|under)\s*$")


def portions(s: str) -> list[Portion]:
    """"A third of", "most of" ... with the shares (%) that such a wording allows."""
    out = []
    for rx, v in _FRACTIONS:
        for m in rx.finditer(s):
            if _NO_PART.match(s, m.end()) or any(p.start < m.end() and m.start() < p.end for p in out):
                continue
            before = s[:m.start()]
            low, high = (v, 100.0) if _MORE.search(before) else (0.0, v) if _LESS.search(before) else (v - NEAR, v + NEAR)
            out.append(Portion(low, high, m[0].strip(), m.start(), m.end()))
    out += [Portion(50.0, 100.0, m[0].strip(), m.start(), m.end()) for m in _MOST.finditer(s)]
    return sorted(out, key=lambda p: p.start)
