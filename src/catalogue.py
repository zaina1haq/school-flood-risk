"""Layer catalogue (Step 7.2, H8; brief M1): catalogue/layers.yaml for list_layers / describe_layer."""
from __future__ import annotations

from functools import lru_cache

import yaml

from src import config

CATALOGUE_PATH = config.ROOT / "catalogue" / "layers.yaml"
REQUIRED = ("id", "name_en", "name_ar", "kind", "path", "source", "licence", "coverage", "crs", "resolution_m",
            "fields", "date", "query")
QUERY_TYPES = {"point", "distance", "area", "aggregate", "lookup", "search"}


@lru_cache(maxsize=1)
def load(path=None) -> dict:
    with open(path or CATALOGUE_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


def list_layers() -> list[dict]:
    """Short entries: id, names, kind, what can be asked, date."""
    return [{k: layer[k] for k in ("id", "name_en", "name_ar", "kind", "query", "date")} for layer in load()["layers"]]


def describe_layer(layer_id: str) -> dict:
    """Full catalogue entry, or {'status': 'unknown_layer', 'available': [...]}."""
    for layer in load()["layers"]:
        if layer["id"] == layer_id:
            return {"status": "ok", **layer}
    return {"status": "unknown_layer", "layer_id": layer_id, "available": [x["id"] for x in load()["layers"]]}
