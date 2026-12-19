function saylSoak(cv, opt) {
  var g = cv.getContext('2d'), dpr = Math.min(2, window.devicePixelRatio || 1), W = 0, H = 0, raf = 0, t = 0;
  var reduce = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  var G = [
    { name: opt.names ? opt.names[0] : 'Soil and fields', S: 169.3, top: '#7BA05B', body: '#E7D3B3', dot: '#C9A97A', P: 0 },
    { name: opt.names ? opt.names[1] : 'Rocky hillside', S: 44.8, top: '#A3AAB5', body: '#CDD2DA', dot: '#A9B0BA', P: 0 },
    { name: opt.names ? opt.names[2] : 'Roofs and roads', S: 5.2, top: '#3A4150', body: '#4B5263', dot: '#5E6677', P: 0 }
  ];
  var cloud = { x: 0, y: 70, w: 170, h: 70, drag: false, dx: 0 }, drops = [], spl = [], flows = [], lastEmit = 0, started = false;
  var Q = SaylModel.Q;                       // same equation as src/runoff.py (engines/model.js)
  function blocks() { var gap = 36, bw = (W - gap * 4) / 3, y = H - 170; return G.map(function (b, i) { return { x: gap + i * (bw + gap), y: y, w: bw, h: 130 }; }); }
  function resize() { W = cv.clientWidth; H = cv.clientHeight; if (!W || !H) return; cv.width = W * dpr; cv.height = H * dpr; g.setTransform(dpr, 0, 0, dpr, 0, 0); if (!started) { var B = blocks(); cloud.x = B[0].x + B[0].w / 2 - cloud.w / 2; started = true; } }
  function under() { var cx = cloud.x + cloud.w / 2, B = blocks(); for (var i = 0; i < 3; i++) if (cx >= B[i].x - 10 && cx <= B[i].x + B[i].w + 10) return i; return -1; }
  function drawCloud(raining) {
    var x = cloud.x, y = cloud.y, w = cloud.w, h = cloud.h;
    g.save(); g.shadowColor = 'rgba(16,24,40,0.12)'; g.shadowBlur = 18; g.shadowOffsetY = 8;
    g.fillStyle = raining ? '#8FA2C7' : '#C9D4EA';
    g.beginPath(); g.arc(x + w * 0.28, y + h * 0.6, h * 0.42, 0, 6.283); g.arc(x + w * 0.5, y + h * 0.42, h * 0.52, 0, 6.283); g.arc(x + w * 0.74, y + h * 0.6, h * 0.4, 0, 6.283); g.rect(x + w * 0.28, y + h * 0.55, w * 0.46, h * 0.45); g.fill(); g.restore();
    g.fillStyle = 'rgba(255,255,255,0.45)'; g.beginPath(); g.arc(x + w * 0.45, y + h * 0.32, h * 0.22, 0, 6.283); g.fill();
    g.fillStyle = '#0B0D12'; g.font = '500 12px Geist, Inter, sans-serif'; g.textAlign = 'center';
    g.fillText(opt.dragLabel || 'drag me', x + w / 2, y + h + 22);
  }
  function frame(now) {
    raf = requestAnimationFrame(frame); t++;
    g.clearRect(0, 0, W, H);
    var B = blocks(), u = under(), raining = u >= 0;
    if (raining) { G[u].P = Math.min(120, G[u].P + 0.32); if (opt.onChange && now - lastEmit > 120) { lastEmit = now; opt.onChange(G.map(function (b) { return { P: b.P, Q: Q(b.P, b.S), ia: SaylModel.ratio() * b.S }; })); } }
    if (raining && !reduce) for (var k = 0; k < 4; k++) drops.push({ x: cloud.x + 30 + Math.random() * (cloud.w - 60), y: cloud.y + cloud.h, vy: 7 + Math.random() * 3 });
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
    drawCloud(raining);
  }
  function surf(j) { var q = Q(G[j].P, G[j].S); return q > 0 ? Math.min(12, 2 + q / 3) : 0; }
  function drawBlock(j, b) {
    var gr = G[j], q = Q(gr.P, gr.S), soaked = gr.P - q, cap = 110;
    g.save(); g.beginPath(); g.roundRect ? g.roundRect(b.x, b.y, b.w, b.h, 10) : g.rect(b.x, b.y, b.w, b.h); g.clip();
    g.fillStyle = gr.body; g.fillRect(b.x, b.y, b.w, b.h);
    g.fillStyle = gr.dot;
    for (var yy = b.y + 14; yy < b.y + b.h; yy += 14) for (var xx = b.x + 8 + ((yy / 14) % 2) * 7; xx < b.x + b.w; xx += 14) { g.beginPath(); g.arc(xx, yy, j === 1 ? 2.6 : 1.6, 0, 6.283); g.fill(); }
    var fill = Math.min(1, soaked / cap), fh = (b.h - 10) * fill;
    if (fh > 0) { g.fillStyle = 'rgba(31,75,255,0.32)'; g.beginPath(); g.moveTo(b.x, b.y + 10); for (var x = 0; x <= b.w; x += 8) g.lineTo(b.x + x, b.y + 10 + fh + Math.sin(t * 0.05 + x * 0.05) * 2); g.lineTo(b.x + b.w, b.y + 10); g.fill(); }
    g.fillStyle = gr.top; g.fillRect(b.x, b.y, b.w, 10);
    if (j === 2) { g.fillStyle = '#F5C84C'; for (x = b.x + 12; x < b.x + b.w - 10; x += 34) g.fillRect(x, b.y + 4, 18, 2); }
    g.restore();
    var s = surf(j);
    if (s > 0) {
      g.fillStyle = '#1F4BFF'; g.beginPath(); g.moveTo(b.x, b.y);
      for (x = 0; x <= b.w; x += 6) g.lineTo(b.x + x, b.y - s + Math.sin(t * 0.12 - x * 0.08) * 1.5);
      g.lineTo(b.x + b.w + 4, b.y + 2); g.closePath(); g.fill();
      g.strokeStyle = 'rgba(255,255,255,0.7)'; g.lineWidth = 1.2; g.beginPath();
      for (x = ((t * 3) % 30); x < b.w; x += 30) { g.moveTo(b.x + x, b.y - s * 0.5); g.lineTo(b.x + x + 10, b.y - s * 0.5); } g.stroke();
      if (!reduce && Math.random() < Math.min(0.9, q / 10)) flows.push({ x: b.x + b.w + 2, y: b.y, vx: 0.8 + Math.random(), vy: 0 });
    }
    g.fillStyle = '#0B0D12'; g.font = '600 14px Geist, Inter, sans-serif'; g.textAlign = 'left'; g.fillText(gr.name, b.x, b.y + b.h + 24);
  }
  function pos(e) { var r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }
  function down(e) { var p = pos(e); if (p[0] > cloud.x - 10 && p[0] < cloud.x + cloud.w + 10 && p[1] > cloud.y - 10 && p[1] < cloud.y + cloud.h + 30) { cloud.drag = true; cloud.dx = p[0] - cloud.x; try { cv.setPointerCapture(e.pointerId); } catch (x) {} cv.style.cursor = 'grabbing'; } }
  function move(e) { var p = pos(e); if (cloud.drag) cloud.x = Math.max(0, Math.min(W - cloud.w, p[0] - cloud.dx)); else cv.style.cursor = (p[0] > cloud.x && p[0] < cloud.x + cloud.w && p[1] > cloud.y && p[1] < cloud.y + cloud.h + 30) ? 'grab' : 'default'; }
  function up() { cloud.drag = false; cv.style.cursor = 'grab'; }
  cv.addEventListener('pointerdown', down); cv.addEventListener('pointermove', move); cv.addEventListener('pointerup', up); cv.addEventListener('pointercancel', up);
  var ro = window.ResizeObserver ? new ResizeObserver(resize) : null; if (ro) ro.observe(cv); resize();
  raf = requestAnimationFrame(frame);
  return {
    moveTo: function (i) { var B = blocks(); cloud.x = B[i].x + B[i].w / 2 - cloud.w / 2; },
    reset: function () { G.forEach(function (b) { b.P = 0; }); if (opt.onChange) opt.onChange(G.map(function (b) { return { P: 0, Q: 0, ia: SaylModel.ratio() * b.S }; })); },
    dispose: function () { cancelAnimationFrame(raf); if (ro) ro.disconnect(); }
  };
}
