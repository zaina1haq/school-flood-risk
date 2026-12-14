"""Study areas for the MCP tools (MCP Part A, step A3).

An *area descriptor* is a small JSON object that every area tool accepts, and that
`resolve_study_area` returns in normalised form so the agent can reuse it in follow-up calls:

    {"type": "governorate", "name": "Nablus"}               or {"type": "governorate", "pcode": "PSE.001.004"}
    {"type": "name", "name": "بيت فوريك", "radius_m": 1000}  # place name -> search_places
    {"type": "place", "place_id": "gn:284339", "radius_m": 1000}
    {"type": "point", "lat": 32.17, "lon": 35.33, "radius_m": 500}   (or "x"/"y" in EPSG:28191)
    {"type": "polygon", "geojson": {...Polygon/MultiPolygon...}, "crs": "EPSG:4326"}
    {"type": "study_area"}                                   # every valid cell of the West Bank grid

Rules (approved 14 Dec and earlier decisions):
- A named point (city, village, school, GeoNames place) is NEVER turned into an area without an
  explicit radius: no radius -> `needs_radius`. Nothing is assumed silently.
- A cell belongs to an area when its CENTRE lies inside (A3). For a circle this is tested with the
  exact distance (cell centre to centre point <= radius), not with a polygon approximation of the
  circle (which loses cells lying exactly on the circle: 73 instead of 81, QGIS §5.1 note).
- Around a SCHOOL the centre point is the centre of the school's cell (as I2, A3), so a 250 m /
  500 m circle around a school has exactly the 21 / 81 cells of I2. Around any other point (user
  coordinates, GeoNames places) the point itself is the centre.
- Coverage is LAYER-SPECIFIC (finding F04, approved 15 Dec): an FHI tool counts the cells with
  valid FHI, a runoff tool the cells with valid S (and then R and Q), `resolve_study_area` the
  cells where S or FHI has data. The FHI and S coverage are always reported separately.
  No cell with any flood data -> `outside_coverage` (outside the West Bank data); cells inside
  the data but none with the needed layer -> `no_data` (missing layer values, not "outside");
  some cells without the layer -> warning `partial_coverage` with the share.
  `valid_mask()` (S and FHI both valid) is kept only as an explicit intersection mask.
- Areas (finding F05): the geometric area of the drawn shape, the area of its 100 m cells
  (cell-centre rule; differs from the geometric area), the part of the shape outside the data
  grid, the valid-data area and the NoData area are reported as separate numbers.
- Governorates touched = governorates whose cells (cell-centre rule) are in the area, with their
  share; Latrun No Man's Land (XJL) is reported separately, as loops over governorates skip it (T9).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from src import config
from src.grid import cell_center, cell_of, polygon_mask
from mcp_server import data
from mcp_server import gazetteer as gz

RADIUS_MAX_M = 20000.0        # input check only (not a hazard distance)
POLYGON_MAX_VERTICES = 10000
DISPLAY_SIMPLIFY_M = 20.0     # map outline simplification (display only, never used for counting)
AREA_TYPES = ("governorate", "name", "place", "point", "polygon", "study_area")
CELL_M2 = config.CELL_SIZE ** 2


class AreaError(Exception):
    """Carries (code, message_en, message_ar, candidates, details) for responses.error()."""

    def __init__(self, code, en, ar, candidates=None, details=None):
        super().__init__(en)
        self.code, self.en, self.ar, self.candidates, self.details = code, en, ar, candidates, details


@dataclass
class Area:
    kind: str                       # governorate | circle | polygon | study_area
    descriptor: dict                # normalised, reusable descriptor
    label_en: str
    label_ar: str
    mask: np.ndarray                # bool master grid: cells whose centre is inside
    geom: object = None             # shapely geometry in EPSG:28191 (for display / intersections)
    centre_xy: tuple | None = None
    radius_m: float | None = None
    place: dict | None = None       # place_record() of the named place, if any
    notes: list = field(default_factory=list)


# ---------------------------------------------------------------------------------------
@lru_cache(maxsize=1)
def governorate_labels() -> tuple[np.ndarray, list]:
    """Master-grid array of governorate numbers (0 = none) and the list of (pcode, en)."""
    g = data.governorates()
    lab = np.zeros((config.GRID_HEIGHT, config.GRID_WIDTH), dtype="int16")
    info = []
    for i, row in enumerate(g.itertuples(), start=1):
        lab[polygon_mask([row.geometry])] = i
        info.append((row.adm2_pcode, row.adm2_name))
    return lab, info


@lru_cache(maxsize=1)
def valid_mask() -> np.ndarray:
    """Explicit intersection mask: cells where BOTH S and FHI are valid (joint analyses only)."""
    g = data.static_grids()
    return np.isfinite(g["S"]) & np.isfinite(g["FHI"])


# layer key -> (grid name, English, Arabic) used by coverage() and its messages
COVERAGE_LAYERS = {
    "fhi": ("FHI", "flood susceptibility (FHI)", "قابلية الفيضان (FHI)"),
    "runoff": ("S", "soil storage S, needed to compute runoff", "قدرة التربة على الحجز (S) اللازمة لحساب الجريان"),
    "any": (None, "any flood layer (S or FHI)", "أي طبقة فيضان (S أو FHI)"),
}


@lru_cache(maxsize=4)
def layer_mask(layer: str) -> np.ndarray:
    """Cells with valid data for one layer: 'fhi' (FHI), 'runoff' (S), 'any' (S or FHI = study area)."""
    g = data.static_grids()
    if layer == "fhi":
        return np.isfinite(g["FHI"])
    if layer == "runoff":
        return np.isfinite(g["S"])
    if layer == "any":
        return np.isfinite(g["S"]) | np.isfinite(g["FHI"])
    raise ValueError(f"unknown coverage layer {layer!r}")


def _status(share: float) -> str:
    return "ok" if share >= config.COVERAGE_OK else ("partial" if share >= config.COVERAGE_MIN else "insufficient")


def _grid_box():
    from shapely.geometry import box
    return box(config.GRID_LEFT, config.GRID_TOP - config.GRID_HEIGHT * config.CELL_SIZE,
               config.GRID_LEFT + config.GRID_WIDTH * config.CELL_SIZE, config.GRID_TOP)


def circle_mask(x: float, y: float, radius_m: float) -> np.ndarray:
    """Cells whose centre is within radius_m (exact distance) of (x, y), EPSG:28191."""
    m = np.zeros((config.GRID_HEIGHT, config.GRID_WIDTH), dtype=bool)
    rmin = int(np.floor((config.GRID_TOP - (y + radius_m)) / config.CELL_SIZE)) - 1
    rmax = int(np.floor((config.GRID_TOP - (y - radius_m)) / config.CELL_SIZE)) + 1
    cmin = int(np.floor((x - radius_m - config.GRID_LEFT) / config.CELL_SIZE)) - 1
    cmax = int(np.floor((x + radius_m - config.GRID_LEFT) / config.CELL_SIZE)) + 1
    rmin, cmin = max(rmin, 0), max(cmin, 0)
    rmax, cmax = min(rmax, config.GRID_HEIGHT - 1), min(cmax, config.GRID_WIDTH - 1)
    if rmin > rmax or cmin > cmax:
        return m
    rr, cc = np.mgrid[rmin:rmax + 1, cmin:cmax + 1]
    cx, cy = cell_center(rr, cc)
    m[rmin:rmax + 1, cmin:cmax + 1] = (cx - x) ** 2 + (cy - y) ** 2 <= radius_m ** 2 + 1e-6
    return m


# ---------------------------------------------------------------------------------------
def _to_28191(lon, lat):
    return _tf(True).transform(lon, lat)


@lru_cache(maxsize=2)
def _tf(forward: bool):
    from pyproj import Transformer
    return (Transformer.from_crs("EPSG:4326", config.CRS, always_xy=True) if forward
            else Transformer.from_crs(config.CRS, "EPSG:4326", always_xy=True))


def _reproject(geom, forward: bool):
    """EPSG:4326 -> EPSG:28191 (forward) or back, for a shapely geometry."""
    import shapely
    tf = _tf(forward)
    return shapely.transform(geom, lambda c: np.column_stack(tf.transform(c[:, 0], c[:, 1])))


def to_wgs84(x, y):
    return _tf(False).transform(x, y)


def _number(v, name):
    if isinstance(v, bool) or v is None:
        raise AreaError("invalid_input", f"{name} must be a number.", f"{name} يجب أن يكون رقمًا.")
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise AreaError("invalid_input", f"{name} must be a number.", f"{name} يجب أن يكون رقمًا.") from None
    if not np.isfinite(f):
        raise AreaError("invalid_input", f"{name} must be a finite number.", f"{name} يجب أن يكون رقمًا محددًا.")
    return f


def check_radius(radius, what_en="this place", what_ar="هذا المكان"):
    if radius is None:
        raise AreaError("needs_radius",
                        f"{what_en} is a point without a boundary. Please give a distance in metres "
                        "(for example 250, 500 or 1000 m) to analyse the area around it.",
                        f"{what_ar} نقطة بدون حدود. الرجاء تحديد مسافة بالمتر (مثل 250 أو 500 أو 1000 م) "
                        "لتحليل المنطقة المحيطة بها.")
    r = _number(radius, "radius_m")
    if not 0 < r <= RADIUS_MAX_M:
        raise AreaError("invalid_input", f"radius_m must be more than 0 and at most {RADIUS_MAX_M:g} m.",
                        f"المسافة يجب أن تكون أكبر من 0 وألا تتجاوز {RADIUS_MAX_M:g} م.",
                        details={"radius_m": r, "max_m": RADIUS_MAX_M})
    return r


def _circle_area(x, y, r, label_en, label_ar, descriptor, place=None, notes=()):
    from shapely.geometry import Point
    # the centre may lie outside the grid while the circle still reaches it: coverage() decides
    return Area("circle", descriptor, label_en, label_ar, circle_mask(x, y, r), Point(x, y).buffer(r, 64),
                (x, y), r, place, list(notes))


def _place_area(p, radius, descriptor_extra=None) -> Area:
    from mcp_server.tools.search_places import place_record
    rec = place_record(p)
    name_en = rec["simple"]["name_en"] or rec["simple"]["name_ar"]
    name_ar = rec["simple"]["name_ar"] or rec["simple"]["name_en"]
    geom = p["geometry_type"]
    if geom == "polygon":                                     # governorate
        if radius is not None:
            raise AreaError("invalid_input", "A governorate has a boundary; radius_m is not used with it.",
                            "المحافظة لها حدود؛ لا تُستخدم المسافة معها.")
        return governorate_area(p["adm2_pcode"], place=rec)
    if geom == "unlocated":
        raise AreaError("data_unavailable",
                        f"'{name_en}' is known (PCBS code {p.get('pcbs_code')}) but has no verified location "
                        "in our data, so it cannot be analysed. Try a nearby school or a town name.",
                        f"'{name_ar}' معروف (رمز الإحصاء {p.get('pcbs_code')}) لكن لا يوجد له موقع موثّق في "
                        "بياناتنا، لذلك لا يمكن تحليله. جرّب مدرسة قريبة أو اسم بلدة.",
                        details={"place_id": p["place_id"], "link_status": p.get("link_status")})
    r = check_radius(radius, f"'{name_en}'", f"'{name_ar}'")
    desc = {"type": "place", "place_id": p["place_id"], "radius_m": r}
    notes = []
    if p["kind"] == "school":
        row, col = cell_of(p["x"], p["y"])
        if row < 0:
            raise AreaError("outside_coverage", f"School '{name_en}' lies outside the data grid.",
                            f"المدرسة '{name_ar}' تقع خارج شبكة البيانات.")
        x, y = cell_center(row, col)
        x, y = float(x), float(y)
        notes.append("centre = centre of the school's 100 m cell (as I2, decision A3)")
    else:
        x, y = float(p["x"]), float(p["y"])
        notes.append("centre = the named point (GeoNames / Ministry list); it is not a boundary")
    return _circle_area(x, y, r, f"{r:g} m around {name_en}", f"{r:g} م حول {name_ar}", desc, rec, notes)


def governorate_area(pcode: str, place=None) -> Area:
    g = data.governorates()
    hit = g[g.adm2_pcode == pcode]
    if hit.empty:
        raise AreaError("unknown_place", f"No governorate with code {pcode}.", f"لا توجد محافظة بالرمز {pcode}.")
    row = hit.iloc[0]
    if place is None:
        ix = gz.load_index()
        from mcp_server.tools.search_places import place_record
        place = place_record(ix.places.loc[f"gov:{pcode}"])
    name_ar = place["simple"]["name_ar"]
    return Area("governorate", {"type": "governorate", "pcode": pcode},
                f"{row.adm2_name} Governorate", f"محافظة {name_ar}", polygon_mask([row.geometry]),
                row.geometry, None, None, place, ["COD-AB polygon; cells counted by the cell-centre rule"])


# Accepted spellings of the two supported CRS (F10.14, 15 Dec): case and spaces ignored; OGC CRS84
# (longitude, latitude: the GeoJSON axis order) is treated as EPSG:4326. Anything else is refused.
CRS_ALIASES = {
    "EPSG:4326": "EPSG:4326", "EPSG::4326": "EPSG:4326", "URN:OGC:DEF:CRS:EPSG::4326": "EPSG:4326",
    "OGC:CRS84": "EPSG:4326", "CRS84": "EPSG:4326", "URN:OGC:DEF:CRS:OGC:1.3:CRS84": "EPSG:4326",
    "EPSG:28191": "EPSG:28191", "EPSG::28191": "EPSG:28191", "URN:OGC:DEF:CRS:EPSG::28191": "EPSG:28191",
}


def normalize_crs(crs) -> str:
    """'EPSG:4326' or 'EPSG:28191' from an accepted spelling; None -> EPSG:4326. Raises AreaError."""
    if crs is None:
        return "EPSG:4326"
    key = crs.strip().upper().replace(" ", "") if isinstance(crs, str) else None
    if key not in CRS_ALIASES:
        raise AreaError("invalid_input", "crs must be EPSG:4326 (default; OGC:CRS84 is accepted as the same) "
                        "or EPSG:28191.", "نظام الإحداثيات يجب أن يكون EPSG:4326 أو EPSG:28191.",
                        details={"crs": crs if isinstance(crs, str) else repr(crs),
                                 "allowed": ["EPSG:4326", "OGC:CRS84", "EPSG:28191"]})
    return CRS_ALIASES[key]


def _parse_polygon(gj, crs):
    from shapely.geometry import shape
    crs = normalize_crs(crs)
    if isinstance(gj, dict) and gj.get("type") == "FeatureCollection":
        feats = gj.get("features") or []
        if len(feats) != 1:
            raise AreaError("invalid_input", "Give exactly one polygon (the FeatureCollection has "
                            f"{len(feats)} features).", "الرجاء إعطاء مضلع واحد فقط.")
        gj = feats[0]
    if isinstance(gj, dict) and gj.get("type") == "Feature":
        gj = gj.get("geometry")
    try:
        geom = shape(gj)
    except Exception as exc:                                   # noqa: BLE001 (any parse failure)
        raise AreaError("invalid_input", f"The polygon could not be read as GeoJSON: {exc}",
                        "تعذّرت قراءة المضلع.") from None
    if geom.geom_type not in ("Polygon", "MultiPolygon"):
        raise AreaError("invalid_input", f"A Polygon or MultiPolygon is needed, not {geom.geom_type}.",
                        "المطلوب مضلع (Polygon).")
    n = sum(len(p.exterior.coords) + sum(len(i.coords) for i in p.interiors)
            for p in getattr(geom, "geoms", [geom]))
    if n > POLYGON_MAX_VERTICES:
        raise AreaError("too_large", f"The polygon has {n} vertices; the limit is {POLYGON_MAX_VERTICES}.",
                        f"المضلع يحتوي {n} نقطة؛ الحد الأقصى {POLYGON_MAX_VERTICES}.")
    if geom.is_empty or not geom.is_valid:
        from shapely.validation import explain_validity
        raise AreaError("invalid_input", f"The polygon is not valid ({explain_validity(geom)}). "
                        "Please redraw it without self-crossing edges.",
                        "المضلع غير صالح (حوافه تتقاطع). الرجاء رسمه من جديد.")
    if crs == "EPSG:4326":
        minx, miny, maxx, maxy = geom.bounds
        if not (-180 <= minx <= maxx <= 180 and -90 <= miny <= maxy <= 90):
            raise AreaError("invalid_input", "Coordinates are not longitude/latitude (EPSG:4326). "
                            "If they are Palestine Grid metres, set crs to EPSG:28191.",
                            "الإحداثيات ليست خطوط طول وعرض.")
        geom = _reproject(geom, True)
    return geom


def _from_search(name, radius, kinds=None):
    from mcp_server.tools.search_places import search_places
    r = search_places(name, kinds=kinds, limit=10)
    if not r["ok"]:
        e = r["error"]
        raise AreaError(e["code"], e["message_en"], e["message_ar"], details=e.get("details"))
    s = r["simple"]
    if s["resolution"] != "resolved":
        cands = [{**x, "match_type": t["match_type"]} for x, t in zip(s["results"], r["technical"]["results"])]
        raise AreaError("ambiguous_place", s["message_en"], s["message_ar"], candidates=cands,
                        details={"resolution": s["resolution"]})
    ix = gz.load_index()
    return _place_area(ix.places.loc[s["results"][0]["place_id"]], radius)


def resolve(desc) -> Area:
    """Turn an area descriptor into an Area (raises AreaError)."""
    if not isinstance(desc, dict):
        raise AreaError("invalid_input", "area must be an object such as {\"type\": \"governorate\", \"name\": \"Nablus\"}.",
                        "يجب وصف المنطقة ككائن، مثل محافظة أو نقطة مع مسافة.")
    t = desc.get("type")
    if t not in AREA_TYPES:
        raise AreaError("invalid_input", f"area.type must be one of {list(AREA_TYPES)}.",
                        "نوع المنطقة غير معروف.", details={"allowed": list(AREA_TYPES)})
    radius = desc.get("radius_m")
    if radius is not None and t in ("governorate", "study_area", "polygon"):
        raise AreaError("invalid_input", f"radius_m is not used with an area of type '{t}' (it already has a boundary).",
                        "لا تُستخدم المسافة مع منطقة لها حدود.")
    if t == "study_area":
        g = data.static_grids()
        m = np.isfinite(g["S"]) | np.isfinite(g["FHI"])
        return Area("study_area", {"type": "study_area"}, "Whole study area (West Bank data grid)",
                    "كامل منطقة الدراسة (شبكة بيانات الضفة الغربية)", m, None, None, None, None,
                    ["all cells where S or FHI has data; each tool counts the cells valid for its own layer"])
    if t == "governorate":
        if desc.get("pcode"):
            return governorate_area(str(desc["pcode"]))
        if not desc.get("name"):
            raise AreaError("invalid_input", "A governorate needs 'name' or 'pcode'.", "حدّد اسم المحافظة.")
        return _from_search(desc["name"], None, kinds=["governorate"])
    if t == "name":
        if not desc.get("name"):
            raise AreaError("invalid_input", "type 'name' needs 'name'.", "حدّد اسم المكان.")
        return _from_search(desc["name"], radius)
    if t == "place":
        try:
            ix = gz.load_index()
        except gz.GazetteerMissing as exc:
            raise AreaError("data_unavailable", str(exc), "قاعدة أسماء الأماكن غير متوفرة.") from None
        p = gz.get_place(ix, str(desc.get("place_id")))
        if p is None:
            raise AreaError("unknown_place", f"Unknown place_id {desc.get('place_id')!r}.", "معرّف المكان غير معروف.")
        return _place_area(p, radius)
    if t == "point":
        if ("lat" in desc or "lon" in desc) and ("x" in desc or "y" in desc):     # F10.13
            raise AreaError("invalid_input", "A point uses either lat/lon or x/y (EPSG:28191), not both.",
                            "حدّد النقطة إما بخط العرض والطول أو بإحداثيات x/y، وليس بالاثنين.",
                            details={"forms": ["lat/lon", "x/y"]})
        if "lat" in desc or "lon" in desc:
            lat, lon = _number(desc.get("lat"), "lat"), _number(desc.get("lon"), "lon")
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise AreaError("invalid_input", "lat must be within -90..90 and lon within -180..180.",
                                "خط العرض أو الطول خارج المدى.")
            x, y = _to_28191(lon, lat)
            desc_n = {"type": "point", "lat": lat, "lon": lon}
        elif "x" in desc or "y" in desc:
            x, y = _number(desc.get("x"), "x"), _number(desc.get("y"), "y")
            lon, lat = to_wgs84(x, y)
            desc_n = {"type": "point", "x": x, "y": y, "crs": config.CRS}
        else:
            raise AreaError("invalid_input", "A point needs lat and lon (or x and y in EPSG:28191).",
                            "النقطة تحتاج خط عرض وخط طول.")
        r = check_radius(radius, "A point", "النقطة")
        desc_n["radius_m"] = r
        return _circle_area(float(x), float(y), r, f"{r:g} m around the point {lat:.5f}, {lon:.5f}",
                            f"{r:g} م حول النقطة {lat:.5f}، {lon:.5f}", desc_n,
                            notes=["centre = the given point"])
    # polygon
    geom = _parse_polygon(desc.get("geojson"), desc.get("crs"))
    return Area("polygon", {"type": "polygon", "geojson": desc.get("geojson"), "crs": normalize_crs(desc.get("crs"))},
                "Drawn area", "المنطقة المرسومة", polygon_mask([geom]), geom, None, None, None,
                ["user polygon; cells counted by the cell-centre rule"])


# ---------------------------------------------------------------------------------------
def coverage(area: Area, layer: str = "any") -> dict:
    """Cell counts, areas, layer-specific coverage and governorates touched (F04, F05).

    `layer` chooses the headline coverage ('valid_cells', 'valid_share_pct', 'coverage_status'):
    'fhi' for FHI tools, 'runoff' (S) for runoff tools, 'any' (S or FHI) for resolve_study_area.
    `layers` always reports FHI and S separately. A cell of the area that is not in the study area
    (no S and no FHI: outside the West Bank data) is counted in 'cells_outside_study_area'; a cell
    in the study area without the layer is counted in that layer's 'nodata_cells_in_study_area'.
    """
    if layer not in COVERAGE_LAYERS:
        raise ValueError(f"unknown coverage layer {layer!r}")
    n = int(area.mask.sum())
    inside = area.mask & layer_mask("any")
    n_inside = int(inside.sum())
    per_layer = {}
    for key, name in (("fhi", "FHI"), ("runoff", "S")):
        lm = area.mask & layer_mask(key)
        lv = int(lm.sum())
        per_layer[name] = {"valid_cells": lv, "valid_share_pct": round(100.0 * lv / n, 2) if n else 0.0,
                           "nodata_cells_in_study_area": n_inside - lv,
                           "coverage_status": _status(lv / n) if n else "insufficient"}
    v = n_inside if layer == "any" else per_layer[COVERAGE_LAYERS[layer][0]]["valid_cells"]
    lab, info = governorate_labels()
    counts = np.bincount(lab[area.mask].ravel(), minlength=len(info) + 1)
    govs, other = [], {}
    from mcp_server.gazetteer import load_index
    try:
        P = load_index().places
    except gz.GazetteerMissing:
        P = None
    for i, (pcode, en) in enumerate(info, start=1):
        if counts[i] == 0:
            continue
        ar = P.loc[f"gov:{pcode}", "name_ar"] if P is not None and f"gov:{pcode}" in P.index else None
        item = {"pcode": pcode, "name_en": en, "name_ar": ar, "cells": int(counts[i]),
                "share_pct": round(100.0 * counts[i] / n, 2) if n else None}
        (other.setdefault("latrun", item) if pcode == "XJL" else govs.append(item))
    govs.sort(key=lambda d: -d["cells"])
    share = v / n if n else 0.0
    geom_area = float(area.geom.area) if area.geom is not None else None
    outside_grid = float(area.geom.difference(_grid_box()).area) if area.geom is not None else None
    return {"cells": n, "coverage_layer": layer, "valid_cells": v, "valid_share_pct": round(100 * share, 2),
            "coverage_status": _status(share) if n else "insufficient",
            "study_area_cells": n_inside, "cells_outside_study_area": n - n_inside, "layers": per_layer,
            "area_cells_m2": n * CELL_M2, "area_cells_km2": n * CELL_M2 / 1e6, "area_cells_dunum": n * CELL_M2 / config.DUNUM_M2,
            "area_geometry_km2": geom_area / 1e6 if geom_area is not None else None,
            "area_geometry_outside_grid_km2": outside_grid / 1e6 if outside_grid is not None else None,
            "governorates": govs, "latrun_no_mans_land": other.get("latrun"),
            "cells_outside_governorates": int(counts[0])}


def require_coverage(area: Area, cov: dict) -> list:
    """Refuse an area that cannot be analysed for cov's layer; return coverage warnings otherwise (F04).

    outside_coverage: no cell of the area has any flood data (outside the grid or the West Bank).
    no_data: the area is in the study area, but no cell has the layer the tool needs.
    """
    if cov["cells"] == 0 and area.geom is not None and area.geom.area >= CELL_M2:
        raise AreaError("outside_coverage", "This area lies outside the data grid (the flood data cover "
                        "the West Bank only).", "هذه المنطقة خارج شبكة البيانات (بيانات الفيضان تغطي الضفة الغربية فقط).",
                        details={"cells": 0})
    if cov["cells"] == 0:
        raise AreaError("invalid_input", "The area is smaller than one 100 m cell (no cell centre lies inside). "
                        "Please choose a larger area or distance.",
                        "المنطقة أصغر من خلية واحدة (100 م). الرجاء اختيار منطقة أو مسافة أكبر.",
                        details={"cells": 0})
    if cov["study_area_cells"] == 0:
        raise AreaError("outside_coverage", "This area lies outside the data coverage (the flood data cover "
                        "the West Bank only).", "هذه المنطقة خارج تغطية البيانات (بيانات الفيضان تغطي الضفة الغربية فقط).",
                        details={"cells": cov["cells"], "study_area_cells": 0})
    layer = cov.get("coverage_layer", "any")
    if cov["valid_cells"] == 0:
        _, en, ar = COVERAGE_LAYERS[layer]
        raise AreaError("no_data", f"This area is inside the study area, but none of its cells has data for {en}; "
                        "the value is unknown there (NoData is never shown as 0).",
                        f"هذه المنطقة داخل منطقة الدراسة، لكن لا توجد في خلاياها بيانات {ar}؛ القيمة غير معروفة هناك.",
                        details={"cells": cov["cells"], "study_area_cells": cov["study_area_cells"], "layer": layer,
                                 "layers": cov["layers"]})
    warnings = [] if cov["valid_cells"] == cov["cells"] else ["partial_coverage"]
    if layer == "any":
        if cov["layers"]["FHI"]["nodata_cells_in_study_area"]:
            warnings.append("fhi_nodata_cells_in_area")
        if cov["layers"]["S"]["nodata_cells_in_study_area"]:
            warnings.append("soil_nodata_cells_in_area")
    return warnings


def display_geometry(area: Area, properties=None) -> dict | None:
    """GeoJSON Feature (EPSG:4326) of the area outline, simplified for display only."""
    from shapely.geometry import mapping
    if area.geom is None:
        return None
    g = area.geom.simplify(DISPLAY_SIMPLIFY_M, preserve_topology=True) if area.kind != "circle" else area.geom
    g = _reproject(g, False)
    return {"type": "Feature", "geometry": mapping(g),
            "properties": {"label_en": area.label_en, "label_ar": area.label_ar, "kind": area.kind,
                           "display_only": "outline simplified for the map; results use 100 m cells",
                           **(properties or {})}}
