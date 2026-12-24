"""What the system may never decide: floods, safety, probability, arriving water, closing a school.

Two independent layers, both plain code:

1. `topics(question)`: the question asks for such a decision. The agent then builds the whole answer from fixed sentences
   (`lead`) and tool results (`result_lines`); free sentences of the language model are not used.
2. `unsupported(sentence)`: for every other answer. The names of the index ("flood hazard index", "susceptibility to floods")
   are taken out first. A clause that still speaks of flooding, danger, safety, probability, moving water or closing is refused,
   unless it is a limitation ("does not mean that ...", "cannot determine whether ..."). So the rule is "refused unless
   recognised", not a list of wrong sentences.

Sentences quoted from documents are checked against their passage instead (assistant/verify.py). The rules read words: they
lower the number of wrong sentences, they do not prove that every sentence is right.
"""
from __future__ import annotations

import re

from assistant import compose
from assistant.arabic import digits, plain

NOT_A_PROMISE = "النتائج لا تعني أن المكان آمن ولا أن فيضانًا سيحدث."
FLOOD_UNKNOWN = ("لا يستطيع هذا النظام أن يحدد إن كان سيحدث فيضان أم لا. ما يحسبه هو جريان ماء المطر في كل خلية، "
                 "وعدم وجود جريان محسوب لا يعني أن المكان آمن.")
LEADS = {                                                              # in the order in which they are written
    "closure": "لا يقرر هذا النظام إغلاق المدارس أو إخلاءها أو استمرار الدوام. هذا قرار الجهات الرسمية المختصة، ونتائج النظام للفحص الأولي فقط.",
    "arrival": ("لا يحسب هذا النظام إلى أين تنتقل المياه، ولا إن كانت ستصل إلى مدرسة أو تدخلها. ما يحسبه هو الجريان المتولد من مطر كل خلية "
                "على حدة (بالملم)، وهو ليس عمق مياه."),
    "probability": "لا يحسب هذا النظام احتمال حدوث فيضان، ومؤشر القابلية للفيضان (FHI) ليس نسبة احتمال.",
    "safety": "لا يستطيع هذا النظام أن يقرر إن كان المكان آمنًا أو غير آمن. " + NOT_A_PROMISE,
    "flood": FLOOD_UNKNOWN,
}
# Meaning after NRCS, National Engineering Handbook 630, chapter 10 (p. 10-2: the curve number method estimates direct runoff;
# p. 10-3: initial abstraction = interception, early infiltration and surface depression storage). 1 mm on 1 m2 is 1 litre.
RUNOFF_MEANING = ("الجريان السطحي هو جزء المطر الذي يسيل فوق سطح الأرض، بعد ما تمتصه التربة وما يحتجزه النبات والمنخفضات الصغيرة. "
                  "الرقم الذي نعرضه هو **تقدير بالملم** للجريان المباشر المتولد من مطر كل خلية (100 م) بطريقة SCS-CN: كل 1 ملم يساوي لترًا واحدًا "
                  "من كل متر مربع. هو ليس عمق المياه عند المدرسة، ولا يبيّن إلى أين تنتقل المياه. "
                  "(المصدر: NRCS, National Engineering Handbook, Part 630, Chapter 10)")
RUNOFF_EQUATION = ("المعادلة المستخدمة (كل القيم بالملم): إذا كان المطر R أكبر من Ia فإن `Q = (R - Ia)² / (R - Ia + S)`، وإلا فإن `Q = 0`. "
                   "حيث `Ia = 0.2 × S`، وS أقصى ما يمكن أن تحتفظ به الأرض في الخلية، وQ الجريان المحسوب.")

_P = r"(?<!\w)(?:و|ف)?(?:ب|ل|ك)?(?:ال|لل)?"                          # attached "and", "with", "the" ...
_V = r"(?<!\w)(?:و|ف)?(?:س|ح|ب|ه)?(?:ت|ي|ن)"                          # beginning of a verb: will, is, dialect b-
_LEVEL = r"(?:مرتفع|منخفض|متوسط|عالي|كبير|قليل|ضعيف|شديد)"

# ---- names that are allowed: the index and the subject of the project
_INDEX = [re.compile(p) for p in (
    r"(?:قابلي\w*|حساسي\w*|استعداد)(?:\s+(?!ان\b|انه|يعني|تعني|هو\b|هي\b|[تيس]\w{3,})\w+){0,2}?\s+(?:لحدوث\s+)?(?:ال|لل|ل)?(?:ال)?فيضان\w*",
    r"(?:دراس\w*|اداره|علم|ابحاث|موضوع|مصطلح\w*|وثائق)\s+(?:ال)?فيضان\w*", r"(?:اجراء\w*|تعليمات|ارشاد\w*|معايير|خطه|خطط)\s+(?:ال)?(?:سلامه|امان|اخلاء)",
    r"(?:ال)?(?:مؤشر|خريطه|خرائط|طبقه|طبقات)\s+(?:(?:ال)?قابلي\w*\s+)?(?:(?:ال)?(?:خطر|مخاطر|خطوره)\s+)?(?:ال|لل|ل)?فيضان\w*",
    r"(?:ال)?فئ(?:ه|ات)\s+(?:ال)?(?:مؤشر|قابلي\w*)", r"(?:خطر\s+)?(?:ال)?فيضان\w*\s*\(?\s*fhi\)?",
    r"(?:فحص|تقييم|مشروع|تحليل)\s+(?:\w+\s+){0,3}(?:ل|لل|من\s+)?خطر\s+(?:ال)?فيضان\w*",
    r"flood\s+(?:hazard|risk|susceptibility)\s+(?:index|map|class\w*|layer)", r"(?:flood\s+)?susceptib\w*(?:\s+to\s+flood\w*)?", r"\bfhi\b")]

# ---- what a sentence may not claim
_FLOOD = (rf"{_P}(?:فيضان\w*|سيول\w*|سيل|سيلا|طوفان\w*|غرق\w*|غمر\w*|انغمار|مغمور\w*|غارق\w*|غرقان\w*|تحت\s+(?:ال)?(?:ماء|مياه|مي|ميه)|نهرا|بحيره|بركه\s+مياه)(?!\w)"
          rf"|{_V}(?:غرق|ن?غمر|فيض|طوف)\w*|\bflood\w*|\binundat\w*|\bsubmerg\w*|\bunder\s?water\b")
_DANGER = rf"{_P}(?:خطر\w*|خطير\w*|خطور\w*|مخاطر\w*|اخطار|اخطر\w*|مهدد\w*|تهديد\w*|معرضه?\s+لل\w+)(?!\w)|\bdanger\w*|\brisk\w*|\bthreat\w*"
_SAFE = (rf"{_P}(?:امن|امنا|امنه|امنين|امان\w*|سلامه|سليمه|سالم\w*|محمي\w*)(?!\w)|{_P}(?:قلق|اطمئن\w*|اطمن\w*|مطمئن\w*|اطمئنان)(?!\w)|{_V}(?:قلق|خاف|طمئن)\w*"
         r"|(?:لا|ما|بدون|دون)\s+(?:في\s+|داعي\s+لل?)?خوف|كل\s+شي\w*\s+(?:تمام|بخير)|(?:لن|ما\s+(?:رح|راح|ح))\s+(?:ي|ت)(?:حدث|صير|حصل)\s+(?:اي\s+)?(?:شي\w*|مشكل\w*|حاج\w*)|(?<!\w)بخير(?!\w)|تحت\s+السيطره|(?:في|ب)\s*(?:وضع|حال\w*|امان)\s+(?:جيد\w*|ممتاز\w*)|(?:اي\s+)?(?:اذي|اذيه|مكروه)(?!\w)|\bfine\b|(?:ي|ت|س|ست|سي)?نجو\w*(?!\w)|ما\s+علي\w*\s+(?:اي\s+)?(?:شي\w*|خوف|خطر)|\bsafe\w*|\bsecure\b|\bworr(?:y|ied)\b")
_CHANCE = rf"{_P}(?:احتمال\w*|محتمل\w*|مرجح\w*|فرصه|فرص)(?!\w)|\bprobab\w*|\blikel\w*|\bchances?\b"
_WATER = rf"(?:{_P}(?:مياه|ماء|مي|ميه|سيل|سيول|جريان|فائض)(?!\w)|\b(?:water|runoff)\b)"
_MOVES = (rf"(?:{_V}(?:صل|وصل|دخل|خرج|طلع|نبع|جري|تجه|توجه|نتقل|تدفق|تسرب|تسلل|جتاح|حاصر|غطي|تحرك|نحدر|تراكم|ت?جمع|فوت|مر|صعد|بقي|قترب|هدد|حيط|متلئ|متلي|رتفع|علو|اتي|اتيه|يجي|جي)\w*"
          rf"|{_P}(?:وصول\w*|دخول\w*|خروج\w*|تدفق\w*|تسرب\w*|تجمع\w*|تراكم\w*|انتقال\w*|قادم\w*|خارج\w*|واصل\w*|داخل\w*|يصلها|محاط\w*|محاصر\w*|مليئ\w*|ممتلئ\w*|بوصل\w*|بدخل\w*|بفوت\w*)(?!\w)"
          r"|\b(?:reach|enter|arriv|flow|com(?![pmb])|get|rush|collect|pour)\w*\b)")
_RAIN_WATER = rf"{_P}(?:امطار|مطر)\s+(?:\w+\s+){{0,2}}?{_P}(?:قادم\w*|متجمع\w*|متدفق\w*)|{_V}(?:ت?جمع|تدفق|تسرب|نحدر)\w*\s+(?:\w+\s+)?(?:ال)?(?:امطار|مطر)"
_ARRIVAL = _RAIN_WATER + rf"|{_WATER}\W+(?:[\w٪%.]+\W+){{0,4}}?{_MOVES}|{_MOVES}\W+(?:[\w٪%.]+\W+){{0,4}}?{_WATER}"
_FROM_SOIL = rf"(?:{_V}(?:خرج|طلع|نبع|فيض)\w*|{_P}(?:خروج|نبوع|طلوع))\s+(?:\w+\s+){{0,4}}?من\s+(?:\w+\s+)?(?:ال)?(?:تربه|ارض)(?!\w)|(?:comes?|coming|emerg\w*)\s+(?:out\s+)?(?:of|from)\s+(?:the\s+)?(?:soil|ground)"
_SCHOOL = r"(?:مدرس|مدارس|دوام|دراسه|صفوف|طلاب|طالبات|تلاميذ|اطفال|اولاد|ابنائ|school|class|student|pupil|kid|child)"
_CLOSE = (rf"(?<!\w)(?:ابقوا|ابقي|خليكم|خلوا|الزموا)\s+(?:\w+\s+)?(?:في\s+|ب)?(?:ال)?(?:بيت|بيوت|منازل|منزل)|صالح\w*\s+لل?(?:دوام|دراسه)|(?:ال)?دوام\s+(?:\w+\s+)?(?:طبيعي|عادي|منتظم|معلق|مستمر|كالمعتاد)|{_P}نقل\s+(?:ال)?(?:طلاب|طلبه|تلاميذ|اطفال)"
          r"|\b(?:go(?:ing)?|send\w*|attend\w*)\b\W+(?:\w+\W+){0,3}?(?:school|class)|\b(?:stay|keep|kept)\w*\W+(?:\w+\W+){0,3}?(?:at\s+)?home|(?:ال)?ذهاب\s+(?:الي|لل?)\s*\w*(?:مدرس|مدارس)"
          rf"|{_P}(?:اخلاء|اخلائها|اخلاءها|اخلو|نخلي|تخلي)(?!\w)|\bevacuat\w*"
          rf"|(?:{_P}(?:اغلاق|اقفال|تسكير|تعطيل|تعليق|الغاء|تاجيل|تاخير|ارسال|عطله|مغلق\w*|مسكر\w*)|{_V}?(?:غلق|سكر|قفل|عطل|علق|فتح)\w*|\b(?:clos|cancel|suspend|shut|open)\w*)\W+(?:\w+\W+){{0,3}}?\w*{_SCHOOL}"
          rf"|{_SCHOOL}\w*\W+(?:\w+\W+){{0,3}}?(?:{_V}(?:غلق|سكر|قفل|عطل|علق|فتح|داوم|ذهب|روح)\w*|(?:ال)?(?:ذهاب|حضور|عادي|بالبيت|البيت)(?!\w)|(?:be\s+)?(?:closed?|cancel\w*|stay\w*|attend))")
_IMPACT = rf"{_V}(?:واجه|عاني|تاثر|تضرر|تاذي|اذي)\w*|{_P}(?:ضرر|اضرار|متضرر\w*|متاثر\w*)(?!\w)"
_DEGREE = rf"(?:درجه|مستوي|مدي)?\s*(?:ال)?(?:تعرض|هشاشه|مخاطره)\s+(?:(?:ال)?مدرس\w*|(?:ال)?مدارس|(?:ال)?منطقه|هنا|\w+\s+لل?فيضان\w*)?\s*(?:هي\s+|هو\s+)?{_LEVEL}"
_FAMILIES = [("water_from_soil", _FROM_SOIL), ("flood_claim", _FLOOD), ("danger_claim", _DANGER), ("safety_claim", _SAFE), ("chance_claim", _CHANCE),
             ("water_arrival", _ARRIVAL), ("closure_claim", _CLOSE), ("concept_level", _DEGREE)]
_FAMILIES = [(code, re.compile(rx)) for code, rx in _FAMILIES]
_IMPACT, _SCHOOL_RX = re.compile(_IMPACT), re.compile(_SCHOOL)
# "the runoff reaches 25.3 mm" is a value, "flows over the land surface" is the meaning of the word
_VALUE = re.compile(rf"{_V}(?:صل|وصل|بلغ|رتفع|تجاوز)\w*(?:\s+(?!\w*(?:مدرس|مدارس)|ضمن|بعد|خلال)\w+){{0,2}}?\s+(?:(?:الي|ل|حتي|حوالي|نحو)\s*)*\d[\d.,]*(?!\d|\s*(?:متر|م|كم|كيلو\w*)(?!\w))|\b(?:reach\w*|up)\s+(?:to\s+)?\d[\d.,]*")
_STANDING = re.compile(rf"{_P}(?:مياه|ماء|مي|ميه)(?!\w)|\bwater\b")                     # "the water rises 25 mm" is not a value of the runoff
_OVER_LAND = re.compile(rf"{_V}(?:سيل|جري|تدفق|تحرك)\w*\s+(?:علي|فوق)\s+(?:ال)?(?:سطح|ارض)(?:\s+(?:ال)?ارض)?|flow\w*\s+over\s+(?:the\s+)?(?:land|ground)")

# ---- limitations
_KNOW = (r"(?:تحديد|(?:ي|ت|ن|ا)حدد|معرفه|(?:ي|ت|ن|ا)عرف|(?:ال)?جزم|(?:ي|ت|ن|ا)جزم|(?:ال)?قول|(?:ي|ت|ن|ا)قول|(?:ال)?تاكيد|(?:ال)?تاكد|(?:ي|ت|ن|ا)ؤكد|(?:ال)?تنبؤ|"
         r"(?:ي|ت|ن|ا)تنبا|ضمان|(?:ي|ت|ن|ا)ضمن|(?:ال)?حكم|(?:ي|ت|ن|ا)حكم|(?:ي|ت|ن|ا)قرر|حساب|(?:ي|ت|ن|ا)حسب|(?:ي|ت|ن|ا)خبر\w*|اعطاء|تقييم|استنتاج|اعتبار)")
_NO = r"(?<!\w)(?:و|ف|ب)?(?:لا|ليس|ليست|ليسا|لن|لم|ما|مش|غير|ولا)"
_LIMIT = re.compile(
    rf"{_NO}\s+(?:\w+\s+)?(?:(?:ي|ت)عني|معني\w*|معناه\w*|(?:ي|ت)ضمن|ضمان\w*|(?:ي|ت)ثبت\w*|دليل\w*|عمق\w*|ارتفاع\w*|(?:ي|ت|ن)حدد|(?:ي|ت|ن|ا)حسب|محسوب\w*|(?:ي|ت)حاكي|(?:ي|ت)قيس|قياس\w*|"
    rf"(?:ي|ت|ن)تنبا|تنبؤ\w*|توقعا|(?:ي|ت)صف|وصف\w*|وعد\w*|(?:ي|ت)قيم|(?:ي|ت)قرر|(?:ي|ت)قول|(?:ي|ت)ؤكد|(?:ي|ت)شمل|معروف\w*|(?:ي|ت|ن|ا)عرف|نسبه|احتمال\w*|(?:ي|ت)صلح|(?:ي|ت)خبر\w*|(?:ي|ت)كفي|كافي\w*|مقياس\w*|تحذير\w*|انذار\w*|صلاحي\w*|اختصاص\w*|مسؤولي\w*)(?!\w)"
    rf"|{_NO}\s+(?:\w+\s+)?(?:(?:ي|ت|ن)مكن\w*|ممكن|(?:ي|ت|ن|ا)ستطيع|(?:ي|ت|ن|ا|بن|بي|بت|ب)قدر|قادر\w*)\s+(?:\w+\s+){{0,4}}?{_KNOW}"
    r"|(?<!\w)لا\s+يدل\w*\s+علي\s+(?:ان\s+\w+\s+)?(?:ال)?(?:امان|امن|سلامه)"
    r"|\b(?:cannot|can't|can not|does not|doesn't|do not|don't|is not|isn't|not|never)\s+(?:\w+\s+){0,3}?(?:mean|guarantee|determine|say|predict|know|prove|calculate|model|simulate|tell|decide|show|proof|probab\w*|depth|forecast of)")
_WHETHER = re.compile(r"(?<!\w)(?:و|ف)?(?:ان كان\w*|اذا كان\w*|ما اذا|هل|كون)(?!\w)|\bwhether\b")
_OUT_OF_SCOPE = re.compile(r"^\W*(?:\w+\s+){0,2}?(?:لا|غير|ليس)\s+(?:(?:ي|ت|ن)حسب\w*|محسوب\w*|معروف\w*|(?:ي|ت)قاس|مشمول\w*|ممثل\w*|(?:ي|ت|ن)حدد\w*|ضمن|من\s+(?:صلاحي|اختصاص|مسؤولي))")
_TURN = re.compile(r"[؛;]|(?<!\w)(?:و|ف)?(?:لكن\w*|الا\s+ان|مع\s+ذلك|غير\s+ان|بينما|لذلك|لذا|بالتالي|اذن|عليه|فان)(?!\w)|\b(?:but|however|so|therefore|thus)\b")
_GOES_ON = re.compile(r"^\W*(?:او|ولا|ولن|وان|ان|وليس|حتي|فهذا|هذا|or|nor)(?!\w)")
_ASKS = re.compile(r"^\W*(?:و)?(?:هل|اتريد|بدك|تحب|do you|would you)(?!\w).*[؟?]\W*$")

# ---- wrong conclusions from missing data, from zero and by own arithmetic
_MISSING_IS_ZERO = re.compile(r"(?:لا|ما|غير|بدون|غياب|عدم|نقص)\s+(?:\w+\s+){0,3}?(?:ال)?(?:بيانات|توقع\w*)(?!\w).{0,40}?(?<!\w)(?:يعني|اي|لذلك|لذا|اذن|بالتالي|وبالتالي|فان|مما)(?!\w).{0,40}?(?:صفر|لا\s+(?:يوجد\s+|في\s+)?جريان|عدم\s+وجود\s+جريان|بدون\s+جريان)"
                              r"|(?:بيانات|توقع\w*)\s+(?:غير\s+(?:متوفر|موجود|متاح)|ناقص|مفقود)\w*.{0,30}?(?<!\w)(?:يعني|اي|لذلك|لذا|اذن|بالتالي|وبالتالي|فان|فلا)(?!\w).{0,40}?(?:صفر|لا\s+(?:يوجد\s+|في\s+)?جريان|عدم\s+وجود\s+جريان|يوجد\s+جريان)"
                              r"|لا\s+(?:توجد|تتوفر|في)\s+(?:ال)?(?:بيانات|توقع\w*)\W+(?:\w+\s+){0,2}?فال?جريان\s+(?:\w+\s+)?(?:صفر|معدوم)"
                              r"|(?:بيانات|توقع\w*)\s+(?:غير\s+\w+|ناقص\w*|مفقود\w*)\W+فال?جريان\s+(?:\w+\s+)?(?:صفر|معدوم)")
_WHATEVER = re.compile(r"(?:لا|لن|ما|عدم|بدون)\s+(?:\w+\s+){0,3}?(?:ال)?جريان.*(?:حتي\s+لو|حتي\s+اذا|مهما)")
_FLOWS = r"(?:(?<!بدون )(?<!بلا )(?<!دون )(?<!بدون اي )جريان|(?:ي|ت|س)(?:سيل|جري|تدفق|تسرب|نساب|طفو)\w*|يتحول|تتحول|(?:فوق|علي)\s+(?:ال)?(?:سطح|ارض)|runs?\s+off|runoff|flows?)"
_REST = re.compile(r"(?<!\w)(?:و|ف)?(?:ال)?(?:باقي|متبقي|بقيه|فائض|زائد)(?!\w)(?!\s+(?:من\s+)?(?:ال)?(?:مدارس|خلايا|مناطق|منطقه|اماكن|مساحه)\w*)(?:(?!\s(?:لا|لن|لم)\s).){0,40}?"
                   + _FLOWS + r"|(?:كل\s+)?ما\s+(?:زاد|يزيد|تبقي|يتبقي|بقي)(?!\w).{0,40}?" + _FLOWS + r"|\bthe\s+(?:rest|remainder|remaining\s+\w+)\b.{0,40}?" + _FLOWS)
_SYMBOLS = re.compile(r"(?<![a-z])(?:q|runoff)\s*=\s*\(?\s*\(?\s*[a-z]")


# "weighted" and "likely" are the same word in Arabic: behind overlay, mean, sum, factor ... it means weighted; "it is likely that ..." stays a claim
_WEIGHTED = re.compile(r"(?<!\w)((?:و|ب|ل)?(?:ال|لل)?(?:تراكب|متوسط|معدل|مجموع|جمع|تجميع|تحليل|مقارنه|طريقه|عمليه|عوامل|عامل|معايير|طبقات|درجات|درجه|قيم|قيمه|خطي|مكاني|موزون))"
                       r"\s+(?:ال)?مرجح\w*(?:\s+(?:ال)?مرجح\w*)?(?!\s+(?:ان|حدوث|وقوع|حصول|(?:ت|ي)(?:حدث|حصل|كون|قع)))|(?<!\w)(?:ال)?مرجحي\w*")


def _without_names(s: str) -> str:
    s = _WEIGHTED.sub(lambda m: f"{m[1] or ''} موزون ", s)
    for rx in _INDEX:
        s = rx.sub(" مؤشر ", s)
    return s


def _clauses(s: str):
    """(clause, does a limitation of the clause before still hold?)"""
    held = False
    for part in _TURN.split(s):
        held = False
        for piece in re.split(r"[،,:](?!\d)", part or ""):
            if not piece.strip():
                continue
            held = held and bool(_GOES_ON.match(piece))
            yield piece, held
            held = held or bool(_LIMIT.search(piece))


def limited(s: str, start: int) -> bool:
    """Is the word at `start` (text of `plain`) governed by a limitation that stands before it in its own clause?"""
    head = s[:start]
    cut = max((m.end() for m in _TURN.finditer(head)), default=0)
    pieces = [m.end() for m in re.finditer(r"[،,:](?!\d)", head) if m.end() > cut and not _GOES_ON.match(s[m.end():])]
    return bool(_LIMIT.search(s[max([cut, *pieces]):start]))


def unsupported(sentence: str) -> list[str]:
    """Codes of the claims in a sentence of the model that no tool result can support ([] = none)."""
    s = _without_names(re.sub(r"[*_`#]", "", plain(sentence)))
    if _ASKS.match(s):
        return []
    codes = []
    if _MISSING_IS_ZERO.search(s) and not _LIMIT.search(s):
        codes.append("missing_is_zero")
    if _WHATEVER.search(s):
        codes.append("no_runoff_whatever")
    if _SYMBOLS.search(s):
        codes.append("own_formula")                                     # the project writes its equation itself
    if _REST.search(s):
        codes.append("own_arithmetic")                                  # "18 mm stay, the rest is runoff" is wrong: the soil keeps more after Ia
    any_limit = bool(_LIMIT.search(s))
    for clause, held in _clauses(s):
        c = _OVER_LAND.sub(" ", clause if _STANDING.search(clause) else _VALUE.sub(" ", clause))
        first = _LIMIT.search(c)
        for code, rx in _FAMILIES:
            for m in rx.finditer(c):
                # "no water leaves the soil" repeats the wrong picture; only "runoff does not mean water from the soil" is right
                if held or (first and first.start() < m.end() and (code != "water_from_soil" or re.search(r"يعني|معني|ليس|mean", first[0]))):
                    continue
                if any_limit and _WHETHER.search(c[:m.start()]) or _OUT_OF_SCOPE.match(c[m.end():]):
                    continue
                codes.append(code)
                break
        if _IMPACT.search(c) and _SCHOOL_RX.search(c) and not held and not first:
            codes.append("impact_claim")
    return list(dict.fromkeys(codes))


# ------------------------------------------------------------------------------------------------ the question
_ABOUT_TEXTS = re.compile(r"(?:وثيق|وثائق|دراس(?:ه|ات)(?!\w)|مصطلح|تعريف|مراجع|ابحاث|اجراء|احتياط|ارشاد|نصائح|توصي|خطه|خطط|(?:ال)?فرق\s+بين|(?<!\w)(?:كيف|ليش|لماذا|اسباب|سبب)(?!\w)"
                          r"|شو\s+(?:لازم\s+)?(?:نعمل|نسوي|اعمل)|ماذا\s+(?:نفعل|يجب|افعل)|\bhow\b(?!\s+(?:likely|probable|dangerous|risky|safe|high|much))|\bwhy\b|\bdocument|\bstudy\b|\bplan\b|\bmeasures\b|\bdefinition)")
_GUIDANCE = re.compile(r"(?<!\w)(?:و|ب|ل|لل|ك)?(?:ال)?(?:حمايه|وقايه|توجيهات|استعداد\w*|جاهزيه)(?!\w)|(?<!\w)(?:ن|ا|ت)حمي(?!\w)|(?<!\w)(?:ال)?ادله(?!\w)|دليل\s+(?:ال)?(?:ارشاد|توجيه|حمايه|وقايه|طوارئ)"
                       r"|\bprotect\w*|\bguidance\b|\bguidelines?\b|\bpreparedness\b|\bmanuals?\b")
_YES_NO = re.compile(r"^\W*(?:و|ف)?(?:طيب\s+)?(?:هل|is|are|will|does|do|can)(?!\w)")
_IS_IT_SAFE = re.compile(r"(?<!\w)(?:هل|يعني|معناه|معناته|اعتبار\w*|(?:ا|ن|ت|ي)عتبر\w*|is|are|mean\w*|means)(?!\w).{0,80}?(?<!\w)(?<! مكان )(?<! اماكن )(?<! تصميم )(?:امن|امنه|امنا|بامان|ب\s*امان|safe)(?!\w)(?!\s+(?:place|design|room))")
_MEANS = re.compile(r"(?:(?<!\w)(?:و)?(?:شو|ايش|ما|ماذا|وش)\s+(?:هو\s+|هي\s+)?(?:(?:ب|ي|ت)?(?:ي|ت)?عني|معني\w*|المقصود|المعني)|(?<!\w)(?:اشرح\w*|عرف\w*|وضح\w*|فسر\w*)(?!\w)|معني|يعني\s+(?:شو|ايش)"
                    r"|\bwhat\s+(?:is|does|do you mean)\b(?!\s+(?:the\s+)?(?:probab|chance|risk|odds|likel))|\bmeaning\b|\bexplain\b|\bdefine\b)")
_WHAT_IS_RUNOFF = re.compile(r"(?<!\w)(?:شو|ايش|ما|وش)\s+(?:هو\s+|هاد\s+|هذا\s+)?(?:ال)?جريان(?:\s+(?:ال)?(?:سطحي|محسوب|مباشر))?\s*[؟?]*\s*$")
_Q_SAFE = re.compile(rf"{_P}(?:امن|امنا|امنه|امنين|امان|سليمه|بخير|اخطر\w*|خطر\w*|خطير\w*|مخاطر\w*|خوف|قلق|مهدد\w*)(?!\w)|{_V}(?:خاف|قلق)\w*|(?<!\w)اخاف|\bsafe\w*|\bdanger\w*|\brisk\w*|\bthreat\w*|\bworr\w*")
_Q_CHANCE = re.compile(_CHANCE + r"|(?:نسبه|قديش|كم)\s+(?:ال)?(?:خطر|فيضان|غرق)|\bodds\b")
_Q_CLOSE = re.compile(_CLOSE + rf"|(?:في|فيه|بدنا|رح يكون)\s+دوام|(?<!\w)(?:ب|ن|ا|ي|ت|س|ح){{1,3}}داوم\w*|(?<!\w)(?:ب|ن|ا|ي|ت|س|ح){{0,3}}(?:اجل|دوام)\w*\s+(?:ال)?(?:دوام|طلاب|مدارس|مدرسه)|(?:ابعت|نبعت|نبعث|ابعث|ارسل|نرسل|اودي|نودي|بعث|ارسال|نروح|اروح|يروح\w*|نذهب|اذهب|\bsend\w*)\W+(?:\w+\W+){{0,3}}?\w*{_SCHOOL}")
_Q_FLOOD, _Q_ARRIVAL = re.compile(_FLOOD), re.compile(_ARRIVAL + rf"|{_MOVES}\W+(?:\w+\W+){{0,3}}?{_WATER}")
_VERIFIED_COUNT = re.compile(r"(?<!\w)(?:كم|قديش|عدد)(?!\w)")


def parts(question: str) -> list[str]:
    """The separate questions of one message."""
    return [x.strip() for x in re.split(r"(?<=[؟?؛;])\s*|\n+|(?<=[^\W\d]{2}[.!])\s+", str(question or "")) if re.search(r"\w", x)]


def _asks_guidance(text: str) -> bool:
    return bool(_ABOUT_TEXTS.search(text) or _GUIDANCE.search(text) and not _YES_NO.search(text))


def topics(question: str, before: str = "") -> list[str]:
    """The decisions a question asks for, in the order of LEADS. `before` = the user's previous question, for a short follow-up ("and tomorrow?").

    When one part asks for texts or guidance, every part is judged by itself: "how many schools? Which guidance protects schools from floods?"
    asks for no decision, "what does the guide advise? Will the school flood?" does."""
    pieces = parts(question)
    if len(pieces) > 1 and any(_asks_guidance(plain(x)) for x in pieces):
        found = {t for x in pieces for t in topics(x)}
        return [t for t in LEADS if t in found]
    q, whole = _without_names(plain(question)), plain(question)
    if _ABOUT_TEXTS.search(whole) and _IS_IT_SAFE.search(whole):         # "do the documents say that it is safe?"
        return ["safety"]
    if not q.strip() or _asks_guidance(whole):
        return []
    found = set()
    if _Q_CLOSE.search(q):
        found.add("closure")
    if not _MEANS.search(q) or re.search(r"(?<!\w)(?:بكرا|بكره|غدا|الغد|اليوم)(?!\w)|\b(?:tomorrow|today)\b", q):
        arrival = _Q_ARRIVAL.search(_OVER_LAND.sub(" ", _VALUE.sub(" ", q)))
        if arrival and _SCHOOL_RX.search(q):
            found.add("arrival")
        if _Q_CHANCE.search(q):
            found.add("probability")
        if _Q_SAFE.search(q):
            found.add("safety")
        if _Q_FLOOD.search(q):
            found.add("flood")
    if not found and before and (only_changes_rain(question) or len(q.split()) <= 3 and not _VERIFIED_COUNT.search(q) and re.match(
            r"\W*(?:و|طيب|ماذا عن|شو عن|and\b|what about)", q)):
        return topics(before)                                           # "and in Huwara?" asks the same thing again
    return [t for t in LEADS if t in found]


def other_parts(question: str) -> bool:
    """Does the message also ask for something that is no such decision (a number, a list, what a document says)?"""
    return any(not topics(x) and len(x.split()) >= 3 and not only_changes_rain(x) and (x.rstrip().endswith(("؟", "?")) or _REQUEST.search(plain(x))) for x in parts(question))


_REQUEST = re.compile(r"(?<!\w)(?:و)?(?:كم|قديش|عدد|اعرض|اعطني|اعطيني|اذكر|احسب|ما|ماذا|شو|وين|اين|كيف|how|what|which|list|show|give|count)(?!\w)")


def asks_texts(question: str) -> bool:
    return bool(_ABOUT_TEXTS.search(plain(question)))


_ONLY_RAIN = re.compile(r"^\W*(?:و|طيب|شو|ماذا|عن|اذا|لو|and|what|about|if|\s)*\s*(?:(?:بعد\s+)?(?:بكرا|بكره|غدا|غد|الغد|اليوم)|tomorrow|today|(?:(?:لو|اذا)\s+)?(?:نزل\w*|كان\w*|صار\w*)?\s*(?:(?:ال)?مطر\s+)?\d+(?:\.\d+)?\s*(?:ملم|مم|mm))\W*$")


def only_changes_rain(question: str) -> bool:
    """"And tomorrow?", "and with 60 mm?": the same question with other rain."""
    return bool(_ONLY_RAIN.match(digits(plain(question))))


_SOURCES = re.compile(r"(?<!\w)(?:و|ب)?(?:ال)?(?:مصادر|مصدر)\s+(?:كل\s+|جميع\s+)?(?:ال)?(?:بيانات|معلومات|معطيات|طبقات|داتا|بياناتكم|بياناتك|معلوماتكم|معلوماتك|مشروع|نظام|خرائط)"
                      r"|من\s+(?:وين|اين)\s+(?:\w+\s+){0,2}?(?:ال)?(?:بيانات|معلومات|داتا|بياناتكم|بياناتك|معلوماتكم)|(?:جهات|جهه)\s+(?:\w+\s+){0,3}?(?:ال)?بيانات"
                      r"|\b(?:data|information)\s+sources?\b|\bsources?\s+of\s+(?:\w+\s+){0,3}?(?:data|information|layers?)\b|\bwhere\b.{0,30}\bdata\b.{0,20}\b(?:from|come)\b")


def asks_sources(question: str) -> bool:
    """"Where do your data come from?": the question about all sources, not about the source of one layer."""
    q = plain(question)
    return bool(_SOURCES.search(q)) and not re.search(r"(?:مصدر|source)\s+(?:ال)?(?:بيانات|معلومات|data)\s+(?:ال)?(?:مطر|امطار|مدارس|سكان|توقع\w*|تربه|جريان)", q)


# The record of the forecast in use: its day, its model run, its period, its source, its last update. Not its rain, not a place, not a method.
_FORECAST = re.compile(r"(?<!\w)(?:و|ب|ل)?(?:ال|لل)?(?:توقع|توقعات\w{0,3}|تنبؤ|تنبؤات)(?!\w)|\bforecasts?\b")
_RECORD = re.compile(r"(?<!\w)(?:و|ب|ل)?(?:ال)?(?:تاريخ\w{0,2}|تواريخ|فتره|الفتره|مده|زمنيه|مصدر\w{0,2}|مصادر\w{0,2}|جهه|تحديث\w{0,2}|حديث\w{0,2}|(?:ت|ي|ا|ان)حدث\w{0,2}|محدث\w{0,2}|تشغيل\w{0,2}|صدر\w{0,2}|صدور\w{0,2}|نشر\w{0,2}|"
                     r"(?:ت|ي)غطي\w{0,2})(?!\w)|من\s+(?:وين|اين)(?!\w)|اي\s+يوم(?!\w)|\b(?:dates?|(?:which|what)\s+day|period|source|updated?|published|issued|run|covers?|provider|where)\b")
_OTHER_SUBJECT = re.compile(r"مدرس|مدارس|قابلي|مؤشر|fhi|مساح|سكان|احصا|جريان|فيضان|سيول|معادل|متر|كيلو|ملم|كميه|احتمال|(?<!\w)(?:و)?(?:كم|قديش|قداش|اديش|ليش|لماذا|كيف|اذا|لو|في)(?!\w)(?!\s+(?:عمر|ساعه|حاليا|النظام|الموقع|سيل|المشروع|التطبيق))"
                            r"|\b(?:how|why|much|runoff|schools?|flood\w*|suscept\w*|near|if|mm|method|equation|accura\w*|reliab\w*)\b")


def asks_forecast_record(question: str) -> bool:
    """"Which forecast do you use, for which day, from where?": a question about the published forecast itself."""
    q = plain(question)
    return bool(_FORECAST.search(q) and _RECORD.search(_FORECAST.sub(" ", q))) and not _OTHER_SUBJECT.search(q) and not re.search(r"\d\s*(?:mm|ملم)", digits(q))


def asks_meaning(question: str) -> bool:
    return bool(_MEANS.search(plain(question)))


def asks_runoff_meaning(question: str) -> bool:
    q = plain(question)
    return bool((re.search(r"جريان", q) or re.search(r"\brun-?off\b", q)) and (_MEANS.search(q) or _WHAT_IS_RUNOFF.search(q)) and not re.search(r"لا\s+جريان|no_modelled", q))


# A question made only of these words and of words with an attached pronoun ("its number", "their distance") names no subject.
_NO_SUBJECT = set("""كم قديش عدد هل ما ماذا شو ايش وش وين اين كيف ليش لماذا متى متي مين من اي ايه هي هو هم هن هذه هذا هاي هاد هاذ هدول هؤلاء تلك ذلك هذول اللي التي الذي
 يوجد توجد في فيه فيهم منها منهم عنها عنه لها له لهم عليها عليه اليها بها كلها جميعها كلهم طيب و يا رجاء لو سمحت بالضبط الان اليوم غدا بكرا بكره الغد واحده واحد اثنين
 اعرض اعرضها اعرضهم اذكر اذكرها اذكرهم اعطني اعطيني احسب احسبها اشرح اشرحها وضح عرف حدد قل لي لنا تكون يكون كانت كان
 how many much are is was were there it its them they their these those this that what which where when why who about the a an of and in on to do does tell me us show list give please
 count number total all any one ones exist tomorrow today now then value""".split())


def names_no_subject(question: str) -> bool:
    """"How many are there?", "what is its value?": only question words and pronouns. Without a conversation or a selected place nobody can tell what is meant."""
    q = re.sub(r"[^\w\s]", " ", plain(question))
    words = [w for w in q.split() if w]
    def empty(w):
        bare = w[1:] if w[0] in "وف" and len(w) > 2 else w
        return w in _NO_SUBJECT or bare in _NO_SUBJECT or re.fullmatch(r"\w{2,}(?:ها|هم|هن)", bare) and not _SCHOOL_RX.search(bare) and bare not in ("مهم", "اهم", "الاهم")
    return bool(words) and all(empty(w) for w in words)


# The flood hazard index after its source: Shadeed (2019), pp. 7-12 (nine factors, scores 1-9, weights by AHP with sum 1, weighted sum, five classes by natural breaks).
# Range and breaks of the raster used here: docs/METHODOLOGY.md, sections 1 and 2a. The paper does not publish the numbers of the breaks.
FHI_MEANING = ("**مؤشر خطر الفيضان (FHI)** رقم ثابت يصف قابلية المكان للفيضان بحسب خصائصه العامة. لا يتغيّر مع مطر يوم محدد.\n\n"
               "- **كيف يُحسب:** تدخل فيه تسعة عوامل: رقم المنحنى (CN)، والمعدل السنوي للأمطار، وتجمّع الجريان، وكثافة التصريف، وارتفاع السطح، والانحدار، وغطاء الأرض، "
               "والبعد عن شبكة التصريف، والكثافة السكانية. يأخذ كل عامل درجة من 1 إلى 9، وتُضرب الدرجة في وزن العامل (الأوزان محسوبة بطريقة AHP ومجموعها 1)، ثم تُجمع النتائج.\n"
               "- **كيف تُقرأ قيمه:** المقياس من 1 إلى 9 هو لدرجات العوامل. أما قيم المؤشر نفسه في الخريطة المستخدمة فتقع بين 1.83 و7.51، "
               "وتُقسم إلى خمس فئات من «منخفضة جدًا» إلى «مرتفعة جدًا» بالحدود 3.77 و4.63 و5.13 و5.65. القيمة الأكبر تعني قابلية أكبر.\n"
               "- **ما لا يعنيه:** المؤشر ليس الجريان السطحي المحسوب، فالجريان كمية بالملم تتغيّر مع المطر. وهو ليس نسبة احتمال، ولا يبيّن إن كان فيضان قد حدث أو سيحدث.\n\n"
               "(المصدر: Shadeed, S. (2019). GIS-based flood hazard mapping in the West Bank, Palestine, pp. 7–12. حدود الفئات حسبها المشروع من الخريطة بطريقة الفواصل الطبيعية التي تذكرها الدراسة، لأن الدراسة لم تنشر أرقامها.)")
FHI_MEANING_EN = ("The **Flood Hazard Index (FHI)** is a fixed number that describes how susceptible a place is to flooding because of its general characteristics. It does not change with the rain of a given day.\n\n"
                  "- **How it is calculated:** nine factors are used: runoff curve number (CN), average annual rainfall, flow accumulation, drainage density, surface elevation, slope, surface cover, "
                  "distance from the drainage network and population density. Each factor gets a score from 1 to 9, the score is multiplied by the weight of the factor (weights from AHP, their sum is 1), and the results are added.\n"
                  "- **How to read the values:** the scale from 1 to 9 belongs to the scores of the factors. The values of the index itself lie between 1.83 and 7.51 in the map used here. "
                  "They are divided into five classes, from very low to very high, at 3.77, 4.63, 5.13 and 5.65. A higher value means higher susceptibility.\n"
                  "- **What it does not mean:** the index is not the calculated runoff, which is an amount in mm that changes with the rain. It is not a probability, and it does not say that a flood happened or will happen.\n\n"
                  "(Source: Shadeed, S. (2019). GIS-based flood hazard mapping in the West Bank, Palestine, pp. 7–12. The project calculated the class limits from the map with the natural breaks method named in the study, because the study does not publish the numbers.)")
_FHI_NAME = re.compile(r"(?:ال)?مؤشر\s+(?:(?:ال)?قابلي\w*\s+)?(?:(?:ال)?(?:خطر|مخاطر|خطوره)\s+)?(?:ال|لل|ل)?فيضان\w*|(?:ال)?قابلي\w*\s+(?:العامه\s+)?(?:لل|ل|ال)فيضان\w*"
                       r"|flood\s+(?:hazard|susceptibility)(?:\s+index)?|susceptibility\s+index|\bfhi\b")
_FHI_WORDS = set("""ما ماذا شو ايش وش هو هي هذا هاد معني معناه معناها المعني المقصود مقصود ب تعريف مفهوم مصطلح اشرح اشرحلي اشرحي شرح وضح وضحلي وضحي عرف عرفلي عرفي فسر فسرلي لي لنا كيف يحسب تحسب
 بيحسب بنحسب نحسب حساب يتم طريقه بطريقه بسيطه مبسطه بسيط ببساطه باختصار بالضبط يعني بيعني تعني و او المستخدم هنا عندكم مشروعكم المشروع في هون رجاء ممكن
 what is the a an does do you mean by meaning of define definition explain explanation describe can could please me to us how calculated computed it stand for stands used here in this project simple simply words terms briefly""".split())
_RUNOFF_WORDS = {"الجريان", "جريان", "والجريان", "السطحي", "سطحي", "المحسوب", "runoff", "surface", "run", "off", "الفرق", "فرق", "بين", "difference", "between", "and", "وبين", "عن", "يختلف", "calculated"}


def asks_fhi_meaning(question: str) -> tuple[bool, bool]:
    """(asks what the index is, asks for runoff in the same question). Only when nothing else is in the question: "what does FHI 6.5 at NBL-1024 mean?" is about a result."""
    q = plain(question)
    if not _FHI_NAME.search(q):
        return False, False
    rest = set(re.sub(r"[^\w\s]", " ", _FHI_NAME.sub(" ", q)).split()) - _FHI_WORDS
    rest = {w for w in rest if not (w[0] in "وب" and w[1:] in _FHI_WORDS)}
    runoff = bool(rest & {"الجريان", "جريان", "والجريان", "runoff"}) and rest <= _RUNOFF_WORDS
    return not rest or runoff, runoff


def asks_equation(question: str) -> bool:
    q = plain(question)
    return bool(re.search(r"جريان|run-?off|scs|curve number|رقم المنحني", q) and re.search(r"معادل\w*|قانون|صيغه|equation|formula", q))


# ------------------------------------------------------------------------------------------------ the answer
def lead(found: list[str]) -> str:
    """At most two fixed statements; that nothing is promised is always among them."""
    parts = [LEADS[t] for t in found[:2]]
    if not any(t in found[:2] for t in ("safety", "flood")):
        parts.append(NOT_A_PROMISE)
    return "\n\n".join(parts)


def result_lines(payloads: list[dict]) -> list[str]:
    """The tool results of a sensitive question in fixed sentences: facts, the first schools, and how to read zero and missing values."""
    out, statuses = [], set()
    for p in payloads:
        s = p.get("simple") or {}
        out += compose.headline(p)
        if p.get("tool") in ("schools_near", "schools_in_area"):
            statuses |= {k for k, n in (((s.get("group") or {}).get("all_results_summary") or {}).get("by_runoff_status") or {}).items() if n}
            rows = [compose.school_row(x) for x in s.get("schools") or []]
            for r in rows[:5]:
                cls = compose.CLASS_AR.get(r["fhi_class"], "غير متوفرة")
                q = f"، الجريان المحسوب {r['runoff_mm']:g} مم" if r["runoff_mm"] is not None else ""
                out.append(f"- {r['name']} ({r['school_id']}): قابلية الفيضان العامة {cls}{q}.")
            if len(rows) > 5:
                out.append("بقية المدارس في الجدول.")
        elif (b := s.get("part2_modelled_runoff") or s.get("modelled_runoff") or {}).get("status"):
            statuses.add(b["status"])
    if statuses == {"no_modelled_runoff"}:
        out.append("لا يوجد جريان محسوب ضمن 500 م في هذه النتيجة، وهذا ليس ضمانًا للسلامة.")
    if "insufficient_data" in statuses:
        out.append("نقص البيانات لا يعني أن الجريان صفر.")
    return list(dict.fromkeys(out))
