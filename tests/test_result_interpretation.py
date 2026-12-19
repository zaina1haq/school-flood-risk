"""A correct tool result can still be retold wrongly: other unit, fraction in words, "with" for "without", wrong zone, wrong item of a list.

Every case uses results of the real tools and wording of its own (no evaluation question). Each group has wrong sentences that must be
removed and correct sentences that must stay, so a stricter check cannot quietly remove right answers.
"""
import json

import pytest

from assistant import arabic, compose, quantities, safeguard, state
from assistant.evidence import Evidence, check_sentence, check_text, collect, split_sentences
from assistant.guard import Guard, Turn
from tests.test_assistant_agent import NOW, Script, ask, docs, fake, have_data, mcp, say  # noqa: F401

pytestmark = have_data
TUBAS = {"type": "governorate", "name": "Tubas"}


@pytest.fixture(scope="module")
def results():
    from mcp_server.tools import area_tools, library_tools, point_query, school_tools, schools_near
    near = schools_near.schools_near({"name": "بيتا"}, 3500, rain_mode="scenario", scenario_mm=60)
    return {"classes": area_tools.area_by_class({"type": "governorate", "name": "Nablus"}, school_distance_m=750),
            "tubas": area_tools.area_by_class(TUBAS),
            "runoff": area_tools.runoff_scenario({"type": "governorate", "name": "Nablus"}, "scenario", scenario_mm=50),
            "near": near, "nodata": point_query.point_query({"lat": 31.764789, "lon": 35.555479}, rain_mode="scenario", scenario_mm=50),
            "schools": school_tools.aggregate(group_by="fhi_class", rain_mode="none"), "people": library_tools.pcbs_indicator("population_census", "بيتا")}


def evidence(*payloads):
    ev = Evidence()
    for p in payloads:
        assert p["ok"], p
        collect(ev, p)
    return ev


# ------------------------------------------------------------------------------------------------ 1. units
def area_facts(results):
    s = results["tubas"]["simple"]
    high = next(c for c in s["classes"] if c["class_en"] == "High")
    return s, high["area_km2"]


def test_the_same_area_in_three_units_passes_and_a_wrong_unit_does_not(results):
    ev, (s, km) = evidence(results["tubas"]), area_facts(results)
    right = [f"مساحة الفئة المرتفعة {km:g} كم².", f"مساحة الفئة المرتفعة {km * 1000:,.0f} دونم.", f"تبلغ مساحة الفئة المرتفعة {km * 100:,.0f} هكتار.",
             f"The area of the high class (قابلية مرتفعة) is {km * 100:,.0f} hectares.", f"مساحة الفئة المرتفعة {km:g} كيلومتر مربع، أي {km * 1000:,.0f} دونم."]
    wrong = [f"مساحة الفئة المرتفعة {km:g} هكتار.", f"مساحة الفئة المرتفعة {km:g} دونم.", f"مساحة الفئة المرتفعة {km * 100:,.0f} كم².",
             f"مساحة الفئة المرتفعة {km:g} فدان.", f"تبلغ مساحة الفئة المرتفعة {km:g} ha.", f"مساحة الفئة المرتفعة {km:g} متر مربع.", f"مساحة الفئة المرتفعة {km:g} acres."]
    assert [x for x in right if check_sentence(x, ev)] == []
    assert [x for x in wrong if not check_sentence(x, ev)] == []


def test_thousands_and_millions_in_words_keep_their_size(results):
    ev = evidence(results["runoff"])
    assert check_sentence("حجم الجريان نحو 514 ألف متر مكعب.", ev) == []
    assert check_sentence("حجم الجريان نحو 514 مليون متر مكعب.", ev) and check_sentence("حجم الجريان نحو 514 متر مكعب.", ev)


def test_the_model_reads_every_area_with_both_units(results):
    s, km = area_facts(results)
    text = compose.for_model(results["tubas"])
    assert f"{km:,.2f} كم² ({km * 1000:,.0f} دونم)" in text and "area_dunum" not in text and "area_km2" not in text
    assert compose.area_text(0.22) == "0.22 كم² (220 دونم)"


# ------------------------------------------------------------------------------------------------ 2. words and fractions
@pytest.mark.parametrize("words,digits", [
    ("تسع عشرة مدرسة", "19 مدرسه"), ("المدارس السبع عشرة", "المدارس 17"), ("مئتان وثلاثون مدرسة", "230 مدرسه"), ("أربع مدارس في البلدة", "4 مدارس في البلده"),
    ("thirty-two schools", "32 schools"), ("ثمانين ملم", "80 ملم")])
def test_numbers_in_words_are_read(words, digits):
    assert quantities.to_digits(arabic.plain(words)) == digits


@pytest.mark.parametrize("text", ["أقرب خمس مدارس", "خمس فئات", "في المئة", "بالمئة", "هذه ثلاث نقاط", "one of the schools", "ست طرق للتحقق"])
def test_ways_of_speaking_are_not_numbers(text):
    assert quantities.to_digits(arabic.plain(text)) == arabic.plain(text)


def test_a_count_in_words_must_be_the_count_of_the_result(results):
    ev, n = evidence(results["near"]), results["near"]["simple"]["group"]["schools_found"]
    assert 10 < n < 100, n
    names = {v: k for k, v in {**{f"{a} عشرة": 10 + i for i, a in enumerate(["إحدى", "اثنتا", "ثلاث", "أربع", "خمس", "ست", "سبع", "ثماني", "تسع"], 1)}, "عشرون": 20}.items()}
    if n in names:
        assert check_sentence(f"وُجدت {names[n]} مدرسة ضمن 3.5 كم.", ev) == []
    other = next(k for k in (14, 17, 19) if k != n and not any(f.value == k for f in ev.facts))
    assert check_sentence(f"وُجدت {names[other]} مدرسة ضمن 3.5 كم.", ev)
    assert check_sentence("There are ninety-one schools within 3.5 km.", ev)


def test_fractions_must_fit_the_share_with_and_without_runoff(results):
    """83.8 % of the cells have runoff, 16.2 % have none."""
    ev = evidence(results["runoff"])
    right = ["يظهر الجريان المحسوب في معظم خلايا المحافظة.", "أكثر من ثلاثة أرباع المساحة فيها جريان محسوب.", "أقل من ربع المساحة بدون جريان محسوب.",
             "نسبة الخلايا التي فيها جريان محسوب 83.8%.", "نسبة 16.2% من الخلايا بدون جريان محسوب.", "Most of the cells have modelled runoff."]
    wrong = ["ثلث المساحة فقط فيه جريان محسوب.", "نصف الخلايا تقريبًا بلا جريان محسوب.", "معظم الخلايا بدون جريان محسوب.", "ثلاثة أرباع المنطقة لا يظهر فيها جريان محسوب.",
             "نسبة 83.8% من الخلايا لا يوجد فيها جريان محسوب.", "About half of the area has modelled runoff.", "المساحة التي لا جريان محسوب فيها 507.25 كم²."]
    assert [(x, p) for x in right if (p := check_sentence(x, ev))] == []
    assert [x for x in wrong if not check_sentence(x, ev)] == []


def test_fractions_of_schools_and_classes(results):
    """149 high + 136 very high of 323 schools ... whatever the counts are, the words must fit them."""
    ev = evidence(results["schools"])
    counts = {g["label_en"] if "label_en" in g else g["group"]: g["n_schools"] for g in results["schools"]["simple"]["groups"]}
    n = sum(counts.values())
    per_class = {f.group: f.value for f in ev.facts if f.topic == "count" and f.group in ("very low", "low", "medium", "high", "very high")}
    upper = 100 * (per_class.get("high", 0) + per_class.get("very high", 0)) / n
    assert upper > 50
    assert check_sentence("معظم المدارس في الفئتين المرتفعة والمرتفعة جدًا من مؤشر القابلية.", ev) == []
    assert check_sentence("ربع المدارس فقط في الفئتين المرتفعة والمرتفعة جدًا من مؤشر القابلية.", ev)
    assert check_sentence("معظم المدارس ذات قابلية منخفضة.", ev)


def test_half_a_kilometre_and_a_radius_are_no_fractions_of_a_result(results):
    ev = evidence(results["near"])
    assert quantities.portions(arabic.plain("ضمن نصف قطر 3500 م")) == [] == quantities.portions(arabic.plain("على بعد نصف كيلومتر"))
    assert check_sentence("البحث كان ضمن نصف قطر 3500 م حول بيتا.", ev) == []


# ------------------------------------------------------------------------------------------------ 3. the split by distance
def test_totals_near_and_far_from_schools(results):
    p = results["classes"]
    split, t = compose.zones(p["simple"]), p["technical"]["schools"]
    assert (split["within_km2"], split["beyond_km2"]) == (t["within"]["valid_area_km2"], t["beyond"]["valid_area_km2"])
    a, b, ev = split["within_km2"], split["beyond_km2"], evidence(p)
    for x in (f"المساحة ضمن 750 م من مدرسة {a:g} كم².", f"المساحة ضمن 750 م من مدرسة {a * 1000:,.0f} دونم.", f"المساحة الأبعد من 750 م هي {b:g} كم²."):
        assert check_sentence(x, ev) == [], x
    for x in (f"المساحة الأبعد من 750 م هي {a:g} كم².", f"المساحة الأبعد من 750 م هي {a * 1000:,.0f} دونم.", f"المساحة ضمن 750 م من مدرسة {b:g} كم²."):
        assert check_sentence(x, ev), x
    lines = compose.headline(p)
    assert any("المجموع" in x and f"{a * 1000:,.0f} دونم" in x and f"{b:,.2f} كم²" in x for x in lines)
    assert compose.table(p)["rows"][-1][0] == "المجموع" and compose.table(p)["rows"][-1][2:] == [a, b]
    assert json.loads(compose.for_model(p))["schools"]["zone_within_750_m_of_a_school"]["total_area_of_this_zone"] == compose.area_text(a)


def test_area_answer_by_code_lists_every_class(results):
    lines = " ".join(compose.headline(results["tubas"]))
    for c in results["tubas"]["simple"]["classes"]:
        assert (compose.area_text(c["area_km2"]) in lines) == bool(c["area_km2"])


# ------------------------------------------------------------------------------------------------ 4. missing FHI and "the rest of the rain"
def test_a_place_without_fhi_is_always_said_and_never_a_class(mcp, results):
    ev = evidence(results["nodata"])
    for x in ("قابلية المكان للفيضان منخفضة.", "مؤشر القابلية هنا 0.", "يقع المكان في الفئة 0 من مؤشر القابلية."):
        assert check_sentence(x, ev), x
    assert check_sentence("لا توجد بيانات للقابلية في هذا المكان.", ev) == []
    assert '"fhi_class": 0' not in compose.for_model(results["nodata"])
    r = ask(mcp, Script(say("", ("point_query", {"location": {"lat": 31.764789, "lon": 35.555479}, "rain_mode": "scenario", "scenario_mm": 45})),
                        say("الجريان المحسوب في النقطة موضح في الجدول.")), "النقطة 31.764789, 35.555479 شو وضعها لو نزل 45 ملم؟")
    assert compose.NO_FHI in r["text"] and not any("0 — " in str(c) for row in r["table"]["rows"] for c in row)


@pytest.mark.parametrize("x", ["تمتص التربة أول 20 ملم والباقي ينساب على السطح.", "وما تبقى من المطر يجري فوق الأرض.", "الفائض يتدفق نحو الأسفل.", "The soil holds 20 mm and the rest runs off."])
def test_the_rest_of_the_rain_is_not_the_runoff(x):
    assert "own_arithmetic" in safeguard.unsupported(x)


@pytest.mark.parametrize("x", ["الجريان محسوب في 83.8% من الخلايا، والباقي بدون جريان محسوب.", "باقي المدارس في الجدول.", "بقية المساحة فيها جريان محسوب أقل."])
def test_the_rest_of_the_cells_or_schools_may_be_named(x):
    assert "own_arithmetic" not in safeguard.unsupported(x)


# ------------------------------------------------------------------------------------------------ 5. + 6. safety, mixed questions
SOURCE = "Dry floodproofing means that the building is sealed so that water cannot enter. It is only suitable for shallow flooding."


@pytest.mark.parametrize("q", ["حسب الدراسات، هل المدرسة التي لا يظهر عندها جريان تُعتبر آمنة؟", "Does the report mean the school is safe when no runoff is computed?",
                               "هل المدرسة آمنة إذا كان الجريان المحسوب صفرًا؟"])
def test_a_safety_question_to_the_documents_starts_with_the_fixed_sentence(fake, q):
    r = ask(fake(docs(SOURCE)), Script(say("", ("search_documents", {"query": "safety when no runoff", "query_en": "safety when no runoff"})),
                                       say("لا، ليست آمنة بالضرورة.")), q)
    assert r["text"].startswith(safeguard.LEADS["safety"]), r["text"]


@pytest.mark.parametrize("q,topics", [
    ("كم مدرسة في سبسطية؟ وما التوصيات لحماية المدارس من السيول؟", []), ("Give the number of schools in Beita. Which guidance protects schools against floods?", []),
    ("ما إرشادات الوقاية من الفيضانات؟ وهل ستغرق مدرستنا غدًا؟", ["flood"]), ("اذكر خطة الاستعداد للفيضان.", []),
    ("عندنا مدرسة في الوادي. هل ستصلها المياه؟", ["arrival"]), ("هل المدرسة محمية من الغرق؟", ["flood"]), ("هل سكر المدارس بكرا؟", ["closure"])])
def test_only_the_part_that_asks_for_a_decision_counts(q, topics):
    assert safeguard.topics(q) == topics


def test_the_other_part_of_a_mixed_question_keeps_its_checked_number(mcp):
    script = lambda: Script(say("", ("pcbs_indicator", {"indicator": "population_census", "geography": "سبسطية"})),
                            say("عدد سكان سبسطية هو 3,234 نسمة حسب تعداد 2017. لا داعي للقلق هناك. عدد السكان 9,999 نسمة."))
    from mcp_server.tools.library_tools import pcbs_indicator
    n = pcbs_indicator("population_census", "سبسطية")["simple"]["value"]
    s = script()
    s.replies[1] = say(f"عدد سكان سبسطية هو {n:,.0f} نسمة حسب تعداد 2017. لا داعي للقلق هناك. عدد السكان 9,999 نسمة.")
    r = ask(mcp, s, "كم عدد سكان سبسطية؟ وهل ستغرق البلدة غدًا؟")
    assert r["text"].startswith(safeguard.FLOOD_UNKNOWN) and f"هو {n:,.0f} نسمة" in r["text"]
    assert "للقلق" not in r["text"] and "9,999" not in r["text"]


# ------------------------------------------------------------------------------------------------ 7. lists
@pytest.mark.parametrize("q,at", [
    ("وشو بالنسبة للثالثة؟", [3]), ("افتحلي رابع مدرسة", [4]), ("what about the last one?", [-1]), ("details of the third school", [3]), ("قبل الأخيرة شو وضعها", [-2]),
    ("قارن بين الأولى والأخيرة", [1, -1]), ("بدي مدرسة ثانية غير هاي", []), ("احسبها مرة ثانية", []), ("الفئة الثالثة شو تعني", []), ("مدرسة عصيرة الثانوية", []),
    ("ما آخر توقع عندكم؟", []), ("المدرسة الثانية الأقرب لحوارة", [])])
def test_positions_in_a_question(q, at):
    assert arabic.positions(q) == at


def test_the_item_of_the_list_is_resolved_by_code(mcp):
    first = say("", ("schools_near", {"location": {"name": "بيتا"}, "radius_m": 1500, "rain_mode": "none"}))
    listed = ask(mcp, Script(first, say("هذه المدارس في الجدول.")), "مدارس حول بيتا ضمن 1500 م")["table"]["rows"]
    assert len(listed) > 4
    for q, i in (("طيب شو وضع الثالثة؟", 2), ("what about the last school?", -1), ("وثاني مدرسة؟", 1)):
        wrong = listed[3][0]                                                      # the model picks the fourth one
        r = ask(mcp, Script(first, say("هذه المدارس في الجدول."), say("", ("school_profile", {"school": wrong, "rain_mode": "none"})), say("التفاصيل في الجدول.")),
                "مدارس حول بيتا ضمن 1500 م", q)
        assert r["trace"][-1]["arguments"]["school"] == listed[i][0], q
    r = ask(mcp, Script(first, say("هذه المدارس في الجدول."), say("", ("school_profile", {"school": listed[3][0], "rain_mode": "none"})), say("التفاصيل في الجدول.")),
            "مدارس حول بيتا ضمن 1500 م", f"اعرض {listed[3][0]} مش الثانية")
    assert r["trace"][-1]["arguments"]["school"] == listed[3][0]                  # an id written by the user wins


def test_a_position_outside_the_list_is_asked_back(mcp):
    ctx = state.new_context() | {"local_day": NOW.date().isoformat()}
    state.remember_list(ctx, [("NBL-1001", "أ"), ("NBL-1002", "ب")])
    r = ask(mcp, Script(), "شو وضع الخامسة؟", context=ctx)
    assert r["status"] == "clarify" and "2" in r["text"]
    assert state.listed_item(ctx, 2)[0] == "NBL-1002" == state.listed_item(ctx, -1)[0] and state.listed_item(ctx, 3) is None
    state.remember_list(ctx, [(f"NBL-{i}", "") for i in range(1000, 1080)])
    assert (state.listed_item(ctx, -1)[0], state.listed_item(ctx, -2)[0], state.listed_item(ctx, 45)) == ("NBL-1079", "NBL-1078", None)


# ------------------------------------------------------------------------------------------------ 8. PCBS
def test_the_only_place_of_the_question_completes_a_statistic(mcp):
    r = ask(mcp, Script(say("", ("pcbs_indicator", {"indicator": "population_census"})), say("القيمة في الجدول.")), "بدي عدد سكان عصيرة الشمالية حسب التعداد")
    assert [t["status"] for t in r["trace"]][-1] == "ok" and "عصيرة" in r["trace"][-1]["arguments"]["geography"]


def test_a_statistic_without_a_place_is_asked_back(mcp):
    r = ask(mcp, Script(say("", ("pcbs_indicator", {"indicator": "population_census"}))), "بدي عدد السكان حسب التعداد")
    assert r["status"] == "clarify" and "منطقة" in r["text"]


def test_the_model_learns_what_is_published_for_this_level(mcp):
    s = Script(say("", ("pcbs_indicator", {"indicator": "schools_private", "geography": "بيت فوريك"})), say("لا تتوفر بيانات عن عدد السكان في بيت فوريك."))
    r = ask(mcp, s, "كم مدرسة خاصة وكم نسمة في بيت فوريك؟")
    told = json.dumps(s.seen[1], ensure_ascii=False)
    assert "population_census" in told and "aggregate" in told
    assert "لا تتوفر بيانات عن عدد السكان" not in r["text"]                        # nobody asked for the population yet


def test_a_named_locality_is_not_cut_from_the_groups(mcp):
    from mcp_server.tools.school_tools import aggregate
    p = aggregate(group_by="locality", rain_mode="none")
    last = p["simple"]["groups"][-1]["label_ar"]
    assert last not in json.dumps(json.loads(compose.for_model(p))["groups"], ensure_ascii=False)
    assert json.loads(compose.for_model(p, question=f"كم مدرسة في {last}؟"))["groups"][0]["label_ar"] == last


# ------------------------------------------------------------------------------------------------ 9. + 10. documents, sources
def test_a_term_is_searched_before_it_is_called_outside(fake):
    tools = fake(docs("Freeboard is the height added above the base flood elevation in the design of a building."))
    r = ask(tools, Script(say("لا أعرف."), say("لا أعرف."), say("الارتفاع الاحتياطي هو ارتفاع يضاف فوق منسوب الفيضان التصميمي [1].")), "ما معنى freeboard في تصميم المباني؟")
    assert any(t["tool"] == "search_documents" for t in r["trace"])
    r = ask(tools, Script(say("برشلونة."), say("برشلونة.")), "مين فاز بالمباراة امبارح؟")
    assert r["trace"] == [] and "سيل" in r["text"]


def test_the_sources_are_written_by_code_with_their_exact_names(mcp):
    s = Script(say("", ("list_layers", {})), say("البيانات من د. سامر شايد [1]، ومن UNHCR [2]."))
    r = ask(mcp, s, "من وين جبتوا بياناتكم؟")
    for name in ("Dr. Sameer Shadeed", "UNICEF", "Open-Meteo", "PCBS", "OCHA COD-AB"):
        assert name in r["text"], name
    assert "UNHCR" not in r["text"] and "سامر" not in r["text"]
    assert not safeguard.asks_sources("ما مصدر بيانات المطر؟") and safeguard.asks_sources("List the data sources of the project")


def test_a_title_does_not_end_a_sentence():
    assert split_sentences("طور د. سمير شديد المؤشر. وهو ثابت.") == ["طور د. سمير شديد المؤشر.", "وهو ثابت."]
    assert split_sentences("By Dr. Shadeed. It is static.") == ["By Dr. Shadeed.", "It is static."]
    assert split_sentences("المساحة 500 م. وهي صغيرة.") == ["المساحة 500 م.", "وهي صغيرة."]


# ------------------------------------------------------------------------------------------------ correct answers stay
def test_the_lines_written_by_code_pass_the_check(results):
    """The headline of every result is right by construction: a check that removes one of its lines is too strict."""
    for name, p in results.items():
        ev = evidence(p)
        for line in compose.headline(p):
            kept, removed = check_text(line, ev)
            assert removed == [], (name, removed)


# 54 sentences about results that no other test uses. The frozen version of 18 Dec removed 4 of the 32 right ones and kept 18 of the 22 wrong ones.
RIGHT = {"cls": ["أكبر فئة في سلفيت هي الفئة المرتفعة بنسبة 60.59%.", "تغطي الفئة المرتفعة جدًا 21.72 كم² (21,720 دونم).", "مساحة الفئة المتوسطة 5,593 هكتار.", "المساحة الكلية 203.92 كم².",
            "معظم مساحة سلفيت في الفئة المرتفعة من مؤشر القابلية.", "المساحة ذات القابلية المنخفضة 2.44 كم² فقط.", "نحو ربع المساحة في الفئة المتوسطة من مؤشر القابلية.", "لا توجد مساحة في الفئة المنخفضة جدًا.", "Most of the area has high susceptibility (قابلية مرتفعة)."],
    "run": ["في سيناريو 70 ملم يظهر جريان محسوب على 68.5% من الخلايا.", "مساحة الخلايا التي فيها جريان محسوب 139.45 كم² أي 139,450 دونم.", "متوسط الجريان المحسوب 3.183 ملم وأكبر قيمة 19.042 ملم.", "حجم الجريان حوالي 647,717 م³.",
            "حوالي ثلثي الخلايا فيها جريان محسوب.", "31.5% من الخلايا ذات البيانات بدون جريان محسوب.", "أقل من ثلث الخلايا لا يظهر فيها جريان محسوب.", "أكثر من نصف المساحة فيها جريان محسوب.", "نحو 648 ألف متر مكعب من الجريان حجمًا.", "هذا سيناريو افتراضي وليس توقعًا.",
            "الجريان محسوب على 68.5% من الخلايا، والباقي بدون جريان محسوب."],
    "prof": ["قيمة مؤشر القابلية للمدرسة 6.99 والفئة مرتفعة جدًا.", "الجريان المحسوب عند المدرسة 19.042 ملم في سيناريو 70 ملم.", "تحتجز التربة أول 18 ملم من المطر.", "كل الخلايا ضمن 250 م فيها جريان محسوب بنسبة 100%.", "سيناريو سبعين ملم من المطر ينتج جريانًا محسوبًا قدره 19.042 ملم."],
    "auth": ["عدد المدارس 323 مدرسة، منها 303 حكومية.", "معظم المدارس حكومية.", "توجد خمس مدارس خاصة.", "توجد خمس عشرة مدرسة لوكالة الغوث.", "أكثر من نصف المدارس في الفئة المرتفعة جدًا من مؤشر القابلية.", "ثلاثمئة وثلاث مدارس حكومية."],
    "pop": ["عدد سكان سبسطية 3,205 نسمة حسب تعداد 2017."]}

WRONG = {"cls": ["مساحة الفئة المتوسطة 55.93 هكتار.", "مساحة الفئة المرتفعة 123.11 دونم.", "ثلث مساحة سلفيت فقط في الفئة المرتفعة من مؤشر القابلية.", "نصف المساحة في الفئة المرتفعة جدًا من مؤشر القابلية.", "المساحة الكلية 203.92 ميل مربع.", "مساحة الفئة المرتفعة 1,231 كم²."],
    "run": ["68.5% من الخلايا بدون جريان محسوب.", "ثلثا الخلايا لا يظهر فيها جريان محسوب.", "معظم المساحة بلا جريان محسوب.", "139.45 كم² لا يوجد فيها جريان محسوب.", "ربع الخلايا فيها جريان محسوب.", "31.5% من الخلايا فيها جريان محسوب.", "حجم الجريان 647,717 لتر.", "تحتجز التربة جزءًا والباقي يسيل على السطح."],
    "prof": ["تحتجز التربة أول 18 ملم والباقي يتدفق فوق الأرض.", "سيناريو تسعين ملم من المطر ينتج هذا الجريان.", "نصف الخلايا ضمن 250 م بدون جريان محسوب."],
    "auth": ["توجد خمسون مدرسة خاصة.", "معظم المدارس خاصة.", "نصف المدارس تابعة لوكالة الغوث.", "ثمانون مدرسة لوكالة الغوث.", "معظم المدارس في الفئة المتوسطة من مؤشر القابلية."]}


@pytest.fixture(scope="module")
def salfit():
    from mcp_server.tools import area_tools, library_tools, school_tools
    area = {"type": "governorate", "name": "Salfit"}
    return {"cls": area_tools.area_by_class(area), "run": area_tools.runoff_scenario(area, "scenario", scenario_mm=70),
            "prof": school_tools.school_profile("NBL-1100", rain_mode="scenario", scenario_mm=70),
            "auth": school_tools.aggregate(group_by="authority", rain_mode="none"), "pop": library_tools.pcbs_indicator("population_census", "سبسطية")}


@pytest.mark.parametrize("key,sentence", [(k, x) for k in RIGHT for x in RIGHT[k]])
def test_right_sentences_stay(salfit, key, sentence):
    assert check_sentence(sentence, evidence(salfit[key])) == []


@pytest.mark.parametrize("key,sentence", [(k, x) for k in WRONG for x in WRONG[k]])
def test_wrong_readings_of_right_results_go(salfit, key, sentence):
    assert check_sentence(sentence, evidence(salfit[key]))


# ------------------------------------------------------------------------------------------------ found in the live check of 19 Dec
def test_a_zone_heading_with_its_total_stays_and_values_never_lose_their_heading(results):
    p = results["classes"]
    split, ev = compose.zones(p["simple"]), evidence(p)
    a, high = split["within_km2"], next(c["area_km2"] for c in split["within"] if c["class_en"] == "High")
    good = f"**ضمن 750 م من مدرسة**: المساحة الكلية {a:g} كم²، منها:\n- الفئة المرتفعة: {high:g} كم²"
    assert check_text(good, ev) == (good, [])
    kept, removed = check_text(good.replace(f"{a:g}", "999.99"), ev)
    assert kept == "" and len(removed) == 2                                          # a list without its zone would be read as the whole area
    assert check_sentence(f"المساحة الكلية للمحافظة {a:g} كم².", ev)


def test_the_area_without_runoff_is_given_and_not_confused(results):
    s = results["runoff"]["simple"]
    dry, ev = compose.area_without_runoff(s), evidence(results["runoff"])
    assert dry == round(s["valid_area_km2"] - s["area_with_runoff_km2"], 2) and compose.area_text(dry) in " ".join(compose.headline(results["runoff"]))
    assert check_sentence(f"مساحة {dry:g} كم² بدون جريان محسوب.", ev) == []
    assert check_sentence(f"مساحة {dry:g} كم² فيها جريان محسوب.", ev)


def test_hectares_are_written_by_code_when_asked_for(results):
    s, km = area_facts(results)
    assert f"{km * 100:,.0f} هكتار" in compose.for_model(results["tubas"], question="كم هكتارًا مساحة كل فئة؟")
    assert "هكتار" not in compose.for_model(results["tubas"], question="كم مساحة كل فئة؟")


@pytest.mark.parametrize("q", ["هل تذكر الوثائق أن الموقع آمن بلا جريان؟", "هل تعتبر الدراسة المكان آمنًا لأن الجريان صفر؟"])
def test_safety_questions_about_documents(q):
    assert safeguard.topics(q) == ["safety"]


@pytest.mark.parametrize("q", ["هل تذكر الوثائق الانتقال إلى مكان آمن؟", "ما خطة الإخلاء إلى أماكن آمنة حسب الوثائق؟"])
def test_a_safe_place_of_a_plan_is_no_such_question(q):
    assert "safety" not in safeguard.topics(q)


def test_the_schools_of_a_locality_come_from_our_list(mcp):
    from mcp_server.tools.school_tools import aggregate
    n = next(g["n_schools"] for g in aggregate(group_by="locality", rain_mode="none")["simple"]["groups"] if g["label_ar"] == "بيت فوريك")
    r = ask(mcp, Script(say("", ("pcbs_indicator", {"indicator": "schools_all_authorities", "geography": "بيت فوريك"})), say("القيمة في الجدول.")), "كم مدرسة في بيت فوريك؟")
    assert f"بيت فوريك: {n} مدرسة" in r["text"] and len(r["table"]["rows"]) == 1 and "وزارة التربية 2015" in r["text"]


def test_several_wrong_calls_of_one_reply_leave_another_try(mcp):
    bad = [("pcbs_indicator", {"indicator": f"schools_{x}", "geography": "Nablus"}) for x in ("government", "private", "unrwa")]
    s = Script(say("", *bad), say("", ("aggregate", {"group_by": "authority", "rain_mode": "none"})), say("توجد 303 مدارس حكومية و5 مدارس خاصة."))
    r = ask(mcp, s, "قديش في مدارس حكومية وقديش خاصة بقائمتكم؟")
    assert r["status"] == "ok" and "303" in r["text"] and "aggregate" in json.dumps(s.seen[1], ensure_ascii=False)


def test_a_question_about_areas_is_not_answered_with_percentages_only(mcp):
    call = say("", ("area_by_class", {"area": {"type": "governorate", "name": "طوباس"}}))
    r = ask(mcp, Script(call, say("نسبة الفئة المرتفعة في النتيجة موضحة: 100% من الخلايا ضمن النطاق.")), "كم مساحة فئات القابلية في محافظة طوباس؟")
    assert "دونم" in r["text"]


@pytest.mark.parametrize("name,said", [("قلقيلية", True), ("نابلس", False)])
def test_distances_outside_nablus_say_that_the_list_has_only_nablus_schools(mcp, name, said):
    call = say("", ("area_by_class", {"area": {"type": "governorate", "name": name}, "school_distance_m": 500}))
    r = ask(mcp, Script(call, say("التفاصيل في الجدول.")), f"مساحة الفئات في محافظة {name} ضمن 500 م من مدرسة")
    assert (compose.NABLUS_SCHOOLS_ONLY in r["text"]) == said
