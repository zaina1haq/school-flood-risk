/* Sayl: the model rules used by the pages, written exactly like the Python code they mirror.
   Q:      src/runoff.py scs_runoff  -> Ia = ratio * S; Q = (R - Ia)^2 / (R + (1 - ratio) * S) if R > Ia, else 0
   status: src/screening.py runoff_status for UNIFORM rain, with per school
           s   = S of the school's cell (whole mm), sn = smallest S of the valid cells within 500 m,
           cov = 500 m coverage ("ok" | "partial" | "insufficient"), all from /api/map (web/data.py).
   both:   the last box of Dr. Shadeed's sketch, without an invented threshold: runoff is computed in the school's
           own cell (Q > 0, i.e. R > Ia) AND the school's FHI class is High or Very high (4 or 5, Shadeed 2019).
           It marks where two separate facts coincide, for a first screening. It is not a score, a level or a warning.
   missing data is never zero: no rain value, no S or too little coverage -> insufficient_data (as the tools);
           in the both view a school whose runoff status or FHI class (0 = no data) is unknown is 'insufficient'.
   tests/test_web.py runs this file with Node and compares it with the Python code. */
var SaylModel = (function () {
  var ratio = 0.2;
  function Q(R, S) {
    if (R == null || S == null || isNaN(R) || isNaN(S)) return NaN;
    var Ia = ratio * S;
    return R > Ia ? (R - Ia) * (R - Ia) / (R + (1 - ratio) * S) : 0;
  }
  function status(R, sc) {
    if (R == null || isNaN(R) || sc.s == null) return 'insufficient_data';
    if (R > ratio * sc.s) return 'runoff_at_school';
    if (sc.cov === 'insufficient') return 'insufficient_data';
    if (sc.sn != null && R > ratio * sc.sn) return 'runoff_nearby';
    return 'no_modelled_runoff';
  }
  var CODE = { runoff_at_school: 2, runoff_nearby: 1, no_modelled_runoff: 0, insufficient_data: -1 };
  function both(status, k) { return status === 'runoff_at_school' && k >= 4; }
  function bothKind(status, k) {
    if (!(status in CODE) || status === 'insufficient_data' || !(k >= 1 && k <= 5)) return 'insufficient';
    var hi = k >= 4, run = status === 'runoff_at_school';
    return run && hi ? 'both' : run ? 'runoff_only' : hi ? 'hazard_only' : 'neither';
  }
  function bothCounts(statusOf, schools) {
    var c = { both: 0, runoff_only: 0, hazard_only: 0, neither: 0, insufficient: 0 };
    schools.forEach(function (sc) { c[bothKind(statusOf(sc), sc.k)]++; });
    return c;
  }
  function counts(R, schools) {
    var c = { runoff_at_school: 0, runoff_nearby: 0, no_modelled_runoff: 0, insufficient_data: 0 };
    schools.forEach(function (sc) { c[status(R, sc)]++; });
    return c;
  }
  // Schools of an answer, for the map: the real assistant names the id «رقم المدرسة» (assistant/compose.py), the test assistant school_id.
  function schoolIds(layers) {
    var ids = [];
    (layers || []).forEach(function (L) { ((L.geojson || {}).features || []).forEach(function (f) {
      var p = f.properties || {}, id = p.school_id || p['رقم المدرسة'];
      if (id && ids.indexOf(id) < 0) ids.push(id);
    }); });
    return ids;
  }
  // The rain an answer was calculated with (technical, as the tools returned it), for the map. null: the answer used no rain.
  // others: the answer also used other rain (several scenarios, or a scenario and a forecast), which the map cannot show at once.
  function answerRain(technical, trace) {
    var t = technical || {}, sc = t.scenario, fc = t.forecast, mm = sc ? sc.scenario_mm : null;
    if (typeof mm === 'number' && isFinite(mm) && mm >= 0) {
      var other = (trace || []).some(function (x) { var a = x.arguments || {}; return x.status === 'ok' && typeof a.scenario_mm === 'number' && a.scenario_mm !== mm; });
      return { mode: 'scenario', mm: mm, others: !!fc || other };
    }
    return fc ? { mode: 'forecast', day: fc.forecast_day || null, tomorrow: fc.targets_tomorrow !== false } : null;
  }
  // Ends of the chart's axes in mm: 0-100 of rain and 0-40 of runoff, longer only for a scenario that does not fit.
  function chartAxes(R, S) {
    var rain = R > 100 ? Math.ceil(R / 50) * 50 : 100;
    return { rain: rain, runoff: Math.max(40, Math.ceil(Q(rain, S) / 20) * 20) };
  }
  return { chartAxes: chartAxes, answerRain: answerRain, setRatio: function (r) { ratio = r; }, ratio: function () { return ratio; }, Q: Q, status: status, code: CODE, counts: counts, both: both, bothKind: bothKind, bothCounts: bothCounts, schoolIds: schoolIds };
})();
if (typeof module !== 'undefined') module.exports = SaylModel;
