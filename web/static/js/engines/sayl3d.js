function saylMap(canvas, data, opt) {
  var T = window.THREE, lite = saylSlow(), late = 0, drawnAt = 0;      // lite: simpler drawing for a slow browser
  var reduce = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  var renderer = new T.WebGLRenderer({ canvas: canvas, antialias: !lite, alpha: true });
  renderer.setPixelRatio(lite ? 1 : Math.min(2, window.devicePixelRatio || 1));
  renderer.shadowMap.enabled = !lite;
  renderer.shadowMap.type = T.PCFSoftShadowMap;
  renderer.shadowMap.autoUpdate = false;                  // the shadows change with the cells and pins, not with the camera
  renderer.outputEncoding = T.sRGBEncoding;
  var scene = new T.Scene();
  var camera = new T.PerspectiveCamera(30, 1, 1, 6000);
  scene.add(new T.HemisphereLight(0xffffff, 0xd8dde6, 0.75));
  var sun = new T.DirectionalLight(0xffffff, 0.75);
  sun.position.set(-160, 320, 140);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  var sc = sun.shadow.camera; sc.left = -220; sc.right = 220; sc.top = 220; sc.bottom = -220; sc.near = 10; sc.far = 900;
  sun.shadow.bias = -0.0008;
  scene.add(sun);
  var ground = new T.Mesh(new T.PlaneGeometry(1400, 1400), new T.ShadowMaterial({ opacity: 0.07 }));
  ground.rotation.x = -Math.PI / 2; ground.position.y = -0.01; ground.receiveShadow = true; scene.add(ground);

  function u8(b64) { var s = atob(b64), a = new Uint8Array(s.length); for (var i = 0; i < s.length; i++) a[i] = s.charCodeAt(i); return a; }
  if (data.ia_ratio != null) SaylModel.setRatio(data.ia_ratio);
  var W = data.W, H = data.H, sb = u8(data.S), S16 = new Uint16Array(sb.buffer), CL = u8(data.cls);
  var cells = [];
  for (var i = 0; i < W * H; i++) if (S16[i] !== 65535) cells.push(i);           // 65535: outside the governorate
  var N = cells.length, S = new Float32Array(N), K = new Uint8Array(N), X = new Float32Array(N), Z = new Float32Array(N);
  // 65534: a cell of the governorate without S, and FHI class 0: no FHI. Both are "not enough data", never zero.
  for (var n = 0; n < N; n++) { var id = cells[n]; S[n] = S16[id] === 65534 ? NaN : S16[id]; K[n] = CL[id]; X[n] = (id % W) - W / 2 + 0.5; Z[n] = Math.floor(id / W) - H / 2 + 0.5; }
  var geo = new T.BoxGeometry(0.9, 1, 0.9); geo.translate(0, 0.5, 0);
  var mesh = new T.InstancedMesh(geo, new T.MeshStandardMaterial({ roughness: 0.9, metalness: 0 }), N);
  mesh.castShadow = true; mesh.receiveShadow = true; scene.add(mesh);
  var h = new Float32Array(N), tgt = new Float32Array(N), col = new Float32Array(N * 3), tcol = new Float32Array(N * 3);
  var M = new T.Matrix4(), C = new T.Color();

  var sch = data.schools, NS = sch.length;
  var pinGeo = new T.SphereGeometry(1.5, 16, 12), stemGeo = new T.CylinderGeometry(0.22, 0.22, 1, 6); stemGeo.translate(0, 0.5, 0);
  var pins = new T.InstancedMesh(pinGeo, new T.MeshStandardMaterial({ roughness: 0.4 }), NS);
  var stems = new T.InstancedMesh(stemGeo, new T.MeshStandardMaterial({ color: 0x6b7280, roughness: 0.6 }), NS);
  pins.castShadow = true; scene.add(pins); scene.add(stems);
  var cellOf = {};
  for (n = 0; n < N; n++) cellOf[cells[n]] = n;
  var schCell = sch.map(function (s) { var k = cellOf[s.r * W + s.c]; return k === undefined ? -1 : k; });

  var labels = [];
  (data.labels || []).forEach(function (l) {
    var cv = document.createElement('canvas'), g = cv.getContext('2d'), txt = opt.lang === 'ar' ? l.ar : l.en.replace(/[‘’]/g, '').normalize('NFD').replace(/[\u0300-\u036f]/g, '');
    if (!txt) return;
    var f = '600 44px ' + (opt.lang === 'ar' ? '"IBM Plex Sans Arabic"' : 'Geist, Inter') + ', sans-serif';
    g.font = f; var w = Math.ceil(g.measureText(txt).width) + 40; cv.width = w; cv.height = 76;
    g.font = f; g.textAlign = 'center'; g.textBaseline = 'middle'; g.direction = opt.lang === 'ar' ? 'rtl' : 'ltr';
    g.lineWidth = 10; g.strokeStyle = 'rgba(255,255,255,0.95)'; g.strokeText(txt, w / 2, 38);
    g.fillStyle = '#0B0D12'; g.fillText(txt, w / 2, 38);
    var tex = new T.CanvasTexture(cv); tex.encoding = T.sRGBEncoding; tex.anisotropy = 4;
    var sp = new T.Sprite(new T.SpriteMaterial({ map: tex, depthTest: false, transparent: true }));
    var big = l.en === 'Nablus';
    sp.scale.set(w / 76 * (big ? 13 : 9), big ? 13 : 9, 1);
    sp.position.set(l.c - W / 2, 20, l.r - H / 2); sp.renderOrder = 10; sp.userData.big = big;
    scene.add(sp); labels.push(sp);
  });

  var RN = 1400, rpos = new Float32Array(RN * 6), rv = new Float32Array(RN);
  for (i = 0; i < RN; i++) { var x = (Math.random() - 0.5) * W, z = (Math.random() - 0.5) * H, y = Math.random() * 160; rpos.set([x, y, z, x - 0.6, y + 5, z], i * 6); rv[i] = 2 + Math.random() * 1.5; }
  var rgeo = new T.BufferGeometry(); rgeo.setAttribute('position', new T.BufferAttribute(rpos, 3));
  var rain = new T.LineSegments(rgeo, new T.LineBasicMaterial({ color: 0x1f4bff, transparent: true, opacity: 0.35 }));
  scene.add(rain);

  var st = { rain: 0, mode: 'runoff', highlight: [], focus: null, fly: '', grid: null, statuses: null, fkey: null, missing: false };
  var cam = { theta: -0.5, phi: 0.9, r: 470, tx: 0, tz: 34 }, camT = { theta: -0.5, phi: 0.9, r: 470, tx: 0, tz: 34 };
  var fallEnd = 0;                                         // the rain lines fall for a moment after a change, then stand still
  var dirty = true, anim = true, dragging = false, last = null, loop = null, fingers = {}, pinch = 0, panning = false;

  function lerp3(a, b, t, out, o) { out[o] = a[0] + (b[0] - a[0]) * t; out[o + 1] = a[1] + (b[1] - a[1]) * t; out[o + 2] = a[2] + (b[2] - a[2]) * t; }
  function hex(x) { C.set(x); C.convertSRGBToLinear(); return [C.r, C.g, C.b]; }
  var DRY = hex(0xc4ccd8), W1 = hex(0x9db7ff), W2 = hex(0x1f4bff), W3 = hex(0x0a237f);
  var BOTH = hex(0xb42318), SAND = hex(0xf1e4c8), NODATA = hex(0xb692f6);      // NODATA: "not enough data"
  var HZ = [DRY, hex(0xd3dfec), hex(0xa9c2e0), hex(0xf6d77a), hex(0xf5ab63), hex(0xe5352b)];
  var HH = [0.6, 1, 1.6, 2.6, 4.2, 7];

  function targets() {
    fallEnd = lite ? 0 : performance.now() + 2500;
    var R = st.rain, G = st.grid;
    for (var n = 0; n < N; n++) {
      var gq = G ? G[cells[n]] : 0;
      if (st.mode === 'hazard') { tgt[n] = HH[K[n]] || 0.6; var c = K[n] ? (HZ[K[n]] || DRY) : NODATA; tcol[n * 3] = c[0]; tcol[n * 3 + 1] = c[1]; tcol[n * 3 + 2] = c[2]; continue; }
      // no forecast for tomorrow, no Q in the forecast grid (65535) or no S: not enough data, never zero runoff
      var q = st.missing ? NaN : G ? (gq === 65535 ? NaN : gq / 100) : SaylModel.Q(R, S[n]);
      if (isNaN(q) || (st.mode === 'both' && !K[n])) { tgt[n] = 0.6; tcol[n * 3] = NODATA[0]; tcol[n * 3 + 1] = NODATA[1]; tcol[n * 3 + 2] = NODATA[2]; continue; }
      tgt[n] = 0.6 + Math.min(q, 45) * 0.8;                   // drawn height only, up to where the colours end; the numbers are not cut
      if (st.mode === 'both') {                     // computed runoff (Q > 0) where FHI is High or Very high
        var hiK = K[n] >= 4, cb = q > 0 && hiK ? BOTH : q > 0 ? W1 : hiK ? SAND : DRY;
        tcol[n * 3] = cb[0]; tcol[n * 3 + 1] = cb[1]; tcol[n * 3 + 2] = cb[2]; continue;
      }
      if (q <= 0) { tcol[n * 3] = DRY[0]; tcol[n * 3 + 1] = DRY[1]; tcol[n * 3 + 2] = DRY[2]; }
      else { var t = Math.min(q / 45, 1); if (t < 0.4) lerp3(W1, W2, t / 0.4, tcol, n * 3); else lerp3(W2, W3, (t - 0.4) / 0.6, tcol, n * 3); }
    }
    anim = true; dirty = true;
  }
  function status(s) { if (st.missing) return -1; var k = st.statuses ? (st.statuses[s.id] || {}).status : SaylModel.status(st.rain, s); var c = SaylModel.code[k]; return c == null ? -1 : c; }
  function placePins() {
    var hl = st.highlight, any = hl.length > 0;
    for (var k = 0; k < NS; k++) {
      var s = sch[k], cn = schCell[k], base = cn >= 0 ? h[cn] : 0.6, on = any && hl.indexOf(s.id) >= 0;
      var top = base + (on ? 14 : 7), sc = on ? 2 : (any ? 0.75 : 1);
      M.makeScale(sc, sc, sc); M.setPosition(s.c - W / 2 + 0.5, top, s.r - H / 2 + 0.5); pins.setMatrixAt(k, M);
      M.makeScale(on ? 1.6 : 1, top - base, on ? 1.6 : 1); M.setPosition(s.c - W / 2 + 0.5, base, s.r - H / 2 + 0.5); stems.setMatrixAt(k, M);
      var c;
      if (any && !on) c = 0xffffff;
      else if (st.mode === 'hazard') c = 0x0b0d12;
      else if (st.mode === 'both') { var sb = status(s); c = sb < 0 || !(s.k >= 1) ? 0x7f56d9 : (sb === 2 && s.k >= 4 ? 0xb42318 : 0x0b0d12); }
      else { var sc = status(s); c = sc < 0 ? 0x7f56d9 : [0x0b0d12, 0xef8a3b, 0xe5352b][sc]; }
      C.set(c); pins.setColorAt(k, C);
    }
    pins.instanceMatrix.needsUpdate = true; stems.instanceMatrix.needsUpdate = true; if (pins.instanceColor) pins.instanceColor.needsUpdate = true;
    renderer.shadowMap.needsUpdate = true;
  }
  function stepCells(jump) {
    var moving = false;
    for (var n = 0; n < N; n++) {
      var d = tgt[n] - h[n];
      if (jump || Math.abs(d) < 0.02) h[n] = tgt[n]; else { h[n] += d * 0.12; moving = true; }
      for (var j = 0; j < 3; j++) { var e = tcol[n * 3 + j] - col[n * 3 + j]; col[n * 3 + j] = jump || Math.abs(e) < 0.004 ? tcol[n * 3 + j] : col[n * 3 + j] + e * 0.15; if (!jump && Math.abs(e) >= 0.004) moving = true; }
      M.makeScale(1, h[n], 1); M.setPosition(X[n], 0, Z[n]); mesh.setMatrixAt(n, M);
      C.setRGB(col[n * 3], col[n * 3 + 1], col[n * 3 + 2]); mesh.setColorAt(n, C);
    }
    mesh.instanceMatrix.needsUpdate = true; mesh.instanceColor.needsUpdate = true;
    placePins();
    return moving;
  }
  function placeCam() {
    var k = dragging ? 1 : lite ? 0.3 : 0.08;
    ['theta', 'phi', 'r', 'tx', 'tz'].forEach(function (p) { cam[p] += (camT[p] - cam[p]) * k; });
    if (opt.onTurn) opt.onTurn(cam.theta);
    var sp = Math.sin(cam.phi);
    camera.position.set(cam.tx + cam.r * sp * Math.sin(cam.theta), cam.r * Math.cos(cam.phi), cam.tz + cam.r * sp * Math.cos(cam.theta));
    camera.lookAt(cam.tx, 0, cam.tz);
    labels.forEach(function (l) { var d = Math.max(0.45, camera.position.distanceTo(l.position) / 430); var b = l.userData.big ? 13 : 9; l.scale.set(l.scale.x / l.scale.y * b * d, b * d, 1); });
  }
  function camMoving() { return Math.abs(camT.theta - cam.theta) + Math.abs(camT.phi - cam.phi) + Math.abs(camT.r - cam.r) / 100 + Math.abs(camT.tx - cam.tx) / 100 + Math.abs(camT.tz - cam.tz) / 100 > 0.0005; }
  function tick() {
    if (anim) anim = stepCells(reduce || lite);
    var rainOn = (st.mode === 'runoff' || st.mode === 'both') && st.rain > 0 && !st.missing && !reduce;
    if (rain.visible !== rainOn) { rain.visible = rainOn; dirty = true; }
    if (rainOn && performance.now() < fallEnd) {
      var live = Math.round(RN * Math.min(1, st.rain / 60)), p = rpos;
      for (var i = 0; i < RN; i++) { var o = i * 6; p[o + 1] -= rv[i] * 1.6; p[o + 4] -= rv[i] * 1.6; if (p[o + 1] < 0) { p[o + 1] += 160; p[o + 4] += 160; } }
      rgeo.setDrawRange(0, live * 2); rgeo.attributes.position.needsUpdate = true; dirty = true;
    }
    if (camMoving() || anim) dirty = true;
    if (!dirty) { drawnAt = 0; return; }                  // nothing changed: nothing is drawn
    placeCam(); renderer.render(scene, camera); dirty = false;
    var now = performance.now(); late = drawnAt && now - drawnAt > 60 ? late + 1 : 0; drawnAt = now;
    if (late >= 12 && !lite) simpler();
  }
  function simpler() { lite = true; fallEnd = 0; renderer.setPixelRatio(1); sun.castShadow = false; resize(); }      // twelve slow frames in a row
  var downAt = null, ray = new T.Raycaster(), ndc = new T.Vector2();
  function pick(e) {
    if (!opt.onPick) return;
    var b = canvas.getBoundingClientRect(); ndc.set((e.clientX - b.left) / b.width * 2 - 1, -(e.clientY - b.top) / b.height * 2 + 1);
    ray.setFromCamera(ndc, camera); var hit = ray.intersectObject(pins, false)[0];
    if (!hit || hit.instanceId == null) { opt.onPick(null); return; }
    var s = sch[hit.instanceId]; opt.onPick({ id: s.id, ar: s.ar, en: s.en, ia: s.ia, k: s.k, fhi: s.fhi, s: s.s, cov: s.cov, status: status(s), x: e.clientX - b.left, y: e.clientY - b.top });
  }
  // One finger or the left button turns the tilted map and moves the north-up map; the right button, Shift or two fingers move both.
  function pan(dx, dy) {
    var u = 2 * cam.r * Math.tan(camera.fov * Math.PI / 360) / Math.max(1, canvas.clientHeight), v = u / Math.max(0.35, Math.cos(cam.phi)), s = Math.sin(cam.theta), c = Math.cos(cam.theta);
    camT.tx = Math.max(-W / 2, Math.min(W / 2, camT.tx - dx * u * c - dy * v * s)); camT.tz = Math.max(-H / 2, Math.min(H / 2, camT.tz + dx * u * s - dy * v * c));
  }
  function zoomBy(f) { camT.r = Math.max(60, Math.min(900, camT.r * f)); dirty = true; if (loop) loop.wake(); }
  function centre() { var n = 0, x = 0, y = 0; for (var k in fingers) { x += fingers[k][0]; y += fingers[k][1]; n++; } return [x / n, y / n]; }
  function spread() { var p = Object.keys(fingers).map(function (k) { return fingers[k]; }); return p.length === 2 ? Math.hypot(p[0][0] - p[1][0], p[0][1] - p[1][1]) : 0; }
  function onWheel(e) { if (!e.ctrlKey && !e.metaKey) return; e.preventDefault(); zoomBy(Math.exp(Math.max(-60, Math.min(60, e.deltaMode ? e.deltaY * 20 : e.deltaY)) * 0.0035)); }   // without Ctrl the page scrolls
  function onMenu(e) { e.preventDefault(); }
  function onDown(e) {
    fingers[e.pointerId] = [e.clientX, e.clientY]; pinch = spread();
    panning = pinch > 0 || e.button === 2 || e.shiftKey || st.view === 'top'; downAt = pinch || e.button ? null : [e.clientX, e.clientY];
    dragging = true; last = centre(); try { canvas.setPointerCapture(e.pointerId); } catch (x) {}
  }
  function onMove(e) {
    if (!dragging || !fingers[e.pointerId]) return;
    fingers[e.pointerId] = [e.clientX, e.clientY];
    var at = centre(), d = spread();
    if (pinch && d) { zoomBy(pinch / d); pinch = d; }
    if (panning) pan(at[0] - last[0], at[1] - last[1]);
    else { camT.theta -= (at[0] - last[0]) * 0.006; camT.phi = Math.max(0.12, Math.min(1.35, camT.phi - (at[1] - last[1]) * 0.005)); }
    last = at; dirty = true; if (opt.onPick && downAt && Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) > 6) opt.onPick(null);
  }
  function onUp(e) { delete fingers[e.pointerId]; pinch = 0; dragging = Object.keys(fingers).length > 0; if (dragging) { last = centre(); return; } if (downAt && e && e.clientX != null && Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) < 6) pick(e); downAt = null; }
  canvas.addEventListener('pointerdown', onDown); canvas.addEventListener('pointermove', onMove);
  canvas.addEventListener('pointerup', onUp); canvas.addEventListener('pointercancel', onUp);
  (canvas.parentNode || canvas).addEventListener('wheel', onWheel, { passive: false });       // also over the legend
  canvas.addEventListener('contextmenu', onMenu);                                            // the right button moves the map
  function resize() { var w = canvas.clientWidth, hh = canvas.clientHeight; if (!w || !hh) return; renderer.setSize(w, hh, false); camera.aspect = w / hh; camera.updateProjectionMatrix(); dirty = true; }
  var ro = window.ResizeObserver ? new ResizeObserver(resize) : null; if (ro) ro.observe(canvas); resize();

  function north() { return 2 * Math.PI * Math.round(camT.theta / (2 * Math.PI)); }                       // the nearest full turn: north is up
  function whole() {                                                                                      // the governorate fits a narrow map too
    var k = 2 * Math.tan(camera.fov * Math.PI / 360), a = camera.aspect || 1, top = st.view === 'top';
    camT.tx = 0; camT.tz = top ? 0 : 34; camT.r = top ? Math.max((H + 16) / k, (W + 16) / (k * a)) : 470 * Math.max(1, 1.75 / a); camT.phi = top ? 0.03 : 0.9;
  }
  function aim() {                                                                                        // the schools of the answer, or the whole governorate
    var hl = st.highlight, xs = 0, zs = 0, m = 0; sch.forEach(function (s) { if (hl.indexOf(s.id) >= 0) { xs += s.c - W / 2; zs += s.r - H / 2; m++; } });
    if (!m) { whole(); return; }
    camT.tx = xs / m; camT.tz = zs / m; camT.r = 210; camT.phi = st.view === 'top' ? 0.03 : 0.8;
  }
  var api = {
    set: function (o) {
      var re = false;
      if (loop && o.paused !== undefined) loop.pause(o.paused);
      if (o.forecast !== undefined) { var fk = o.forecast ? o.forecast.run_id : null; if (fk !== st.fkey) { st.fkey = fk; st.grid = o.forecast ? new Uint16Array(u8(o.forecast.Q100).buffer) : null; st.statuses = o.forecast ? o.forecast.schools : null; if (o.forecast) st.rain = o.forecast.rain_max || 0; re = true; } }
      if (o.missing !== undefined && !!o.missing !== st.missing) { st.missing = !!o.missing; re = true; }
      if (o.rain !== undefined && o.rain !== null && !st.grid && o.rain !== st.rain) { st.rain = o.rain; re = true; }
      if (o.mode && o.mode !== st.mode) { st.mode = o.mode; re = true; }
      if (o.highlight !== undefined) {
        var hl = (o.highlight || '').split(',').filter(Boolean);
        if (hl.join() !== st.highlight.join()) {
          st.highlight = hl; re = true;
          aim();
        }
      }
      var vw = o.view; if (vw && vw === st.view) vw = null; if (vw) st.view = vw;
      if (vw === 'top') { camT.theta = north(); aim(); } else if (vw === 'tilt') { camT.theta = -0.5; aim(); } else if (vw === 'north') { camT.phi = 0.06; camT.theta = 0; camT.r = 400; camT.tx = 0; camT.tz = 0; if (o.jump) { cam.phi = camT.phi; cam.theta = 0; cam.r = camT.r; cam.tx = 0; cam.tz = 0; } }
      if (o.fly !== undefined && o.fly !== st.fly) { st.fly = o.fly; var L = (data.labels || []).filter(function (l) { return l.en === o.fly; })[0]; if (L) { camT.tx = L.c - W / 2; camT.tz = L.r - H / 2; camT.r = 190; if (st.view !== 'top') camT.phi = 0.78; } else if (!o.fly) whole(); }
      if (re) targets();
      dirty = true;
    },
    setPick: function (f) { opt.onPick = f; },
    zoom: zoomBy,
    north: function () { camT.theta = north(); dirty = true; loop.wake(); },
    home: function () { camT.theta = st.view === 'top' ? north() : -0.5; whole(); dirty = true; loop.wake(); },
    dispose: function () { loop.dispose(); if (ro) ro.disconnect(); renderer.dispose(); renderer.forceContextLoss(); }
  };
  api.set(opt);
  targets();
  stepCells(true); anim = false;
  tick();
  loop = saylLoop(canvas, tick);
  loop.pause(opt.paused);
  return api;
}
