/* Sayl: the same layers as the 3D map (engines/sayl3d.js) on a north-up street map. Streets: OpenStreetMap, through
   Leaflet, from the internet; cells, schools and results: /api/map and /api/forecast, on this computer, so they stay
   visible without internet. Nothing of them is sent: the street server only gets the numbers of the map squares.
   The position of the cells is data.geo (web/data.py): a cubic fit from grid (column, row) to EPSG:3857, checked in
   tests/test_web.py. opt: rain, mode, forecast, missing, highlight, onPick, onStreets(ok). */
var SaylFlat = (function () {
  var DRY = '#C4CCD8', NODATA = '#B692F6', W1 = [157, 183, 255], W2 = [31, 75, 255], W3 = [10, 35, 127];
  var FHI = [NODATA, '#D3DFEC', '#A9C2E0', '#F6D77A', '#F5AB63', '#E5352B'];
  function mix(a, b, t) { return '#' + a.map(function (x, i) { return ('0' + Math.round(x + (b[i] - x) * t).toString(16)).slice(-2); }).join('').toUpperCase(); }
  // The colour of one cell: the rules of targets() in sayl3d.js. q: runoff in mm (NaN: unknown), k: FHI class (0: no data).
  function colour(mode, q, k) {
    if (mode === 'hazard') return FHI[k] || NODATA;
    if (isNaN(q) || (mode === 'both' && !k)) return NODATA;
    if (mode === 'both') return q > 0 ? (k >= 4 ? '#B42318' : '#9DB7FF') : k >= 4 ? '#F1E4C8' : DRY;
    if (q <= 0) return DRY;
    var t = Math.min(1, Math.ceil(q / 45 * 20) / 20);                       // 20 shades up to 45 mm
    return t < 0.4 ? mix(W1, W2, t / 0.4) : mix(W2, W3, (t - 0.4) / 0.6);
  }
  function pin(mode, code, k) {
    if (mode === 'hazard') return '#0B0D12';
    if (mode === 'both') return code < 0 || !(k >= 1) ? '#7F56D9' : code === 2 && k >= 4 ? '#B42318' : '#0B0D12';
    return code < 0 ? '#7F56D9' : ['#0B0D12', '#EF8A3B', '#E5352B'][code];
  }
  // EPSG:3857 metres of a grid corner (column c, row r; not whole numbers inside a cell)
  function metres(geo, W, H, c, r) {
    var u = c / W, v = r / H, b = [1, u, v, u * u, u * v, v * v, u * u * u, u * u * v, u * v * v, v * v * v], x = 0, y = 0;
    for (var i = 0; i < 10; i++) { x += geo.x[i] * b[i]; y += geo.y[i] * b[i]; }
    return [x, y];
  }
  return { colour: colour, pin: pin, metres: metres };
})();

function saylFlatMap(el, data, opt) {
  var L = window.L, W = data.W, H = data.H, WORLD = 2 * Math.PI * 6378137, N = (W + 1) * (H + 1), X = new Float64Array(N), Y = new Float64Array(N), n = 0;
  function u8(b64) { var s = atob(b64), a = new Uint8Array(s.length); for (var i = 0; i < s.length; i++) a[i] = s.charCodeAt(i); return a; }
  var S = new Uint16Array(u8(data.S).buffer), K = u8(data.cls), st = { mode: 'runoff', rain: 0, highlight: '', missing: false, fkey: null, grid: null, statuses: null };
  for (var r = 0; r <= H; r++) for (var c = 0; c <= W; c++, n++) { var m = SaylFlat.metres(data.geo, W, H, c, r); X[n] = m[0] / WORLD + 0.5; Y[n] = 0.5 - m[1] / WORLD; }
  function ll(c, r) { var m = SaylFlat.metres(data.geo, W, H, c, r), p = L.CRS.EPSG3857.projection.unproject(L.point(m[0], m[1])); return p; }
  var all = L.latLngBounds([ll(0, 0), ll(W, 0), ll(0, H), ll(W, H)]);
  var map = L.map(el, { zoomControl: false, scrollWheelZoom: false, preferCanvas: true, minZoom: 9, maxZoom: 18, zoomSnap: 0.25, maxBounds: all.pad(0.6) });
  map.attributionControl.setPrefix('<a href="https://leafletjs.com" target="_blank" rel="noopener">Leaflet</a>');
  map.fitBounds(all);

  var got = false, told = null, streets = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a>' });
  function tell(ok) { if (ok !== told) { told = ok; if (opt.onStreets) opt.onStreets(ok); } }
  streets.on('tileload', function () { got = true; tell(true); }).on('tileerror', function () { if (!got) tell(false); });
  var slow = setTimeout(function () { if (!got) tell(false); }, 8000);
  streets.addTo(map);

  map.createPane('cells').style.zIndex = 350;
  var cv = L.DomUtil.create('canvas', 'leaflet-zoom-hide', map.getPane('cells')), groups = {};
  function paint() {                                                       // cells by colour; done when the layer or the rain changes
    groups = {};
    for (var i = 0; i < W * H; i++) {
      if (S[i] === 65535) continue;                                        // outside the governorate
      var q = st.mode === 'hazard' ? 0 : st.missing ? NaN : st.grid ? (st.grid[i] === 65535 ? NaN : st.grid[i] / 100) : SaylModel.Q(st.rain, S[i] === 65534 ? NaN : S[i]);
      var col = SaylFlat.colour(st.mode, q, K[i]); (groups[col] = groups[col] || []).push(i);
    }
  }
  function draw() {
    var size = map.getSize(), pad = size.multiplyBy(0.25), tl = map.containerPointToLayerPoint(pad.multiplyBy(-1)).round(), w = Math.ceil(size.x * 1.5), h = Math.ceil(size.y * 1.5), dpr = Math.min(2, window.devicePixelRatio || 1);
    L.DomUtil.setPosition(cv, tl); cv.width = w * dpr; cv.height = h * dpr; cv.style.width = w + 'px'; cv.style.height = h + 'px';
    var g = cv.getContext('2d'), k = 256 * Math.pow(2, map.getZoom()) * dpr, o = map.getPixelOrigin().add(tl).multiplyBy(dpr);      // in screen pixels
    for (var col in groups) {
      g.globalAlpha = col === '#C4CCD8' ? 0.35 : 0.6; g.fillStyle = col;
      for (var j = 0, A = groups[col]; j < A.length; j++) {                // one rectangle per cell: a single path of all cells blocked the page for seconds
        var i = A[j], a = Math.floor(i / W) * (W + 1) + i % W, x = Math.round(X[a] * k - o.x), y = Math.round(Y[a] * k - o.y), x2 = Math.round(X[a + 1] * k - o.x), y2 = Math.round(Y[a + W + 1] * k - o.y);
        if (x2 < 0 || y2 < 0 || x > cv.width || y > cv.height) continue;
        g.fillRect(x, y, x2 - x, y2 - y);                                  // to the corner of the next cell: no gap and no overlap
      }
    }
  }
  map.on('moveend resize', draw);                                            // a zoom also ends with moveend

  function code(s) { if (st.missing) return -1; var v = SaylModel.code[st.statuses ? (st.statuses[s.id] || {}).status : SaylModel.status(st.rain, s)]; return v == null ? -1 : v; }
  var pins = data.schools.map(function (s) {
    var p = L.circleMarker([s.lat, s.lon], { radius: 5, weight: 1.5, color: '#fff', fillOpacity: 1 }).addTo(map);
    p.bindTooltip(s.ar || s.id, { direction: 'top' });
    p.on('click', function (e) { if (opt.onPick) opt.onPick({ id: s.id, ar: s.ar, en: s.en, ia: s.ia, k: s.k, fhi: s.fhi, s: s.s, cov: s.cov, status: code(s), x: e.containerPoint.x, y: e.containerPoint.y }); });
    return p;
  });
  function mark() {
    var hl = st.highlight ? st.highlight.split(',') : [];
    data.schools.forEach(function (s, i) {
      var on = hl.indexOf(s.id) >= 0, p = pins[i];
      p.setStyle({ fillColor: hl.length && !on ? '#FFFFFF' : SaylFlat.pin(st.mode, code(s), s.k), color: hl.length && !on ? '#667085' : on ? '#0B0D12' : '#FFFFFF', weight: on ? 2.5 : 1.5 }); p.setRadius(on ? 9 : hl.length ? 4 : 5);
      if (on) p.bringToFront();
    });
  }
  function aim() {
    var hl = st.highlight ? st.highlight.split(',') : [], at = data.schools.filter(function (s) { return hl.indexOf(s.id) >= 0; }).map(function (s) { return [s.lat, s.lon]; });
    if (at.length) map.fitBounds(L.latLngBounds(at), { paddingTopLeft: [140, 40], paddingBottomRight: [40, Math.min(230, map.getSize().y * 0.4)], maxZoom: 15 }); else map.fitBounds(all);
  }
  function onWheel(e) {                                                    // as in the 3D map: without Ctrl the page scrolls
    e.stopImmediatePropagation(); if (!e.ctrlKey && !e.metaKey) return; e.preventDefault();      // the 3D map behind does not move
    var b = el.getBoundingClientRect(); map.setZoomAround(L.point(e.clientX - b.left, e.clientY - b.top), map.getZoom() - Math.max(-60, Math.min(60, e.deltaY)) / 120, { animate: false });
  }
  var host = el.parentNode; host.addEventListener('wheel', onWheel, { passive: false, capture: true });
  var ro = window.ResizeObserver ? new ResizeObserver(function () { map.invalidateSize(); }) : null; if (ro) ro.observe(el);
  var api = {
    set: function (o) {
      var fk = o.forecast ? o.forecast.run_id : null, hl = o.highlight || '', moved = hl !== st.highlight, re = fk !== st.fkey || o.mode !== st.mode || o.rain !== st.rain || !!o.missing !== st.missing;
      if (fk !== st.fkey) { st.fkey = fk; st.grid = o.forecast ? new Uint16Array(u8(o.forecast.Q100).buffer) : null; st.statuses = o.forecast ? o.forecast.schools : null; }
      st.mode = o.mode; st.rain = o.rain; st.missing = !!o.missing; st.highlight = hl;
      if (re || !api.ready) { paint(); draw(); }
      if (re || moved || !api.ready) mark();
      if (moved || !api.ready) aim();
      api.ready = true;
    },
    zoom: function (f) { map.setZoom(map.getZoom() + (f < 1 ? 1 : -1)); },
    home: function () { map.fitBounds(all); },
    dispose: function () { clearTimeout(slow); if (ro) ro.disconnect(); host.removeEventListener('wheel', onWheel, true); map.remove(); }
  };
  api.set(opt);
  return api;
}
if (typeof module !== 'undefined') module.exports = SaylFlat;
