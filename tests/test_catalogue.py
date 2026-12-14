"""Step 7.2 (H8): the layer catalogue loads and is complete."""
from src import catalogue

TOOL_LAYERS = {"fhi", "fhi_class", "s_retention", "ia", "rain_forecast", "runoff_q", "schools_moe2015", "schools_osm",
               "school_screening", "nablus_boundary", "governorates", "localities_pcbs", "pcbs_indicators", "documents"}


def test_yaml_loads_and_ids_unique():
    layers = catalogue.load()["layers"]
    ids = [x["id"] for x in layers]
    assert len(ids) == len(set(ids))
    assert TOOL_LAYERS <= set(ids)


def test_every_entry_has_the_required_fields():
    for layer in catalogue.load()["layers"]:
        missing = [k for k in catalogue.REQUIRED if k not in layer or layer[k] in (None, "")]
        assert not missing, (layer["id"], missing)
        assert set(layer["query"]) <= catalogue.QUERY_TYPES, layer["id"]
        assert any("؀" <= ch <= "ۿ" for ch in layer["name_ar"]), layer["id"]


def test_describe_and_unknown():
    assert catalogue.describe_layer("fhi")["resolution_m"] == 100
    r = catalogue.describe_layer("nope")
    assert r["status"] == "unknown_layer" and "fhi" in r["available"]
    assert {x["id"] for x in catalogue.list_layers()} >= TOOL_LAYERS
