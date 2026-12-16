"""Tests for the shared forecast-bundle check `src.forecast_bundle` and the CRS rule of `src.grid`
(review findings F01 and F10.6, 15 Dec). Synthetic rasters only: no project data needed."""
import json

import numpy as np
import pytest
import rasterio
from rasterio.crs import CRS

from src import config
from src.forecast_bundle import BundleError, file_identity, validate_bundle
from src.grid import checked_crs, master_profile, read_raster

SHAPE = (config.GRID_HEIGHT, config.GRID_WIDTH)
R_META = {"run_id": "ecmwf_ifs_2026121406_req20261214T1000Z", "model": "ecmwf_ifs", "init_utc": "2026-12-14T06:00Z",
          "window_local_date": "2026-12-15", "window_start_utc": "2026-12-14T22:00Z",
          "window_end_utc": "2026-12-15T22:00Z", "window_hours": 24, "timezone": "Asia/Hebron"}


def _write(path, meta=None, profile=None, value=0.0):
    prof = profile or master_profile()
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(np.full((prof["height"], prof["width"]), value, "float32"), 1)
    if meta is not None:
        path.with_suffix(".json").write_text(json.dumps(meta), encoding="utf-8")
    return path


def _pair(tmp_path, r_meta=None, q_meta=None, stem="ecmwf_ifs_2026121406_for20261215"):
    r = _write(tmp_path / f"wb_R_{stem}.tif", R_META if r_meta is None else r_meta)
    qm = {k: v for k, v in R_META.items() if k not in ("run_id", "timezone")} | {"R_source": r.name}
    q = _write(tmp_path / f"wb_Q_{stem}.tif", qm if q_meta is None else q_meta)
    return r, q


def test_consistent_forecast_bundle_passes(tmp_path):
    r, q = _pair(tmp_path)
    b = validate_bundle(r, q)
    assert b["kind"] == "forecast" and b["window_local_date"] == "2026-12-15" and b["run_id"] == R_META["run_id"]
    assert b["identity"] == (file_identity(r), file_identity(q))


@pytest.mark.parametrize("change, message", [
    ({"R_source": "wb_R_other.tif"}, "made from"),
    ({"window_local_date": "2026-12-16"}, "window_local_date"),
    ({"init_utc": "2026-12-13T06:00Z"}, "init_utc"),
    ({"model": "icon_eu"}, "model"),
    ({"window_end_utc": "2026-12-15T23:00Z"}, "window_end_utc"),
    ({"window_hours": 25}, "window_hours"),
    ({"run_id": "another_run"}, "run_id"),
])
def test_any_provenance_disagreement_is_refused(tmp_path, change, message):
    r, _ = _pair(tmp_path)
    qm = {k: v for k, v in R_META.items() if k not in ("run_id", "timezone")} | {"R_source": r.name} | change
    q = _write(tmp_path / "wb_Q_ecmwf_ifs_2026121406_for20261215.tif", qm)
    with pytest.raises(BundleError, match=message):
        validate_bundle(r, q)


def test_missing_or_unreadable_metadata_is_refused(tmp_path):
    r, q = _pair(tmp_path)
    q.with_suffix(".json").unlink()
    with pytest.raises(BundleError, match="metadata file missing"):
        validate_bundle(r, q)
    q.with_suffix(".json").write_text("{broken", encoding="utf-8")
    with pytest.raises(BundleError, match="unreadable"):
        validate_bundle(r, q)


def test_runoff_must_record_its_rain_and_both_must_give_the_day(tmp_path):
    r, q = _pair(tmp_path, q_meta={"window_local_date": "2026-12-15"})
    with pytest.raises(BundleError, match="R_source"):
        validate_bundle(r, q)
    r, q = _pair(tmp_path, r_meta={"run_id": "x"})
    with pytest.raises(BundleError, match="window_local_date"):
        validate_bundle(r, q)


def test_off_grid_raster_is_refused(tmp_path):
    r, q = _pair(tmp_path)
    _write(q, None, master_profile() | {"width": 10, "height": 10})
    with pytest.raises(BundleError, match="master grid"):
        validate_bundle(r, q)


def test_raster_in_another_crs_is_refused_not_relabelled(tmp_path):
    r, q = _pair(tmp_path)
    _write(q, None, master_profile() | {"crs": CRS.from_epsg(4326)})
    with pytest.raises(BundleError, match="refusing to relabel"):
        validate_bundle(r, q)
    with pytest.raises(ValueError, match="refusing to relabel"):
        read_raster(q)


def test_crs_rule_assigns_only_when_the_file_has_no_real_crs():
    master = CRS.from_string(config.CRS)
    assert checked_crs(None) == master
    assert checked_crs(CRS.from_epsg(28191)) == master
    assert checked_crs(CRS.from_wkt('LOCAL_CS["unknown",UNIT["metre",1]]')) == master
    for other in (4326, 2039, 32636):                          # WGS84, Israeli TM Grid, UTM 36N
        with pytest.raises(ValueError):
            checked_crs(CRS.from_epsg(other))


def test_scenario_bundle_needs_matching_names(tmp_path):
    r = _write(tmp_path / "TEST_wb_R_uniform80.tif", {"scenario": "80"})
    q = _write(tmp_path / "TEST_wb_Q_uniform80.tif", {"scenario": "80"})
    assert validate_bundle(r, q)["kind"] == "scenario"
    q50 = _write(tmp_path / "TEST_wb_Q_uniform50.tif", {"scenario": "50"})
    with pytest.raises(BundleError, match="scenario names differ"):
        validate_bundle(r, q50)
    f, _ = _pair(tmp_path)
    with pytest.raises(BundleError, match="scenario raster cannot be paired"):
        validate_bundle(f, q)


@pytest.mark.data
def test_the_validated_project_bundles_pass():
    pairs = [(config.RAIN_OUT / "wb_R_ecmwf_ifs_2026121106_for20261212.tif",
              config.RUNOFF_OUT / "wb_Q_ecmwf_ifs_2026121106_for20261212.tif"),
             (config.RAIN_OUT / "wb_R_ecmwf_ifs_2026121206_for20261213.tif",
              config.RUNOFF_OUT / "wb_Q_ecmwf_ifs_2026121206_for20261213.tif"),
             (config.RUNOFF_OUT / "TEST_wb_R_uniform80.tif", config.RUNOFF_OUT / "TEST_wb_Q_uniform80.tif")]
    for r, q in pairs:
        if not (r.exists() and q.exists()):
            pytest.skip("project rasters not on this machine")
        validate_bundle(r, q)
