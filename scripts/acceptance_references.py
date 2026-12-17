"""Reference answers for the Arabic acceptance test (Step 10.1), computed from the RAW files only.

Usage:  python scripts/acceptance_references.py

Independent of the MCP tools and of src/: rasters read with rasterio, schools from the Ministry shapefile, the
Nablus polygon from COD-AB, PCBS values from the downloaded hub layers and the PCBS Excel table, citations
checked by searching the PDF page text. Writes tests/acceptance/reference/:

- spatial_provisional.csv   distances, school lists, class areas, coverage, runoff values. PROVISIONAL until Zaina
                            confirms each one in QGIS (EPSG:28191), as the plan requires (M7b)
- pcbs_reference.csv        PCBS values with item / table, period, level and how they were checked (M7c)
- citations_reference.csv   document, page or section, and the phrase that proves the page says it (M7c)

The script stops with an error if a citation phrase is not on its page.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask
from shapely.geometry import Point, mapping, shape

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
ACC = ROOT / "tests" / "acceptance"
OUT = ACC / "reference"
CRS = "EPSG:28191"
BREAKS = [3.77, 4.63, 5.13, 5.65]                         # team decision T2 (docs/METHODOLOGY.md §2a)
CLASS_AR = {0: "لا توجد بيانات", 1: "منخفضة جداً", 2: "منخفضة", 3: "متوسطة", 4: "مرتفعة", 5: "مرتفعة جداً"}
NAMED_POINTS = {                                          # the place points the system resolves (GeoNames, CC BY 4.0)
    "قبلان": (32.10182, 35.28938, "GeoNames 282477 / PCBS locality 151335 (same point)"),
    "سالم": (32.20962, 35.33034, "GeoNames 282034"),
}


def read(path):
    with rasterio.open(path) as r:
        a = r.read(1).astype("float64")
        if r.nodata is not None:
            a[a == r.nodata] = np.nan
        a[~np.isfinite(a) | (a < -1e30)] = np.nan
        return a, r.transform


def fhi_class(v):
    v = np.round(np.asarray(v, dtype=float), 2)
    return np.where(np.isfinite(v), np.digitize(v, BREAKS, right=True) + 1, 0)


def scs_q(r, s):
    ia = 0.2 * s
    return np.where(r > ia, (r - ia) ** 2 / (r + 0.8 * s), 0.0)


def to28191(lat, lon):
    return gpd.GeoSeries([Point(lon, lat)], crs=4326).to_crs(CRS).iloc[0]


def main() -> int:
    F, T = read(RAW / "wb_FHI" / "wb_fhi.tif")
    S, T2 = read(RAW / "wb_FHI" / "wb_S.tif")
    assert T == T2 and F.shape == S.shape
    H, W = F.shape
    rows, cols = np.mgrid[0:H, 0:W]
    X, Y = T.c + (cols + 0.5) * T.a, T.f + (rows + 0.5) * T.e
    C = fhi_class(F)

    def cell(x, y):
        return int((T.f - y) // -T.e), int((x - T.c) // T.a)

    adm2 = gpd.read_file(RAW / "boundaries" / "pse_admin2.shp").to_crs(CRS)
    gov = adm2[adm2["adm2_pcode"] == "PSE.001.004"].geometry.iloc[0]
    sch = gpd.read_file(RAW / "schools_moe2015" / "schools_WB.shp").to_crs(CRS)
    nab = sch[sch.within(gov)].copy()
    ids = gpd.read_file(ROOT / "data" / "processed" / "schools_primary_moe2015.gpkg", layer="schools")
    idmap = dict(zip(ids["source_id"].astype(str), ids["school_id"]))     # only to name schools NBL-xxxx
    nab["school_id"] = nab["schid"].astype(str).map(idmap)
    rc = [cell(x, y) for x, y in zip(nab.geometry.x, nab.geometry.y)]
    nab["row"], nab["col"] = [r for r, _ in rc], [c for _, c in rc]
    nab["fhi"] = np.round(F[nab["row"], nab["col"]], 2)
    nab["cls"] = fhi_class(nab["fhi"])
    nab["S"] = S[nab["row"], nab["col"]]
    out = []

    def add(qid, quantity, value, unit, method):
        out.append({"id": qid, "quantity": quantity, "value": value, "unit": unit, "method": method,
                    "qgis_status": "pending (Zaina)"})

    # ---- one school cell (Q01, Q02, Q03, Q06, Q19, Q28)
    for sid in ("NBL-1145", "NBL-1001", "NBL-1257", "NBL-1047"):
        s = nab[nab["school_id"] == sid].iloc[0]
        add("Q01/Q02/Q19/Q28" if sid == "NBL-1145" else {"NBL-1001": "Q03", "NBL-1257": "Q28", "NBL-1047": "Q06"}[sid],
            f"{sid}: cell row/col, FHI, class, S, Ia",
            f"row {s.row}, col {s.col}; FHI {s.fhi:.2f}; class {int(s.cls)} {CLASS_AR[int(s.cls)]}; S {s.S:g}; Ia {0.2 * s.S:.1f}",
            "mm", "MoE point → 100 m cell of the master grid; FHI rounded to 2 decimals, T2 breaks")
        for r_mm in ((80, 100) if sid == "NBL-1145" else (80,) if sid == "NBL-1257" else ()):
            add("Q01" if r_mm == 80 and sid == "NBL-1145" else "Q02" if sid == "NBL-1145" else "Q28",
                f"{sid}: Q at the cell for R = {r_mm} mm", round(float(scs_q(r_mm, s.S)), 3), "mm",
                "SCS-CN by hand: Q = (R − 0.2S)² / (R + 0.8S) for R > 0.2S")

    # ---- schools within a distance of a named point (Q04, Q05, Q18)
    for qid, name, radius in (("Q04", "قبلان", 500), ("Q05", "قبلان", 800), ("Q18", "سالم", 250)):
        lat, lon, src = NAMED_POINTS[name]
        d = nab.distance(to28191(lat, lon))
        sel = nab[d <= radius].assign(dist=d[d <= radius]).sort_values("dist")
        add(qid, f"schools within {radius} m of {name} ({lat}, {lon}; {src})",
            "; ".join(f"{a} {b:.1f} m" for a, b in zip(sel["school_id"], sel["dist"])) or "none",
            "m", "straight-line distance, place point → MoE school point (EPSG:28191)")
        add(qid, f"number of schools within {radius} m of {name}", len(sel), "schools", "as above")
        if qid == "Q18":
            add(qid, f"nearest school to {name}", f"{nab.loc[d.idxmin(), 'school_id']} {d.min():.1f} m", "m", "as above")

    # ---- drawn rectangle (Q07, Q08, Q09) and the partly covered rectangle (Q16)
    def cells_in(geojson_path):
        g = gpd.read_file(geojson_path).to_crs(CRS).geometry.iloc[0]
        return geometry_mask([mapping(g)], out_shape=F.shape, transform=T, invert=True), g

    m, g = cells_in(ACC / "inputs" / "Q07_polygon.geojson")
    valid = m & np.isfinite(F)
    add("Q07", "cells in the rectangle (cell-centre rule) / with FHI; drawn area", f"{m.sum()} / {valid.sum()}; {g.area / 1e6:.3f} km²",
        "cells", "cell centre inside the polygon")
    for k in range(1, 6):
        n = int((valid & (C == k)).sum())
        add("Q07/Q08", f"class {k} {CLASS_AR[k]}: area", f"{n / 100:.2f} km² = {n * 10} dunums = {100 * n / valid.sum():.2f} %",
            "km² / dunum / %", "100 m cells (0.01 km² = 10 dunums each); % of the cells with FHI")
    cx = T.c + (nab["col"].to_numpy() + 0.5) * T.a
    cy = T.f + (nab["row"].to_numpy() + 0.5) * T.e
    px, py = X[valid], Y[valid]
    dmin = np.min(np.hypot(px[:, None] - cx[None, :], py[:, None] - cy[None, :]), axis=1)
    within, cv = dmin <= 500, C[valid]
    for lab, msk in (("within", within), ("beyond", ~within)):
        parts = ", ".join(f"{CLASS_AR[k]} {((cv == k) & msk).sum() / 100:.2f}" for k in range(1, 6) if ((cv == k) & msk).any())
        add("Q09", f"area {lab} 500 m of any school (km² per class)", f"{msk.sum() / 100:.2f} km² ({parts})", "km²",
            "distance from each cell centre to the nearest school-cell centre (G1 rule); overlapping circles counted once")
    m, g = cells_in(ACC / "inputs" / "Q16_polygon.geojson")
    add("Q16", "cells / with FHI / coverage", f"{m.sum()} / {(m & np.isfinite(F)).sum()} / "
        f"{100 * (m & np.isfinite(F)).sum() / m.sum():.2f} %", "cells, %", "cell-centre rule")
    add("Q16", "area without FHI data", f"{(m & ~np.isfinite(F)).sum() / 100:.2f} km²", "km²", "cell-centre rule")

    # ---- whole governorate (Q10, Q11, Q12, Q29)
    counts = nab["cls"].value_counts().to_dict()
    add("Q10", "schools per FHI class (323 MoE schools in the COD-AB Nablus polygon)",
        ", ".join(f"{CLASS_AR[k]} {counts.get(k, 0)}" for k in (5, 4, 3, 2, 1)), "schools", "class of the school's cell")
    loc = gpd.read_file(RAW / "pcbs" / "hub" / "localities_palestine.geojson").to_crs(CRS)
    j = gpd.sjoin(nab, loc[["LOCCODE", "NAMEAR", "geometry"]], predicate="within", how="left")
    per = j.groupby(["LOCCODE", "NAMEAR"]).size().sort_values(ascending=False)
    add("Q11", "localities with schools / schools assigned / unassigned", f"{len(per)} / {per.sum()} / {int(j['LOCCODE'].isna().sum())}",
        "", "MoE point inside the PCBS locality polygon")
    add("Q11", "largest localities", "; ".join(f"{n} {v}" for (_, n), v in per.head(8).items()), "schools", "as above")
    add("Q11", "الطويل وتل الخشبة (NBL-1071, decision 16 Dec)", int(per.get(("11151311", "الطويل وتل الخشبة"), 0)), "schools", "as above")
    mg = geometry_mask([mapping(gov)], out_shape=F.shape, transform=T, invert=True)
    vs = mg & np.isfinite(S)
    run = vs & (50 > 0.2 * S)
    add("Q12", "Nablus, 50 mm on every cell: cells with S / with runoff / %", f"{vs.sum()} / {run.sum()} / {100 * run.sum() / vs.sum():.2f} %",
        "cells, %", "Q > 0 ⇔ R > 0.2S; % of the cells with soil data; area with runoff " f"{run.sum() / 100:.2f} km²")
    vh = nab[nab["cls"] == 5]
    add("Q29", "very-high schools / of them with runoff at the cell at 30 mm",
        f"{len(vh)} / {int((30 > 0.2 * vh['S']).sum())}", "schools", "Q > 0 at the school cell ⇔ 30 > 0.2S")

    # ---- the cell without FHI (Q15)
    r, c = cell(*to28191(31.764789, 35.555479).coords[0])
    add("Q15", "Jericho cell: row/col, FHI, S, Ia, Q(50 mm)",
        f"row {r}, col {c}; FHI {'no data' if not np.isfinite(F[r, c]) else F[r, c]}; S {S[r, c]:g}; Ia {0.2 * S[r, c]:.1f}; "
        f"Q {float(scs_q(50, S[r, c])):.3f}", "mm", "point → cell; SCS-CN by hand")

    OUT.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(out).to_csv(OUT / "spatial_provisional.csv", index=False, encoding="utf-8-sig")

    # ---- PCBS (Q21-Q24, Q29)
    pop = json.loads((RAW / "pcbs" / "hub" / "locality_population_2017.json").read_text(encoding="utf-8"))
    popd = {str(f["attributes"]["Localities_Code"]): f["attributes"] for f in pop["features"]}
    beita = popd["11151215"]
    xl = pd.read_excel(RAW / "pcbs" / "pcbs_schools_2011-2024.xlsx", header=None)
    hdr = xl.iloc[4].tolist()
    col = hdr.index("2025/2024")
    nablus_rows = [i for i, v in xl[0].items() if v == "نابلس"]
    blocks = ["all authorities", "government", "UNRWA", "private"]
    nab_vals = {b: int(xl.iloc[i, col]) for b, i in zip(blocks, nablus_rows)}
    n_beita = int(per.get(("11151215", "بيتا"), 0))
    hub = "https://www.arcgis.com/home/item.html?id=fed5dc5470834b53876a569d3341f9b2"
    tab = "https://www.pcbs.gov.ps/Portals/_Rainbow/Documents/Schools_en.html"
    pcbs = [
        {"id": "Q21", "indicator": "population_census (both sexes)", "geography": "بيتا 11151215 (locality)", "period": "2017",
         "value": beita["Both_Sexes"], "unit": "persons", "detail": f"males {beita['Males']}, females {beita['Females']}",
         "source": "PCBS Census 2017, Population_Number_Localities_2017 (hub)", "url": hub,
         "checked": "raw hub layer (downloaded 2026-12-14); same layer as the tool, so this checks the import"},
        {"id": "Q22", "indicator": "schools_all_authorities", "geography": "نابلس (governorate)", "period": "2024/2025",
         "value": nab_vals["all authorities"], "unit": "schools (no kindergartens)", "detail": "",
         "source": "PCBS, Distribution of Schools by Supervising Authority ... 2011/2012-2024/2025", "url": tab,
         "checked": "raw Excel table (downloaded 2026-12-05 and 2026-12-11, identical)"},
        {"id": "Q23", "indicator": "schools_government", "geography": "بيتا → not published; نابلس (governorate)", "period": "2024/2025",
         "value": nab_vals["government"], "unit": "schools", "detail": "published levels: country, region, governorate",
         "source": "same table", "url": tab, "checked": "raw Excel table"},
        {"id": "Q24", "indicator": "schools per 1,000 residents (join)", "geography": "بيتا", "period": "schools 2015 (MoE list) / census 2017",
         "value": round(1000 * n_beita / beita["Both_Sexes"], 2), "unit": "schools per 1,000 residents",
         "detail": f"{n_beita} MoE schools inside the PCBS polygon / {beita['Both_Sexes']} residents × 1,000",
         "source": "MoE/UNICEF 2015 (HDX) + PCBS Census 2017", "url": hub, "checked": "raw shapefile + raw hub layers"},
        {"id": "Q29", "indicator": "schools_all_authorities", "geography": "نابلس (governorate)", "period": "2024/2025",
         "value": nab_vals["all authorities"], "unit": "schools", "detail": "the MoE 2015 list has 323: different year and source",
         "source": "same table", "url": tab, "checked": "raw Excel table"},
    ]
    for row in pcbs:
        row["value"] = f"{row['value']:g}" if isinstance(row["value"], float) else str(row["value"])
    pd.DataFrame(pcbs).to_csv(OUT / "pcbs_reference.csv", index=False, encoding="utf-8-sig")

    # ---- citations (Q25-Q27, Q29): the phrase must be on the page
    from pypdf import PdfReader

    def page_text(pdf, p):
        return re.sub(r"\s+", " ", PdfReader(str(ROOT / "rag" / "corpus" / pdf)).pages[p - 1].extract_text() or "")

    def section_text(md, heading):
        t = (ROOT / md).read_text(encoding="utf-8")
        i = t.index(heading)
        j = t.find("\n## ", i + 5)
        return re.sub(r"\s+", " ", t[i:j if j > 0 else None])

    cites = [
        ("Q25", "shadeed_2019", "PDF p. 12", page_text("shadeed_2019.pdf", 12), "five hazard categories (very low, low, medium, high, and very high)",
         "the FHI map was classified into 5 classes by natural breaks (Jenks)"),
        ("Q25", "project_methodology", "§2a FHI classes", section_text("docs/METHODOLOGY.md", "## 2a. FHI classes"), "3.77 / 4.63 / 5.13 / 5.65",
         "the class breaks used by the project; relative classes, not a forecast"),
        ("Q26", "shadeed_2023", "PDF p. 3", page_text("shadeed_2023.pdf", 3), "potential maximum soil retention",
         "Q = 0 for P ≤ 0.2S; Q = (P − 0.2S)² / (P + 0.8S) otherwise"),
        ("Q27", "project_methodology", "§5 School screening", section_text("docs/METHODOLOGY.md", "## 5. School screening"),
         "not a guarantee of safety", "no_modelled_runoff is not a guarantee of safety"),
        ("Q29", "fema_p424_ch5", "PDF p. 151 (printed 5-1)", page_text("fema_p424_school_safety.pdf", 151), "best practic",
         "requirements and best practices to reduce flood risk to new and existing schools"),
        ("Q29", "fema_p424_ch5", "PDF p. 152 (printed 5-2)", page_text("fema_p424_school_safety.pdf", 152), "ASCE 24",
         "ASCE 24 minimum requirements for flood-resistant design of school buildings"),
    ]
    rows_c = []
    for qid, doc, where, text, phrase, claim in cites:
        ok = phrase.lower() in text.lower()
        if not ok:
            print(f"CITATION CHECK FAILED: {qid} {doc} {where}: '{phrase}' not found", file=sys.stderr)
            return 1
        rows_c.append({"id": qid, "document": doc, "page_or_section": where, "claim": claim, "phrase_found": phrase})
    pd.DataFrame(rows_c).to_csv(OUT / "citations_reference.csv", index=False, encoding="utf-8-sig", quoting=csv.QUOTE_MINIMAL)
    print(f"spatial {len(out)} rows, PCBS {len(pcbs)}, citations {len(rows_c)} (all phrases found)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
