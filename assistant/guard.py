"""Checks every tool call of the model before it reaches the MCP server.

1. The tool must be one of the read-only tools the server offers.
2. The arguments must match the tool's JSON schema, and an unknown argument name is an error. (The server
   ignores unknown names, so `distance_m` instead of `radius_m` would silently change the question.)
3. Meaning: a distance, a rain amount, a date, an id or a place name must come from the user, from the
   conversation or from an earlier tool result, never from the model.
4. The map selection and the forecast run of the conversation are inserted here, not written by the model.

A wrong call is sent back to the model with the reason (`reject`). When the missing value can only come from
the user, the agent asks (`clarify`). Harmless repairs (a number written as text, ...) are made and recorded.
"""
from __future__ import annotations

import copy
import difflib
import json
import re
from dataclasses import dataclass, field
from datetime import timedelta

import jsonschema

from assistant import arabic, safeguard
from assistant.state import SELECTION, listed_item

LOCATION_KEYS = {"lat", "lon", "x", "y", "place_id", "name"}
AREA_KEYS = {"governorate": {"type", "name", "pcode"}, "name": {"type", "name", "radius_m"},
             "place": {"type", "place_id", "radius_m"}, "point": {"type", "lat", "lon", "x", "y", "radius_m"},
             "polygon": {"type", "geojson", "crs"}, "study_area": {"type"}}
GOVERNORATES = {"jenin": "جنين", "tubas": "طوباس", "tulkarm": "طولكرم", "nablus": "نابلس", "qalqilya": "قلقيلية",
                "salfit": "سلفيت", "ramallah": "رام الله", "jericho": "أريحا", "jerusalem": "القدس", "bethlehem": "بيت لحم",
                "hebron": "الخليل", "gaza": "غزة", "west bank": "الضفة", "gaza strip": "قطاع غزة", "palestine": "فلسطين"}
DESCRIBING = set("جديده جديد قديمه قديم كبيره كبير صغيره صغير عاليه عالي حديثه حديث امنه امن قويه قوي".split())      # some are also village names
HERE = (r"(?<!\w)هون(?!\w)", r"(?<!\w)هنا(?!\w)", r"هاي\s+(?:ال)?(?:منطقه|نقطه)", r"هذه\s+(?:ال)?(?:منطقه|نقطه)", r"المحدد", r"اللي\s+(?:حددت|رسمت|اخترت)",
        r"التي\s+(?:حددت|رسمت|اخترت)", r"المرسوم")
NEWER = (r"احدث", r"اخر\s+(?:توقع|تحديث|تشغيل)", r"حدث\s+(?:ال)?توقع", r"latest", r"توقع\s+جديد")
QUESTION_WORDS = set("Which What Where How Show Give List Is Are Do Does If In Can Tell Find The For And".split())
FOLLOW_UP = (r"^\s*(?:و|ف(?!ي\s)|طيب|خلي|كمان|نفس|بس\s|غير|بدل)", r"(?:رتب|اعرض|صنف|قارن|احسب|ورجي)\w*(?:هم|ها|هن|هي)(?!\w)", r"(?<!\w)نفس")
# A question without any of these words is about places or the general susceptibility: it does not need a forecast.
RAIN_WORDS = (r"مطر", r"امطار", r"هطول", r"جريان", r"توقع", r"متوقع", r"شتا", r"شتت", r"سيول", r"ملم", r"(?<!\w)rain", r"runoff", r"forecast", r"tomorrow")
WITHOUT_RAIN = (r"(?:بدون|بلا|دون|without)\s+(?:\w+\s+)?(?:ال)?(?:مطر|توقع|rain|forecast)",)
FORECAST_WORDS = (r"توقع", r"متوقع", r"forecast")
HYPOTHETICAL = (r"(?<!\w)(?:اذا|لو|في حال|افترض|سيناريو|if)(?!\w)", r"نزل", r"هطل", r"بنزل")


@dataclass
class Decision:
    action: str                                   # "call" | "reject" | "clarify"
    args: dict = field(default_factory=dict)
    message: str = ""                             # reject: for the model (English); clarify: for the user (Arabic)
    options: list = field(default_factory=list)
    reason: str = ""                              # short code for the trace
    repairs: list = field(default_factory=list)


@dataclass
class Turn:
    """What the guard knows about the current question."""
    question: str
    values: arabic.UserValues
    ctx: dict
    selection: dict | None
    today: object
    seen_ids: set = field(default_factory=set)    # ids returned by tools in this answer
    seen_names: set = field(default_factory=set)  # place names returned by tools in this answer
    earlier_distances: set = field(default_factory=set)   # distances in the user's earlier messages
    unconfirmed: list = field(default_factory=list)   # candidates of an ambiguous search in this answer


def model_schema(tool) -> dict:
    """The tool as the model sees it: the server's name, description and parameters, without pydantic titles.

    `run_id` is left out (the agent manages the run). `search_documents` gets one extra field, `query_en`, that
    the agent turns into a second search (assistant/documents.py)."""
    p = copy.deepcopy(tool.input_schema)

    def strip(x):
        if isinstance(x, dict):
            if isinstance(x.get("title"), str):
                x.pop("title")
            for v in x.values():
                strip(v)
        elif isinstance(x, list):
            for v in x:
                strip(v)
    strip(p)
    props = p.get("properties", {})
    props.pop("run_id", None)
    if tool.name == "search_places":                     # a wrong filter hides the right place ("بلاطة" is a camp)
        for k in ("kinds", "mode", "limit"):
            props.pop(k, None)
    if tool.name in ("schools_near", "schools_in_area"):          # set by the agent (all schools)
        props.pop("limit", None)
    if tool.name == "search_documents":
        props["query_en"] = {"type": "string", "description": (
            "The same question as short technical English that names the method and its terms (e.g. 'How are the weights of the "
            "flood hazard index factors computed with AHP'); keep numbers, names and negations. Always give it when the user did not write in English.")}
    return {"type": "function", "function": {"name": tool.name, "description": tool.description,
                                             "parameters": {"type": "object", "properties": props,
                                                            "required": p.get("required", [])}}}


def whole_name(name: str, text: str) -> bool:
    """The (normalised) name stands in the text as complete words. Only letters that Arabic writes together with the next word ("in", "to", "and",
    "the") may stand before it. A part of a longer word is another name."""
    return bool(re.search(rf"(?<!\w)(?:و|ف)?(?:ب|ل|ك|ع|م)?(?:ال|ل)?{re.escape(name)}(?!\w)", text))


class Guard:
    def __init__(self, tools: list):
        self.schemas = {t.name: model_schema(t)["function"]["parameters"] for t in tools
                        if getattr(t.annotations, "read_only_hint", False)}

    # ------------------------------------------------------------------ structure
    def _types(self, name: str, args: dict, repairs: list) -> dict:
        props = self.schemas[name]["properties"]
        for k, v in list(args.items()):
            spec = props.get(k) or {}
            types = {spec.get("type")} | {s.get("type") for s in spec.get("anyOf", [])}
            allowed = spec.get("enum") or [e for s in spec.get("anyOf", []) for e in s.get("enum", [])]
            if isinstance(v, str) and v in allowed:        # rain_mode "none" is a value, not "no value" (17 Dec: it was removed here)
                continue
            if v is None or (isinstance(v, str) and v.strip().lower() in ("", "null", "none")):
                if k not in self.schemas[name].get("required", []):
                    args.pop(k)
                continue
            if isinstance(v, str) and "object" in types and v.strip().startswith("{"):
                try:
                    args[k] = json.loads(v)
                    repairs.append(f"{k}: text to object")
                except ValueError:
                    pass
            elif isinstance(v, str) and types & {"number", "integer"}:
                t = arabic.digits(v).strip()
                if re.fullmatch(r"-?\d+(\.\d+)?", t):
                    args[k] = int(t) if "integer" in types and "." not in t else float(t)
                    repairs.append(f"{k}: text to number")
            elif isinstance(v, float) and v.is_integer() and "integer" in types and "number" not in types:
                args[k] = int(v)
            elif isinstance(v, str) and "array" in types:
                args[k] = [v]
                repairs.append(f"{k}: text to list")
        for k in ("location", "area"):
            d = args.get(k)
            if isinstance(d, dict):
                for n in ("radius_m", "lat", "lon", "x", "y"):
                    if isinstance(d.get(n), str) and re.fullmatch(r"-?\d+(\.\d+)?", arabic.digits(d[n]).strip()):
                        d[n] = float(arabic.digits(d[n]))
                        repairs.append(f"{k}.{n}: text to number")
                for n in [n for n, v in d.items() if v is None]:
                    d.pop(n)
        return args

    def _move(self, name, args, repairs):
        """A known argument written one level too deep or too high is moved to its place (recorded as a repair)."""
        props = self.schemas[name]["properties"]
        for holder in ("location", "area"):
            d = args.get(holder)
            if not isinstance(d, dict):
                continue
            inner = LOCATION_KEYS if holder == "location" else AREA_KEYS.get(d.get("type"), set())
            for k in [k for k in d if k not in inner and k in props and k not in args]:
                args[k] = d.pop(k)
                repairs.append(f"{k}: moved out of '{holder}'")
            if holder == "location" and d.get("type") in ("name", "place", "point"):
                d.pop("type")
                repairs.append("location.type removed (not used in a location)")
        area = args.get("area")
        if isinstance(area, dict) and "radius_m" in args and "radius_m" not in props and area.get("type") in ("name", "place", "point"):
            area.setdefault("radius_m", args.pop("radius_m"))
            repairs.append("radius_m: moved into 'area'")

    @staticmethod
    def _unknown(keys, allowed) -> str:
        parts = []
        for k in sorted(keys):
            near = difflib.get_close_matches(k, sorted(allowed), n=1, cutoff=0.4)
            parts.append(f"'{k}'" + (f" (did you mean '{near[0]}'?)" if near else ""))
        return f"unknown argument {', '.join(parts)}; allowed: {sorted(allowed)}"

    def _structure(self, name: str, args: dict) -> str | None:
        schema = self.schemas[name]
        if name in ("schools_near", "schools_in_area", "search_places"):   # fields the agent sets itself: ignore the model's
            for k in ("limit", "kinds", "mode"):
                args.pop(k, None)
        extra = set(args) - set(schema["properties"])
        if extra:
            return self._unknown(extra, set(schema["properties"]))
        try:
            jsonschema.validate(args, schema)
        except jsonschema.ValidationError as exc:
            where = ".".join(str(p) for p in exc.absolute_path) or "arguments"
            return f"{where}: {exc.message[:200]}"
        if "location" in args:
            extra = set(args["location"]) - LOCATION_KEYS
            if extra:
                return "location: " + self._unknown(extra, LOCATION_KEYS)
        if isinstance(args.get("area"), dict):
            kind = args["area"].get("type")
            if kind not in AREA_KEYS:
                return f"area.type must be one of {sorted(AREA_KEYS)}"
            extra = set(args["area"]) - AREA_KEYS[kind]
            if extra:
                return f"area ({kind}): " + self._unknown(extra, AREA_KEYS[kind])
        return None

    # ------------------------------------------------------------------ meaning
    def check(self, name: str, raw_args, turn: Turn) -> Decision:
        if name not in self.schemas:
            near = difflib.get_close_matches(name, self.schemas, n=1, cutoff=0.5)
            return Decision("reject", reason="unknown_tool", message=f"There is no tool '{name}'."
                            + (f" Did you mean '{near[0]}'?" if near else "") + f" Tools: {sorted(self.schemas)}")
        repairs: list = []
        args = raw_args
        if isinstance(args, str):
            try:
                args = json.loads(args or "{}")
                repairs.append("arguments: text to object")
            except ValueError:
                return Decision("reject", reason="bad_arguments", message="The arguments are not valid JSON. Send one JSON object.")
        if args is None:
            args = {}
        if not isinstance(args, dict):
            return Decision("reject", reason="bad_arguments", message="The arguments must be one JSON object.")
        args = self._types(name, copy.deepcopy(args), repairs)
        self._move(name, args, repairs)
        problem = self._structure(name, args)
        if problem:
            return Decision("reject", reason="schema", message=f"{name}: {problem}", repairs=repairs)
        if name == "aggregate" and arabic.mentions(turn.question, r"مساح") and arabic.mentions(turn.question, r"قابلي") and not arabic.mentions(
                turn.question, r"عدد", r"كم\s+مدرس", r"قديش\s+مدرس"):
            return Decision("reject", reason="wrong_quantity", message=(
                "The user asks for an AREA (مساحة, km2), not for a number of schools. Use area_by_class for the same area, with school_distance_m if the "
                "user gave a distance from the schools."))
        for step in (self._here, self._selection, self._listed, self._names, self._distances, self._rain, self._documents):
            d = step(name, args, turn, repairs)
            if d is not None:
                d.repairs = repairs
                return d
        if name in ("schools_near", "schools_in_area"):          # the user sees every school on the map and in the table
            args["limit"] = 100 if name == "schools_near" else 323
        return Decision("call", args=args, repairs=repairs)

    def _here(self, name, args, turn, repairs):
        """The model wrote coordinates of its own although the user means the map ("هون", or a new selection)."""
        here = arabic.mentions(turn.question, *HERE)
        for key in ("location", "area"):
            d = args.get(key)
            if not isinstance(d, dict) or "lat" not in d or self._coordinates_given(d, turn):
                continue
            if turn.selection or (here and turn.ctx.get("selection")):
                radius = d.get("radius_m")
                args[key] = {"name": SELECTION} if key == "location" else {"type": "name", "name": SELECTION, **({"radius_m": radius} if radius else {})}
                repairs.append(f"{key}: the model's coordinates replaced by the map selection")
            elif here:
                args[key] = {"name": SELECTION} if key == "location" else {"type": "name", "name": SELECTION}
        return None

    def _selection(self, name, args, turn, repairs):
        for key in ("location", "area", "school", "geography"):
            v = args.get(key)
            used = v == SELECTION or (isinstance(v, dict) and SELECTION in (v.get("name"), v.get("place_id")))
            if not used:
                continue
            sel = turn.selection or turn.ctx.get("selection")
            if not isinstance(sel, dict):
                return Decision("clarify", reason="no_selection", message=(
                    "لا يوجد تحديد على الخريطة. انقر على نقطة أو مدرسة، أو ارسم منطقة، أو اكتب اسم المكان."))
            if key == "geography":
                return Decision("reject", reason="selection_geography", message=(
                    "PCBS statistics exist only for published geographies (governorate, locality), not for a map selection. "
                    "Use a place name given by the user, or ask."))
            kind = sel.get("type")
            if key == "school":
                if kind != "school":
                    return Decision("reject", reason="selection_not_school", message=(
                        "The map selection is not a school. Use point_query or schools_near with location."))
                args[key] = sel.get("school_id")
            elif key == "location":
                if kind == "polygon":
                    return Decision("reject", reason="selection_polygon", message=(
                        f"The map selection is a polygon, so '{name}' cannot use it. Use a tool with 'area' "
                        "(schools_in_area, area_by_class, runoff_scenario, resolve_study_area, aggregate)."))
                args[key] = ({"lat": sel.get("lat"), "lon": sel.get("lon")} if kind == "point"
                             else {"name": sel.get("school_id")})
            else:
                radius = v.get("radius_m") if isinstance(v, dict) else None
                if kind == "polygon":
                    args[key] = {"type": "polygon", "geojson": sel.get("geometry"), "crs": "EPSG:4326"}
                elif kind == "point":
                    args[key] = {"type": "point", "lat": sel.get("lat"), "lon": sel.get("lon"),
                                 **({"radius_m": radius} if radius else {})}
                else:
                    args[key] = {"type": "name", "name": sel.get("school_id"), **({"radius_m": radius} if radius else {})}
            repairs.append(f"{key}: map selection inserted")
        return None

    def _listed(self, name, args, turn, repairs):
        """"The second one", "the last school": the school or place is taken from the list the user saw, not chosen by the model."""
        wanted = [x for n in arabic.positions(turn.question) if (x := listed_item(turn.ctx, n))]
        if not wanted or turn.values.school_ids:
            return None
        ids = {i for i, _ in wanted}
        for key in ("school", "location", "area"):
            v = args.get(key)
            if key not in self.schemas[name]["properties"] or v is None or key == "area" and (not isinstance(v, dict) or v.get("type") not in ("name", "place", "point")):
                continue
            now = v if isinstance(v, str) else v.get("place_id") or v.get("name") or ""
            if now in ids:
                continue
            words = [w for w in arabic.plain(now).split() if not re.fullmatch(r"(?:ال)?(?:مدرسه|مدارس|مكان|وحده|اول\w*|ثاني\w*|ثالث\w*|رابع\w*|خامس\w*|اخير\w*|اخر|قبل)|nbl\S*", w)]
            if isinstance(v, str) and len(words) >= 1 and all(w in arabic.plain(turn.question) for w in words):
                continue                                             # the user also wrote a name
            if isinstance(v, dict) and words and all(w in arabic.plain(turn.question) for w in words):
                continue
            if len(ids) > 1:                                        # two of the list: each call takes one of them
                return Decision("reject", reason="not_the_listed_item", message=(
                    "The user means these items of the last list: " + ", ".join(f"{i} ({n})" for i, n in wanted) + ". Call the tool once for each of them."))
            new = wanted[0][0]
            school = new.startswith("NBL-")
            if key == "school":
                if not school:
                    continue
                args[key] = new
            else:
                radius = {"radius_m": v["radius_m"]} if isinstance(v, dict) and v.get("radius_m") else {}
                spot = {"name": new} if school else {"place_id": new}
                args[key] = spot if key == "location" else {"type": "name" if school else "place", **spot, **radius}
            repairs.append(f"{key}: {now or 'nothing'} replaced by item {', '.join(map(str, arabic.positions(turn.question)))} of the last list ({new})")
        return None

    def _known_name(self, value: str, turn: Turn) -> bool:
        from mcp_server.gazetteer import normalize, skeleton
        n = normalize(value)
        if not n:
            return False
        pool = [turn.question, turn.ctx.get("place_label") or "", *turn.ctx["places"].values(), *turn.seen_names,
                json.dumps(turn.ctx.get("last_args") or {}, ensure_ascii=False)]
        texts = [normalize(p) for p in pool]
        if any(whole_name(n, t) for t in texts if t):
            return True
        low = value.strip().lower().removesuffix(" governorate").removeprefix("محافظة ").strip()
        ar = GOVERNORATES.get(low)
        if ar and any(normalize(ar) in t for t in texts):
            return True
        sk = skeleton(n)                                       # Beita / Bayta
        return bool(sk) and any(sk == skeleton(normalize(w)) for t in pool for w in re.findall(r"[A-Za-z'’\- ]{3,}", t))

    def _names(self, name, args, turn, repairs):
        known_ids = turn.seen_ids | set(turn.ctx["places"]) | {turn.ctx.get("place_id")} | {
            x[0] for n in arabic.positions(turn.question) if (x := listed_item(turn.ctx, n))}
        user_schools = turn.values.school_ids | ({turn.selection.get("school_id")} if turn.selection else set())

        open_ids = {c.get("place_id") for c in turn.unconfirmed}
        chosen = [args.get(k) if isinstance(args.get(k), str) else (args.get(k) or {}).get("place_id")
                  for k in ("location", "area", "school", "geography")]
        if any(c in open_ids for c in chosen if c):           # the model must not choose between several places
            return Decision("clarify", args=args, reason="ambiguous_place")

        def bad_id(pid):
            return Decision("reject", reason="invented_id", message=(
                f"'{pid}' did not come from a tool result. Use the place name as the user wrote it."))

        for holder, key in ((args.get("location"), "name"), (args.get("area"), "name"), (args, "geography"), (args, "school"), (args, "query")):
            if not isinstance(holder, dict) or not isinstance(holder.get(key), str) or (key == "query" and name != "search_places"):
                continue
            old = holder[key]
            new = arabic.strip_question_words(old)                # dialect: "قديش" is "how many", never a place
            if not new:
                return Decision("reject", reason="question_word", message=(
                    f"'{old}' is a question word (\"how many\", \"what\", \"where\"), not a name. Read the question again and pass the place or "
                    f"school it asks about: {turn.question}"))
            if new != old:
                holder[key] = new
                repairs.append(f"{key}: question words removed from '{old}'")

        spots = []
        for key in ("location", "area"):
            d = args.get(key)
            if isinstance(d, dict):
                if d.get("place_id") and d["place_id"] not in known_ids:
                    return bad_id(d["place_id"])
                if d.get("name") and d.get("type") != "study_area":
                    spots.append(d["name"])
                if "lat" in d and not self._coordinates_given(d, turn):
                    return Decision("reject", reason="invented_coordinates", message=(
                        "These coordinates did not come from the user or the map selection. Pass the place name instead: "
                        "{\"name\": \"<name as the user wrote it>\"}."))
        for key in ("school", "geography"):
            v = args.get(key)
            if isinstance(v, str) and v:
                if re.match(r"^(gn|loc|sch|gov|pcbs|osm):", v):
                    if v not in known_ids:
                        return bad_id(v)
                elif key == "geography" and re.fullmatch(r"(PS|WB|GS|\d{2,8}|PSE\.[\d.]+)", v):
                    if v.isdigit() and v not in arabic.digits(turn.question) and v not in turn.seen_ids:
                        return bad_id(v)
                else:
                    spots.append(v)
        if name == "search_places":
            spots.append(args["query"])
            word = arabic.plain(args["query"])
            if word in DESCRIBING and re.search(r"(?<!\w)(?:مدرسه|مدارس|مبني|مباني|بنايه|ابنيه)\s+(?:\w+\s+)?" + word + r"(?!\w)", arabic.plain(turn.question)):
                return Decision("reject", reason="describing_word", message=(
                    f"'{args['query']}' describes the school or building in the question (new, old, big ...), it is not a place name. Answer the question itself: "
                    "for advice, methods or safety call search_documents."))
        for s in spots:
            m = re.fullmatch(r"\s*nbl[\s-]?(\d{4})\s*", str(s), re.I)
            if m:
                sid = f"NBL-{m[1]}"
                if sid not in user_schools and sid not in known_ids and sid not in json.dumps(turn.ctx.get("last_args") or {}):
                    return bad_id(sid)
            elif not self._known_name(str(s), turn):
                latin = [w for w in re.findall(r"[A-Z][\w'’-]+(?:\s+[A-Z][\w'’-]+)*", turn.question) if w.split()[0] not in QUESTION_WORDS]
                if latin and not re.search(r"[A-Za-z]", str(s)):           # the user wrote English, the model rewrote it in Arabic
                    return Decision("reject", reason="name_not_from_user", message=(
                        f"'{s}' is your own spelling. The user wrote the name in English. Use exactly: {json.dumps({'name': latin[0]})}."))
                if name == "pcbs_indicator" and str(args.get("indicator", "")).startswith("schools") and not arabic.mentions(turn.question, r"احصا", r"pcbs", r"statistic"):
                    return Decision("reject", reason="name_not_from_user", message=(
                        f"The user names no area, so '{s}' is your own addition. For numbers of schools of OUR list call aggregate "
                        "(group_by 'authority' for government, private and UNRWA schools) without an area."))
                return Decision("reject", reason="name_not_from_user", message=(
                    f"The name '{s}' is not in the user's question or in an earlier result. Copy the place name exactly as "
                    "the user wrote it (same language and spelling)."))
        return None

    @staticmethod
    def _coordinates_given(d, turn) -> bool:
        sels = [s for s in (turn.selection, turn.ctx.get("selection")) if isinstance(s, dict)]
        if any(s.get("lat") == d.get("lat") and s.get("lon") == d.get("lon") for s in sels):
            return True
        last = json.dumps(turn.ctx.get("last_args") or {})
        t = arabic.digits(turn.question)
        return all(str(d.get(k)) in t or f"{d.get(k):g}" in t or str(d.get(k)) in last for k in ("lat", "lon")
                   if isinstance(d.get(k), (int, float)))

    def _distances(self, name, args, turn, repairs):
        v, ctx = turn.values, turn.ctx
        given = v.distances_m or {b for b in v.bare if b not in v.rain_mm and 10 <= b <= 20000}
        last = ctx.get("last_args") or {}
        old = {x for x in (ctx.get("radius_m"), last.get("school_distance_m")) if x} | turn.earlier_distances

        def settle(holder, key, where):
            r = holder.get(key)
            if isinstance(r, (int, float)) and float(r) in {float(x) for x in given}:
                return None
            if v.distances_m and len(v.distances_m) == 1:           # the user gave exactly one distance: use it
                new = next(iter(v.distances_m))
                if r != new:
                    holder[key] = new
                    repairs.append(f"{where}: {r} replaced by the user's {new:g} m")
                return None
            if r is None:
                return None                                          # the server answers needs_radius: the agent asks
            if float(r) in {float(x) for x in old}:
                return None
            holder.pop(key)
            repairs.append(f"{where}: {r} removed (not given by the user)")
            return None

        if name == "schools_near":
            settle(args, "radius_m", "radius_m")
        area = args.get("area")
        if isinstance(area, dict) and area.get("type") in ("name", "place", "point"):
            settle(area, "radius_m", "area.radius_m")
        if args.get("school_distance_m") is not None:
            d = float(args["school_distance_m"])
            if d not in {float(x) for x in given | old}:
                args.pop("school_distance_m")
                repairs.append(f"school_distance_m: {d:g} removed (not given by the user)")
        return None

    def _rain(self, name, args, turn, repairs):
        if "rain_mode" not in self.schemas[name]["properties"]:
            return None
        v, ctx, q = turn.values, turn.ctx, turn.question
        mode = args.get("rain_mode", "forecast")
        asks_if = arabic.mentions(q, *HYPOTHETICAL)
        if (mode == "forecast" and ctx.get("rain_mode") == "scenario" and ctx.get("scenario_mm") is not None and not v.dates and not v.run_ids
                and not v.rain_mm and arabic.mentions(q, *FOLLOW_UP) and not arabic.mentions(q, *FORECAST_WORDS, *NEWER)):
            args["rain_mode"], args["scenario_mm"] = "scenario", ctx["scenario_mm"]
            args.pop("forecast_date", None)
            repairs.append(f"rain: the scenario of the conversation is kept ({ctx['scenario_mm']:g} mm)")
            return None
        if mode == "scenario":
            mm = args.get("scenario_mm")
            bare = {b for b in v.bare if b not in v.distances_m}
            day_asked = v.dates and not asks_if and not arabic.mentions(q, "سيناريو", "افتراض")      # "... tomorrow?" after a scenario: the forecast of that day
            if mm is None or (float(mm) not in {float(x) for x in v.rain_mm | bare}
                              and (day_asked or ctx.get("scenario_mm") is None or float(mm) != float(ctx["scenario_mm"]))):
                if len(v.rain_mm) == 1:
                    args["scenario_mm"] = next(iter(v.rain_mm))
                    repairs.append(f"scenario_mm: {mm} replaced by the user's {args['scenario_mm']:g} mm")
                elif v.dates or not asks_if and not arabic.mentions(q, "سيناريو", "افتراض"):
                    metres = f" The user's message gives a distance ({min(v.distances_m):g} m), not rain: use it as radius_m " \
                             "(schools_near for schools around a place)." if v.distances_m else ""
                    return Decision("reject", reason="scenario_not_asked", message=(
                        "The user gave no hypothetical rain amount. Use rain_mode='forecast'." + metres))
                else:
                    return Decision("clarify", reason="needs_rain", message=(
                        "كم كمية المطر التي تريد افتراضها (بالملم)؟ هذا سيناريو افتراضي وليس توقعًا."),
                        options=["50 ملم", "80 ملم", "100 ملم"])
            if args.pop("forecast_date", None):
                repairs.append("forecast_date removed (not used with a scenario)")
            return None
        if args.pop("scenario_mm", None) is not None:
            if asks_if and v.rain_mm:
                return Decision("reject", reason="scenario_mode", message=(
                    "The user gives a hypothetical rain amount: use rain_mode='scenario' with scenario_mm."))
            repairs.append("scenario_mm removed (not used without rain_mode='scenario')")
        if mode == "none":                                           # rain that the user asked about is never left out silently
            if not (v.dates or v.rain_mm) and (
                    arabic.mentions(q, *WITHOUT_RAIN) or not (arabic.mentions(q, *RAIN_WORDS) or safeguard.topics(q))):
                return None
            args.pop("rain_mode")
            repairs.append("rain_mode: 'none' replaced by the forecast (the user asks about rain or runoff)")
        if v.rain_mm and asks_if and not v.dates:
            mm = sorted(v.rain_mm)[0]
            return Decision("reject", reason="scenario_mode", message=(
                f"The user asks about a hypothetical rain of {mm:g} mm: use rain_mode='scenario', scenario_mm={mm:g}."))
        tomorrow = turn.today + timedelta(days=1)
        asked = args.get("forecast_date")
        days = {d.isoformat() for d in v.dates}
        if v.dates:
            if len(days) == 1:
                want = next(iter(days))
                if want == tomorrow.isoformat():
                    if asked and asked != want:
                        repairs.append(f"forecast_date: {asked} removed (the user asks for tomorrow)")
                    args.pop("forecast_date", None)
                elif asked != want:
                    args["forecast_date"] = want
                    repairs.append(f"forecast_date: {asked} replaced by the user's {want}")
            elif asked and asked not in days:
                return Decision("reject", reason="date_not_from_user", message=f"forecast_date must be one of {sorted(days)}.")
        elif asked and asked != ctx.get("forecast_date"):
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(asked)):
                args.pop("forecast_date")
                repairs.append(f"forecast_date: {asked} removed (no date in the question)")
        # the run of the conversation: kept for follow-ups, dropped when the user asks for another day or newer data
        if v.run_ids:
            args["run_id"] = sorted(v.run_ids)[0]
            args.pop("forecast_date", None)
        elif not args.get("forecast_date") and ctx.get("run_id") and ctx.get("run_day") == tomorrow.isoformat() \
                and not arabic.mentions(q, *NEWER):
            args["run_id"] = ctx["run_id"]
        return None

    def _documents(self, name, args, turn, repairs):
        if name == "search_documents" and "k" in args:
            args["k"] = max(1, min(int(args["k"]), 5))
        return None
