"""T13: tests for the forecast runoff status (src/screening.py)."""
import math

import pytest

from src.screening import STATUSES, runoff_status

NAN = float("nan")


@pytest.mark.parametrize("q, pct, cov, expected", [
    (2.5, 40.0, "ok", "runoff_at_school"),           # runoff at the school AND nearby -> at_school
    (2.5, 0.0, "ok", "runoff_at_school"),
    (0.01, NAN, "insufficient", "runoff_at_school"),   # the school's own cell is a fact even with poor coverage
    (0.0, 12.3, "ok", "runoff_nearby"),
    (0.0, 1.2, "partial", "runoff_nearby"),
    (0.0, 0.0, "ok", "no_modelled_runoff"),
    (0.0, 0.0, "partial", "no_modelled_runoff"),
    (0.0, NAN, "insufficient", "insufficient_data"),   # cannot claim "nothing nearby"
    (0.0, 5.0, "insufficient", "insufficient_data"),   # A4: no statistics below 50 % coverage
    (NAN, 30.0, "ok", "insufficient_data"),           # school cell NoData
    (None, 0.0, "ok", "insufficient_data"),
])
def test_rules(q, pct, cov, expected):
    assert runoff_status(q, pct, cov) == expected


def test_every_result_is_a_known_status():
    for q in (0.0, 1.0, NAN):
        for pct in (0.0, 10.0):
            for cov in ("ok", "partial", "insufficient"):
                assert runoff_status(q, pct, cov) in STATUSES


@pytest.mark.parametrize("args", [(-0.1, 0.0, "ok"), (0.0, 0.0, "good"), (0.0, NAN, "ok")])
def test_bad_input_raises(args):
    with pytest.raises(ValueError):
        runoff_status(*args)


def test_dry_forecast_with_real_numbers():
    # 13 Dec forecast at the school nearest Nablus centre: R = 0.0, S = 90 -> Q = 0 everywhere
    from src.runoff import scs_runoff
    q = float(scs_runoff(0.0, 90.0))
    assert q == 0.0 and runoff_status(q, 0.0, "ok") == "no_modelled_runoff"
    # uniform 80 mm scenario at the same cell: Q = 25.29 mm > 0
    q80 = float(scs_runoff(80.0, 90.0))
    assert math.isclose(q80, 25.289, abs_tol=1e-3) and runoff_status(q80, 100.0, "ok") == "runoff_at_school"
