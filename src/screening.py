"""Forecast runoff status of a school (team decision T13, 12 Dec 2026).

The status DESCRIBES the model result for tomorrow's forecast. It is not a flood warning,
not a hazard level and not a risk class (T10 still applies: no scores, no invented thresholds).
The only boundary used is Q > 0, i.e. R > Ia = 0.2 S, the onset point of the SCS-CN equation
the professors approved (T4).

Inputs come from the school screening table (Step 5.1, Basmala):
- `q_school`        I1: Q (mm) at the school's own cell; NaN if the cell is NoData;
- `pct_runoff_500`  I2: % of valid cells within 500 m with Q > 0;
- `coverage_500`    I2: coverage status within 500 m (A4): "ok", "partial" or "insufficient".

Rules, applied in this order (the first one that matches wins):
1. the school's cell is NoData                       -> "insufficient_data"
2. Q > 0 at the school's cell                        -> "runoff_at_school"
   (also when nearby cells have runoff; the 250/500 m numbers are reported beside it)
3. 500 m coverage is "insufficient" (< 50 % valid)   -> "insufficient_data"
   (A4: no neighbourhood statistics, so "nothing nearby" cannot be claimed)
4. any valid cell within 500 m has Q > 0             -> "runoff_nearby"
5. otherwise                                         -> "no_modelled_runoff"
   (never "safe": answers add the not-a-guarantee sentence and the limitations)

500 m is used because it contains the 250 m neighbourhood; both radii are always reported.
If there is no forecast at all (download failed and no archived run), no status is given:
the tools report that the forecast is unavailable.
"""
from __future__ import annotations

import math

STATUSES = ("runoff_at_school", "runoff_nearby", "no_modelled_runoff", "insufficient_data")
COVERAGE = ("ok", "partial", "insufficient")


def _missing(v) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v))


def runoff_status(q_school, pct_runoff_500, coverage_500) -> str:
    """One of STATUSES for one school (rules in the module docstring)."""
    if coverage_500 not in COVERAGE:
        raise ValueError(f"coverage_500 must be one of {COVERAGE}, got {coverage_500!r}")
    if _missing(q_school):
        return "insufficient_data"
    if q_school < 0:
        raise ValueError(f"Q cannot be negative: {q_school}")
    if q_school > 0:
        return "runoff_at_school"
    if coverage_500 == "insufficient":
        return "insufficient_data"
    if _missing(pct_runoff_500):
        raise ValueError("pct_runoff_500 is missing although 500 m coverage is ok/partial")
    if pct_runoff_500 > 0:
        return "runoff_nearby"
    return "no_modelled_runoff"
