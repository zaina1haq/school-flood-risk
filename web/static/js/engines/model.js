/* Sayl: the model rules used by the pages, written exactly like the Python code they mirror.
   Q:      src/runoff.py scs_runoff  -> Ia = ratio * S; Q = (R - Ia)^2 / (R + (1 - ratio) * S) if R > Ia, else 0
   status: src/screening.py runoff_status for UNIFORM rain, with per school
           s   = S of the school's cell (whole mm), sn = smallest S of the valid cells within 500 m,
           cov = 500 m coverage ("ok" | "partial" | "insufficient"), all from /api/map (web/data.py).
   both:   the last box of Dr. Shadeed's sketch, without an invented threshold: runoff is computed in the school's
           own cell (Q > 0, i.e. R > Ia) AND the school's FHI class is High or Very high (4 or 5, Shadeed 2019).
           It marks where two separate facts coincide. It is not a score, a level or a warning.
   tests/test_web.py runs this file with Node and compares it with the Python code. */
var SaylModel = (function () {
  var ratio = 0.2;
  function Q(R, S) {
    if (R == null || S == null || isNaN(R) || isNaN(S)) return NaN;
    var Ia = ratio * S;
    return R > Ia ? (R - Ia) * (R - Ia) / (R + (1 - ratio) * S) : 0;
  }
  function status(R, sc) {
    if (sc.s == null) return 'insufficient_data';
    if (R > ratio * sc.s) return 'runoff_at_school';
    if (sc.cov === 'insufficient') return 'insufficient_data';
    if (sc.sn != null && R > ratio * sc.sn) return 'runoff_nearby';
    return 'no_modelled_runoff';
  }
  var CODE = { runoff_at_school: 2, runoff_nearby: 1, no_modelled_runoff: 0, insufficient_data: -1 };
  function both(status, k) { return status === 'runoff_at_school' && k >= 4; }
  function bothCounts(statusOf, schools) {
    var c = { both: 0, runoff_only: 0, hazard_only: 0, neither: 0 };
    schools.forEach(function (sc) { var st = statusOf(sc), hi = sc.k >= 4, run = st === 'runoff_at_school'; c[run && hi ? 'both' : run ? 'runoff_only' : hi ? 'hazard_only' : 'neither']++; });
    return c;
  }
  function counts(R, schools) {
    var c = { runoff_at_school: 0, runoff_nearby: 0, no_modelled_runoff: 0, insufficient_data: 0 };
    schools.forEach(function (sc) { c[status(R, sc)]++; });
    return c;
  }
  return { setRatio: function (r) { ratio = r; }, ratio: function () { return ratio; }, Q: Q, status: status, code: CODE, counts: counts, both: both, bothCounts: bothCounts };
})();
if (typeof module !== 'undefined') module.exports = SaylModel;
