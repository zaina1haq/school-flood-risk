"""Download PCBS layers from the PCBS Spatial Data Download Hub (ArcGIS) into data/raw/pcbs/hub/ (Step 6.1).

Usage:  python scripts/download_pcbs_hub.py

Layers (owner PCBS, https://geospatial-file-download-center-pcbs.hub.arcgis.com):
- localities_palestine:    "تجمعات فلسطين _ Localities Palestine" polygons (LOCCODE, NAMEAR, NAMEEN, GOVCODE)
- locality_population_est: "Locality_Estimated_Population ... 1997_2026", columns F2017 ... F2026 (projections)
- locality_population_2017: "Population_Number_Localities_2017", 2017 census, males / females / both sexes

Each layer is saved as returned by the service (GeoJSON in EPSG:4326 for polygons, JSON attributes for
tables) and `manifest.json` records the item id, owner, the service's own dates, the request URL and
the download time. Licence: the hub items state none ("licenseInfo" empty); see docs/DATA_SOURCES.md.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "pcbs" / "hub"
SERVICES = "https://services8.arcgis.com/x3OYmfTujNHGdoex/arcgis/rest/services"
ITEMS = "https://www.arcgis.com/sharing/rest/content/items"
LAYERS = {
    "localities_palestine": {"item": "409614954a094c43ab5074ffa37bee3d", "service": "Localities_Palestine", "layer": 36,
                             "geometry": True},
    "locality_population_est": {"item": "d2b1e111278342fcb4d892c1407b72b9",
                                "service": "Loc_Estimated_Population_2017_2026", "layer": 5, "geometry": False},
    "locality_population_2017": {"item": "fed5dc5470834b53876a569d3341f9b2", "service": "Population_Number_Localities",
                                 "layer": 0, "geometry": False},
}


def _utc(ms) -> str | None:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if ms else None


def get_json(url: str, params: dict | None = None) -> dict:
    r = requests.get(url, params=params, timeout=120)
    r.raise_for_status()
    j = r.json()
    if "error" in j:
        raise RuntimeError(f"{url}: {j['error']}")
    return j


def download(name: str, spec: dict) -> dict:
    layer_url = f"{SERVICES}/{spec['service']}/FeatureServer/{spec['layer']}"
    item = get_json(f"{ITEMS}/{spec['item']}", {"f": "json"})
    meta = get_json(layer_url, {"f": "json"})
    params = {"where": "1=1", "outFields": "*", "f": "geojson" if spec["geometry"] else "json",
              "returnGeometry": "true" if spec["geometry"] else "false"}
    data = get_json(f"{layer_url}/query", params)
    if data.get("exceededTransferLimit") or data.get("properties", {}).get("exceededTransferLimit"):
        raise RuntimeError(f"{name}: more records than one request returns; add paging")
    n = len(data["features"])
    path = OUT / f"{name}.{'geojson' if spec['geometry'] else 'json'}"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return {
        "file": path.name, "records": n, "title": item.get("title"), "owner": item.get("owner"),
        "item_id": spec["item"], "item_url": f"https://www.arcgis.com/home/item.html?id={spec['item']}",
        "layer_url": layer_url, "query": params,
        "item_created_utc": _utc(item.get("created")), "item_modified_utc": _utc(item.get("modified")),
        "data_last_edit_utc": _utc((meta.get("editingInfo") or {}).get("dataLastEditDate")),
        "licence": item.get("licenseInfo") or "none stated on the item",
        "fields": [f["name"] for f in meta.get("fields", [])],
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {"downloaded_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "hub": "https://geospatial-file-download-center-pcbs.hub.arcgis.com", "layers": {}}
    for name, spec in LAYERS.items():
        manifest["layers"][name] = download(name, spec)
        print(f"{name}: {manifest['layers'][name]['records']} records")
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
