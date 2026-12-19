/* Sayl: the soil panel. The same rain falls on three kinds of ground at once (example values, not Nablus data):
   soil holds most of it, rock less, roofs and roads almost nothing. Runoff uses SaylModel.Q (src/runoff.py).
   opt: names[3], rtl, onChange(values), onStop(). API: set({raining}), reset(), dispose(). */
function saylSoak(cv, opt) {
  var g = cv.getContext('2d'), dpr = Math.min(2, window.devicePixelRatio || 1), W = 0, H = 0, raf = 0, t = 0;
  var reduce = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  var names = opt.names || ['Soil and fields', 'Rocky hillside', 'Roofs and roads'], rtl = !!opt.rtl;
  var G = [
    { name: names[0], S: 169.3, top: '#7BA05B', body: '#E7D3B3', dot: '#C9A97A', P: 0 },
    { name: names[1], S: 44.8, top: '#A3AAB5', body: '#CDD2DA', dot: '#A9B0BA', P: 0 },
    { name: names[2], S: 5.2, top: '#3A4150', body: '#4B5263', dot: '#5E6677', P: 0 }
  ];
  var MAX = 120, raining = false, drops = [], spl = [], flows = [], lastEmit = 0;
  var Q = SaylModel.Q;                       // same equation as src/runoff.py (engines/model.js)
  function values() { return G.map(function (b) { return { P: b.P, Q: Q(b.P, b.S), ia: SaylModel.ratio() * b.S }; }); }
  function blocks() {
    var gap = 36, bw = (W - gap * 4) / 3, y = H - 170;
    return G.map(function (b, i) { var k = rtl ? 2 - i : i; return { x: gap + k * (bw + gap), y: y, w: bw, h: 130 }; });
  }
  function clouds(B) { return B.map(function (b) { var w = Math.min(170, b.w * 0.62), h = w * 0.41; return { x: b.x + b.w / 2 - w / 2, y: 56, w: w, h: h }; }); }
  function resize() { W = cv.clientWidth; H = cv.clientHeight; if (!W || !H) return; cv.width = W * dpr; cv.height = H * dpr; g.setTransform(dpr, 0, 0, dpr, 0, 0); }
  function drawCloud(c) {
    var x = c.x, y = c.y, w = c.w, h = c.h;
    g.save(); g.shadowColor = 'rgba(16,24,40,0.12)'; g.shadowBlur = 18; g.shadowOffsetY = 8;
    g.fillStyle = raining ? '#8FA2C7' : '#C9D4EA';
    g.beginPath(); g.arc(x + w * 0.28, y + h * 0.6, h * 0.42, 0, 6.283); g.arc(x + w * 0.5, y + h * 0.42, h * 0.52, 0, 6.283); g.arc(x + w * 0.74, y + h * 0.6, h * 0.4, 0, 6.283); g.rect(x + w * 0.28, y + h * 0.55, w * 0.46, h * 0.45); g.fill(); g.restore();
    g.fillStyle = 'rgba(255,255,255,0.45)'; g.beginPath(); g.arc(x + w * 0.45, y + h * 0.32, h * 0.22, 0, 6.283); g.fill();
  }
  function frame(now) {
    raf = requestAnimationFrame(frame); t++;
    g.clearRect(0, 0, W, H);
    var B = blocks(), C = clouds(B);
    if (raining) {
      G.forEach(function (b) { b.P = Math.min(MAX, b.P + 0.32); });
      if (opt.onChange && now - lastEmit > 120) { lastEmit = now; opt.onChange(values()); }
      if (G[0].P >= MAX) { raining = false; if (opt.onChange) opt.onChange(values()); if (opt.onStop) opt.onStop(); }
      if (!reduce) C.forEach(function (c) { for (var k = 0; k < 2; k++) drops.push({ x: c.x + c.w * 0.2 + Math.random() * c.w * 0.6, y: c.y + c.h, vy: 7 + Math.random() * 3 }); });
    }
    g.strokeStyle = 'rgba(31,75,255,0.45)'; g.lineWidth = 1.4; g.lineCap = 'round'; g.beginPath();
    for (var i = drops.length - 1; i >= 0; i--) {
      var d = drops[i]; d.y += d.vy; var hitB = null;
      for (var j = 0; j < 3; j++) if (d.x >= B[j].x && d.x <= B[j].x + B[j].w && d.y >= B[j].y - surf(j)) hitB = j;
      if (hitB !== null || d.y > H) { if (hitB !== null && Math.random() < 0.5) spl.push({ x: d.x, y: B[hitB].y - surf(hitB), vx: (Math.random() - 0.5) * 2, vy: -1.5 - Math.random() * 1.5, l: 14 }); drops.splice(i, 1); continue; }
      g.moveTo(d.x, d.y); g.lineTo(d.x - 0.6, d.y - 12);
    }
    g.stroke();
    for (j = 0; j < 3; j++) drawBlock(j, B[j]);
    g.fillStyle = 'rgba(31,75,255,0.6)';
    for (i = spl.length - 1; i >= 0; i--) { var p = spl[i]; p.vy += 0.25; p.x += p.vx; p.y += p.vy; if (--p.l <= 0) { spl.splice(i, 1); continue; } g.beginPath(); g.arc(p.x, p.y, 1.3, 0, 6.283); g.fill(); }
    for (i = flows.length - 1; i >= 0; i--) { var f = flows[i]; f.vy += 0.3; f.y += f.vy; f.x += f.vx; if (f.y > H) { flows.splice(i, 1); continue; } g.beginPath(); g.arc(f.x, f.y, 2, 0, 6.283); g.fill(); }
    C.forEach(drawCloud);
  }
  function surf(j) { var q = Q(G[j].P, G[j].S); return q > 0 ? Math.min(12, 2 + q / 3) : 0; }
  function drawBlock(j, b) {
    var gr = G[j], q = Q(gr.P, gr.S), held = gr.P - q, cap = 110;
    g.save(); g.beginPath(); g.roundRect ? g.roundRect(b.x, b.y, b.w, b.h, 10) : g.rect(b.x, b.y, b.w, b.h); g.clip();
    g.fillStyle = gr.body; g.fillRect(b.x, b.y, b.w, b.h);
    g.fillStyle = gr.dot;
    for (var yy = b.y + 14; yy < b.y + b.h; yy += 14) for (var xx = b.x + 8 + ((yy / 14) % 2) * 7; xx < b.x + b.w; xx += 14) { g.beginPath(); g.arc(xx, yy, j === 1 ? 2.6 : 1.6, 0, 6.283); g.fill(); }
    var fill = Math.min(1, held / cap), fh = (b.h - 10) * fill;
    if (fh > 0) { g.fillStyle = 'rgba(31,75,255,0.32)'; g.beginPath(); g.moveTo(b.x, b.y + 10); for (var x = 0; x <= b.w; x += 8) g.lineTo(b.x + x, b.y + 10 + fh + Math.sin(t * 0.05 + x * 0.05) * 2); g.lineTo(b.x + b.w, b.y + 10); g.fill(); }
    g.fillStyle = gr.top; g.fillRect(b.x, b.y, b.w, 10);
    if (j === 2) { g.fillStyle = '#F5C84C'; for (x = b.x + 12; x < b.x + b.w - 10; x += 34) g.fillRect(x, b.y + 4, 18, 2); }
    g.restore();
    var s = surf(j), out = rtl ? -1 : 1, edge = rtl ? b.x - 2 : b.x + b.w + 2;
    if (s > 0) {
      g.fillStyle = '#1F4BFF'; g.beginPath(); g.moveTo(b.x, b.y);
      for (x = 0; x <= b.w; x += 6) g.lineTo(b.x + x, b.y - s + Math.sin(t * 0.12 - x * 0.08) * 1.5);
      g.lineTo(b.x + b.w, b.y + 2); g.lineTo(b.x, b.y + 2); g.closePath(); g.fill();
      g.strokeStyle = 'rgba(255,255,255,0.7)'; g.lineWidth = 1.2; g.beginPath();
      for (x = ((t * 3) % 30); x < b.w; x += 30) { var xs = rtl ? b.x + b.w - x : b.x + x; g.moveTo(xs, b.y - s * 0.5); g.lineTo(xs + 10 * out, b.y - s * 0.5); } g.stroke();
      if (!reduce && Math.random() < Math.min(0.9, q / 10)) flows.push({ x: edge, y: b.y, vx: out * (0.8 + Math.random()), vy: 0 });
    }
    g.fillStyle = '#0B0D12'; g.font = '600 16px "IBM Plex Sans Arabic", Geist, sans-serif';
    g.direction = rtl ? 'rtl' : 'ltr'; g.textAlign = rtl ? 'right' : 'left';
    g.fillText(gr.name, rtl ? b.x + b.w : b.x, b.y + b.h + 26);
  }
  var ro = window.ResizeObserver ? new ResizeObserver(resize) : null; if (ro) ro.observe(cv); resize();
  raf = requestAnimationFrame(frame);
  return {
    set: function (o) { if (o && 'raining' in o) { raining = !!o.raining && G[0].P < MAX; } },
    reset: function () { raining = false; drops = []; flows = []; G.forEach(function (b) { b.P = 0; }); if (opt.onChange) opt.onChange(values()); },
    dispose: function () { cancelAnimationFrame(raf); if (ro) ro.disconnect(); }
  };
}
