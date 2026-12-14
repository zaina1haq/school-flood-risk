"""Steps 3.1-3.4: tests for src/rain.py with a FAKE Open-Meteo (no internet needed)."""
import json
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pytest
import rasterio

from src import config, rain
from src.grid import read_raster

NOW = datetime(2026, 12, 11, 13, 5, tzinfo=timezone.utc)
INIT = 1796968800   # 2026-12-11 06:00 UTC


class FakeResponse:
    def __init__(self, status, payload=None):
        self.status_code, self._payload, self.text = status, payload, json.dumps(payload)

    def json(self):
        return self._payload


class FakeOpenMeteo:
    """Like the Single Runs API: snaps every request to a 0.05 deg 'model grid' and returns
    7 days of hourly rain starting AT the requested run time (first hour empty)."""

    def __init__(self, init=INIT, available=INIT + 21600, fail_first=0, wrong_start=False):
        self.init, self.available, self.calls, self.fail_first = init, available, [], fail_first
        self.wrong_start = wrong_start

    @staticmethod
    def series(lat, lon, n):
        base = round((lat * 100 + lon * 10) % 7, 2)     # different per model point
        return [base / 10] * n

    def get(self, url, params=None, timeout=None):
        if url == config.RAIN_META_URL:
            return FakeResponse(200, {"last_run_initialisation_time": self.init,
                                      "last_run_availability_time": self.available,
                                      "update_interval_seconds": 21600})
        assert url == config.RAIN_SINGLE_RUN_URL
        self.calls.append(params)
        if self.fail_first:
            self.fail_first -= 1
            return FakeResponse(503, {"error": True})
        n = 168
        run = datetime.strptime(params["run"], "%Y-%m-%dT%H:%M") - timedelta(hours=self.wrong_start)
        times = [(run + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(n)]
        out = []
        for la, lo in zip(params["latitude"].split(","), params["longitude"].split(",")):
            mla, mlo = round(round(float(la) / 0.05) * 0.05, 5), round(round(float(lo) / 0.05) * 0.05, 5)
            out.append({"latitude": mla, "longitude": mlo, "elevation": 500.0,
                        "hourly": {"time": times, "precipitation": [None] + self.series(mla, mlo, n - 1)}})
        return FakeResponse(200, out)


@pytest.fixture
def small_S():
    """Master-grid S with only a 60 x 40 block (6 x 4 km) valid, near Nablus."""
    S = np.full((config.GRID_HEIGHT, config.GRID_WIDTH), np.nan)
    S[600:660, 300:340] = 212.0
    S[630, 320] = np.nan                       # an interior NoData cell
    return S


def no_sleep(_):
    pass


# --- time window ---------------------------------------------------------------

def test_window_uses_preceding_hour_stamps():
    start = datetime(2026, 12, 11, 0, tzinfo=timezone.utc)
    times = [(start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(30)]
    values = [100.0] + [1.0] * 29                    # stamp 00:00 is BEFORE the window
    assert rain.window_sum(times, values, start, start + timedelta(hours=24)) == 24.0


def test_window_with_missing_hour_is_nan():
    start = datetime(2026, 12, 11, 0, tzinfo=timezone.utc)
    times = [(start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(25)]
    values = [1.0] * 25
    values[5] = None
    assert np.isnan(rain.window_sum(times, values, start, start + timedelta(hours=24)))
    assert np.isnan(rain.window_sum(times[:20], [1.0] * 20, start, start + timedelta(hours=24)))

# --- F03 (15 Dec): exact hourly stamps in the window -----------------------------

def _series(start, n, step=1):
    return [(start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(0, n, step)]


F03_START = datetime(2026, 12, 11, 0, tzinfo=timezone.utc)
F03_END = F03_START + timedelta(hours=24)


def test_f03_duplicate_stamp_hiding_a_missing_hour_is_nan():
    # 25 values, as many as a complete series, but 05:00 is replaced by a second 04:00:
    # counting stamps would accept it and silently lose one hour of rain.
    times = _series(F03_START, 25)
    times[5] = times[4]
    values = [1.0] * 25
    assert rain.window_problem(times, values, F03_START, F03_END) == "duplicate time stamps"
    assert np.isnan(rain.window_sum(times, values, F03_START, F03_END))


def test_f03_missing_hour_and_unexpected_stamp_are_nan():
    times = _series(F03_START, 25)
    del times[7]
    assert "1 missing" in rain.window_problem(times, [1.0] * 24, F03_START, F03_END)
    shifted = list(_series(F03_START, 25))
    shifted[7] = (F03_START + timedelta(hours=6, minutes=30)).strftime("%Y-%m-%dT%H:%M")
    problem = rain.window_problem(shifted, [1.0] * 25, F03_START, F03_END)
    assert "1 missing" in problem and "1 unexpected" in problem
    assert np.isnan(rain.window_sum(shifted, [1.0] * 25, F03_START, F03_END))


@pytest.mark.parametrize("bad, reason", [
    (float("nan"), "missing or non-numeric"),
    (None, "missing or non-numeric"),
    ("x", "missing or non-numeric"),
    (float("inf"), "missing or non-numeric"),
    (-0.1, "negative precipitation"),
])
def test_f03_bad_values_in_window_are_nan(bad, reason):
    values = [1.0] * 25
    values[10] = bad
    assert reason in rain.window_problem(_series(F03_START, 25), values, F03_START, F03_END)
    assert np.isnan(rain.window_sum(_series(F03_START, 25), values, F03_START, F03_END))


def test_f03_bad_values_outside_window_do_not_matter():
    times = _series(F03_START, 30)                          # 00:00 .. 05:00 next day
    values = [1.0] * 30
    values[0] = None                                        # stamp == start: preceding hour, outside
    values[29] = -5.0                                       # after the end, outside
    assert rain.window_problem(times, values, F03_START, F03_END) is None
    assert rain.window_sum(times, values, F03_START, F03_END) == 24.0


def test_f03_window_boundaries_start_excluded_end_included():
    times = _series(F03_START, 26)
    values = [0.0] * 26
    values[0] = 100.0                                       # stamped at start -> excluded
    values[24] = 2.5                                        # stamped at end -> included
    values[25] = 100.0                                      # after end -> excluded
    assert rain.window_sum(times, values, F03_START, F03_END) == 2.5


def test_f03_unreadable_or_mismatched_series():
    assert rain.window_problem(["2026-12-11 01:00"], [1.0], F03_START, F03_END) == "a time stamp cannot be read"
    assert rain.window_problem(_series(F03_START, 25), [1.0] * 24, F03_START, F03_END) == \
        "times and values differ in length"


@pytest.mark.parametrize("day, hours", [
    (date(2026, 3, 28), 23),      # clocks go forward
    (date(2026, 10, 24), 25),     # clocks go back
    (date(2026, 12, 12), 24),
])
def test_f03_daylight_saving_days_need_exactly_their_hours(day, hours):
    start, end = rain.local_day_window(day)
    times = _series(start, hours + 3)                       # stamp `start` + whole window + 2 later
    values = [1.0] * (hours + 3)
    assert rain.window_problem(times, values, start, end) is None
    assert rain.window_sum(times, values, start, end) == float(hours)
    short = times[:hours]                                   # last window hour missing
    assert np.isnan(rain.window_sum(short, values[:hours], start, end))


def test_tomorrow_is_the_next_local_day():
    assert rain.tomorrow_local(NOW) == date(2026, 12, 12)                 # 15:05 local on 11 Dec
    late = datetime(2026, 12, 11, 22, 30, tzinfo=timezone.utc)             # 00:30 local on 12 Dec
    assert rain.tomorrow_local(late) == date(2026, 12, 13)


def test_local_day_window_winter():
    start, end = rain.local_day_window(date(2026, 12, 12))                 # UTC+2
    assert start == datetime(2026, 12, 11, 22, tzinfo=timezone.utc)
    assert end == datetime(2026, 12, 12, 22, tzinfo=timezone.utc)


@pytest.mark.parametrize("day, hours", [
    (date(2026, 7, 1), 24),       # summer, UTC+3
    (date(2026, 3, 28), 23),      # clocks go forward
    (date(2026, 10, 24), 25),     # clocks go back
])
def test_local_day_window_daylight_saving(day, hours):
    start, end = rain.local_day_window(day)
    assert (end - start) / timedelta(hours=1) == hours


# --- lattice -------------------------------------------------------------------

def test_lattice_covers_every_valid_cell(small_S):
    lat = rain.request_lattice(small_S)
    x, y, _, _ = rain.valid_cell_centres(small_S)
    from scipy.spatial import cKDTree
    d, _ = cKDTree(lat[["x", "y"]].to_numpy()).query(np.column_stack([x, y]))
    assert d.max() <= config.RAIN_LATTICE_M / np.sqrt(2) + 1
    assert lat.lat.between(29, 34).all() and lat.lon.between(34, 36).all()   # WGS84 near Palestine


# --- download + archive + offline rebuild ---------------------------------------

@pytest.fixture
def run_dir(tmp_path, small_S):
    fake = FakeOpenMeteo()
    d = rain.fetch_run(rain.request_lattice(small_S), archive=tmp_path / "archive",
                       session=fake, sleep=no_sleep, now=NOW)
    return d, fake


def test_request_parameters(run_dir):
    _, fake = run_dir
    for p in fake.calls:
        assert p["models"] == "ecmwf_ifs" and p["models"] != "best_match"
        assert p["hourly"] == "precipitation" and p["cell_selection"] == "nearest"
        assert p["run"] == "2026-12-11T06:00"                   # every batch pinned to ONE run
        assert len(p["latitude"].split(",")) <= config.RAIN_BATCH_SIZE


def test_manifest(run_dir):
    d, _ = run_dir
    m = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    assert m["model"] == "ecmwf_ifs" and m["init_utc"] == "2026-12-11T06:00Z"
    assert m["window_local_date"] == "2026-12-12" and m["timezone"] == "Asia/Hebron"
    assert m["window_start_utc"] == "2026-12-11T22:00Z" and m["window_end_utc"] == "2026-12-12T22:00Z"
    assert m["window_start_local"] == "2026-12-12T00:00:00+02:00" and m["window_hours"] == 24
    assert "CC BY 4.0" in m["attribution"]


def test_points_are_deduplicated(run_dir):
    d, _ = run_dir
    pts, m = rain.load_points(d)
    assert not pts.duplicated(["lat", "lon"]).any()
    assert pts.n_requests.sum() == m["n_requested"]
    assert len(pts) < m["n_requested"]                       # the 3 km lattice oversamples


def test_build_rain_values_preserved(run_dir, small_S, tmp_path):
    d, _ = run_dir
    out = tmp_path / "rain"
    info = rain.build_rain(d, small_S, out)
    R, prof = read_raster(out / f"{info['stem']}.tif")
    ids, _ = read_raster(out / f"{info['stem']}_pointid.tif")
    pts, _ = rain.load_points(d)
    assert np.array_equal(np.isnan(R), np.isnan(small_S))    # NaN exactly where S is NoData
    ok = np.isfinite(R)
    expected = pts.R_mm.to_numpy()[ids[ok].astype(int)]
    assert np.allclose(R[ok], expected, atol=1e-5)          # every cell = its point's total
    assert set(np.round(np.unique(R[ok]), 4)) <= set(np.round(pts.R_mm, 4))
    assert len(np.unique(ids[ok])) == info["n_points_used"]
    with rasterio.open(out / f"{info['stem']}.tif") as src:
        assert src.tags()["model"] == "ecmwf_ifs"


def test_offline_rebuild_is_identical(run_dir, small_S, tmp_path):
    d, _ = run_dir
    a = rain.build_rain(d, small_S, tmp_path / "a")      # no session: archive only
    b = rain.build_rain(d, small_S, tmp_path / "b")
    Ra, _ = read_raster(tmp_path / "a" / f"{a['stem']}.tif")
    Rb, _ = read_raster(tmp_path / "b" / f"{b['stem']}.tif")
    assert np.array_equal(Ra, Rb, equal_nan=True)


def test_conflicting_duplicate_raises(run_dir):
    d, _ = run_dir
    f = sorted((d / "raw").glob("batch_*.json"))[0]
    data = json.loads(f.read_text(encoding="utf-8"))
    dup = json.loads(json.dumps(data["response"][0]))
    dup["hourly"]["precipitation"] = [9.9] * len(dup["hourly"]["precipitation"])
    data["response"].append(dup)
    f.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        rain.load_points(d)


# --- failures ------------------------------------------------------------------

def test_answer_from_another_run_is_rejected(tmp_path, small_S):
    fake = FakeOpenMeteo(wrong_start=True)
    d = rain.fetch_run(rain.request_lattice(small_S), archive=tmp_path, session=fake,
                       sleep=no_sleep, now=NOW)
    with pytest.raises(ValueError, match="not at the run time"):
        rain.load_points(d)


def test_too_fresh_run_falls_back_to_previous_run(tmp_path, small_S):
    # the 12 UTC run became available at 13:00; at 13:05 it is < 10 min old -> use 06 UTC
    fake = FakeOpenMeteo(init=INIT + 21600, available=NOW.timestamp() - 300)
    d = rain.fetch_run(rain.request_lattice(small_S), archive=tmp_path, session=fake,
                       sleep=no_sleep, now=NOW)
    assert {p["run"] for p in fake.calls} == {"2026-12-11T06:00"}
    assert json.loads((d / "manifest.json").read_text())["init_utc"] == "2026-12-11T06:00Z"


def test_window_covers_24_future_hours_of_the_run(run_dir):
    d, _ = run_dir
    m = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    raw = json.loads(sorted((d / "raw").glob("batch_*.json"))[0].read_text(encoding="utf-8"))
    times = raw["response"][0]["hourly"]["time"]
    used = [t for t in times if "2026-12-11T22:00" < t <= "2026-12-12T22:00"]   # (start, end] in UTC
    assert len(used) == 24 and used[0] == "2026-12-11T23:00" and used[-1] == "2026-12-12T22:00"
    pts, _ = rain.load_points(d)
    first = raw["response"][0]
    expected = sum(v for t, v in zip(first["hourly"]["time"], first["hourly"]["precipitation"]) if t in used)
    assert pts.loc[(pts.lat == round(first["latitude"], 5)) & (pts.lon == round(first["longitude"], 5)),
                   "R_mm"].item() == pytest.approx(expected)
    assert m["window_start_utc"] > m["request_time_utc"] > m["init_utc"]   # future hours only


def test_retries_then_succeeds(tmp_path, small_S):
    waits = []
    fake = FakeOpenMeteo(fail_first=2)
    rain.fetch_run(rain.request_lattice(small_S), archive=tmp_path, session=fake,
                   sleep=waits.append, now=NOW)
    assert waits[:2] == [5, 15]


def test_a_day_that_has_started_is_refused(tmp_path, small_S):
    with pytest.raises(ValueError, match="already started"):
        rain.fetch_run(rain.request_lattice(small_S), day=date(2026, 12, 11), archive=tmp_path,
                       session=FakeOpenMeteo(), sleep=no_sleep, now=NOW)


def test_day_beyond_hourly_range_is_refused(tmp_path, small_S):
    with pytest.raises(ValueError, match="90 h"):
        rain.fetch_run(rain.request_lattice(small_S), day=date(2026, 12, 16), archive=tmp_path,
                       session=FakeOpenMeteo(), sleep=no_sleep, now=NOW)


def test_archived_run_is_never_overwritten(run_dir, small_S):
    d, _ = run_dir
    with pytest.raises(FileExistsError):
        rain.fetch_run(rain.request_lattice(small_S), archive=d.parent, session=FakeOpenMeteo(),
                       sleep=no_sleep, now=NOW)


def test_output_from_another_run_is_not_overwritten(run_dir, small_S, tmp_path):
    d, _ = run_dir
    out = tmp_path / "rain"
    info = rain.build_rain(d, small_S, out)
    rain.build_rain(d, small_S, out)                       # same run again: allowed
    meta = out / f"{info['stem']}.json"
    meta.write_text(meta.read_text(encoding="utf-8").replace(info["manifest"]["run_id"], "other_run"),
                    encoding="utf-8")
    with pytest.raises(FileExistsError):
        rain.build_rain(d, small_S, out)


def test_service_down_raises(tmp_path, small_S):
    fake = FakeOpenMeteo(fail_first=99)
    with pytest.raises(RuntimeError, match="unavailable"):
        rain.fetch_run(rain.request_lattice(small_S), archive=tmp_path, session=fake,
                       sleep=no_sleep, now=NOW)


@pytest.mark.parametrize("now, status, current", [
    (datetime(2026, 12, 11, 15, 40, tzinfo=timezone.utc), "tomorrow", True),
    (datetime(2026, 12, 11, 22, 30, tzinfo=timezone.utc), "today", False),    # 00:30 local on 12 Dec
    (datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc), "past", False),
    (datetime(2026, 12, 9, 9, 0, tzinfo=timezone.utc), "later", False),
])
def test_forecast_freshness(now, status, current):
    f = rain.forecast_freshness({"window_local_date": "2026-12-12"}, now)
    assert (f["status"], f["is_current"]) == (status, current)
    if status == "past":
        assert "ARCHIVED" in f["label"]


def test_forecast_freshness_without_local_date():
    f = rain.forecast_freshness({"window_start_utc": "2026-12-11T15:00Z"}, NOW)
    assert f["status"] == "unknown" and not f["is_current"]
