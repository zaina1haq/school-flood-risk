function saylRain(cv, opt) {
  var g = cv.getContext('2d'), dpr = Math.min(2, window.devicePixelRatio || 1), W = 0, H = 0;
  var reduce = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  var drops = [], spl = [], cols = 0, step = 6, wh, wv, level = 34, rects = [], loop = null, t = 0, mouse = null, wind = 1.1;
  var st = { intensity: opt.intensity == null ? 0.6 : opt.intensity, level: opt.level == null ? null : opt.level };
  function resize() {
    W = cv.clientWidth; H = cv.clientHeight; if (!W || !H) return;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); g.setTransform(dpr, 0, 0, dpr, 0, 0);
    cols = Math.ceil(W / step) + 2; wh = new Float32Array(cols); wv = new Float32Array(cols); measure();
  }
  function measure() { rects = opt.rects ? opt.rects() : []; }
  function maxLevel() { return Math.min(H * 0.2, 150); }
  function spawn() {
    var x = Math.random() * (W + 200) - 100;
    drops.push({ x: x, y: -30 - Math.random() * 60, vx: wind + Math.random() * 0.4, vy: 13 + Math.random() * 6, l: 12 + Math.random() * 12 });
  }
  function splash(x, y, n, s) {
    for (var i = 0; i < n; i++) spl.push({ x: x, y: y, vx: (Math.random() - 0.5) * 3.2 * s, vy: -(1.5 + Math.random() * 2.8) * s, life: 18 + Math.random() * 14, r: 0.9 + Math.random() * 1.1 });
  }
  function surf(x) { var i = Math.max(0, Math.min(cols - 1, Math.round(x / step))); return H - level - wh[i]; }
  function frame() {
    t++;
    if (t % 30 === 0) measure();
    var I = st.intensity, want = Math.round(I * 7);
    for (var k = 0; k < want; k++) if (Math.random() < 0.9) spawn();
    var target = st.level == null ? 34 + (maxLevel() - 34) * I : maxLevel() * st.level;
    level += (target - level) * (st.level == null ? 0.004 : 0.03);
    var amp = Math.min(1, level / 30);
    g.clearRect(0, 0, W, H);
    g.strokeStyle = 'rgba(31,75,255,0.32)'; g.lineWidth = 1.2; g.lineCap = 'round'; g.beginPath();
    for (var i = drops.length - 1; i >= 0; i--) {
      var d = drops[i], ny = d.y + d.vy, nx = d.x + d.vx, hit = false;
      for (var r = 0; r < rects.length; r++) {
        var R = rects[r];
        if (d.y <= R.y && ny >= R.y && nx >= R.x && nx <= R.x + R.w) { splash(nx, R.y, 3, 0.8); hit = true; break; }
      }
      if (!hit) { var sy = surf(nx); if (ny >= sy) { splash(nx, sy, 3, 1); var c = Math.round(nx / step); if (c >= 0 && c < cols) wv[c] += 2.2; hit = true; } }
      if (hit || nx > W + 120) { drops.splice(i, 1); continue; }
      d.x = nx; d.y = ny;
      var k2 = d.l / d.vy; g.moveTo(d.x, d.y); g.lineTo(d.x - d.vx * k2, d.y - d.l);
    }
    g.stroke();
    g.fillStyle = 'rgba(31,75,255,0.5)';
    for (i = spl.length - 1; i >= 0; i--) {
      var p = spl[i]; p.vy += 0.28; p.x += p.vx; p.y += p.vy; p.life--;
      if (p.life <= 0) { spl.splice(i, 1); continue; }
      g.beginPath(); g.arc(p.x, p.y, p.r, 0, 6.283); g.fill();
    }
    if (mouse && mouse.y > H - level - 60) {
      var mc = Math.round(mouse.x / step);
      for (var m = -3; m <= 3; m++) { var q = mc + m; if (q >= 0 && q < cols) wv[q] += (mouse.vy * 0.06 + mouse.vx * 0.02 * Math.sign(m || 1)) * (1 - Math.abs(m) / 4); }
      mouse.vx *= 0.5; mouse.vy *= 0.5;
    }
    for (i = 0; i < cols; i++) { wv[i] += -0.012 * wh[i] - 0.018 * wv[i]; wh[i] += wv[i]; }
    for (var pass = 0; pass < 4; pass++) {
      for (i = 0; i < cols; i++) {
        if (i > 0) { var dl = 0.06 * (wh[i] - wh[i - 1]); wv[i - 1] += dl; }
        if (i < cols - 1) { var dr = 0.06 * (wh[i] - wh[i + 1]); wv[i + 1] += dr; }
      }
    }
    if (level > 1) { drawWater(0.4, 16, 0.8, '#9DB7FF', amp); drawWater(1, 0, 1, '#1F4BFF', amp); }
    if (!want && level <= 1 && target < 1 && !drops.length && !spl.length) return false;      // no rain and no water: nothing to draw
  }
  function drawWater(alpha, off, ampW, colr, amp) {
    g.globalAlpha = alpha; if (off) g.fillStyle = colr; else { var gr = g.createLinearGradient(0, H - level - 20, 0, H); gr.addColorStop(0, '#3A63FF'); gr.addColorStop(1, '#1638C8'); g.fillStyle = gr; } g.beginPath(); g.moveTo(0, H);
    for (var i = 0; i < cols; i++) {
      var x = i * step, y = H - level - off * amp - wh[i] * ampW + (Math.sin(t * 0.025 + i * 0.09 + off) * (off ? 7 : 4) + Math.sin(t * 0.041 - i * 0.23) * 2) * amp;
      g.lineTo(x, y);
    }
    g.lineTo(W, H); g.closePath(); g.fill(); g.globalAlpha = 1;
    if (!off) {
      g.strokeStyle = 'rgba(255,255,255,0.55)'; g.lineWidth = 1.5; g.beginPath();
      for (i = 0; i < cols; i++) { var yy = H - level - wh[i] + (Math.sin(t * 0.025 + i * 0.09) * 4 + Math.sin(t * 0.041 - i * 0.23) * 2) * amp; if (i) g.lineTo(i * step, yy); else g.moveTo(0, yy); }
      g.stroke();
    }
  }
  function staticDraw() {
    g.clearRect(0, 0, W, H); level = st.level == null ? 34 + (maxLevel() - 34) * st.intensity : maxLevel() * st.level;
    g.fillStyle = '#1F4BFF'; g.globalAlpha = 0.92; g.fillRect(0, H - level, W, level); g.globalAlpha = 1;
  }
  function onMove(e) {
    var b = cv.getBoundingClientRect(), x = e.clientX - b.left, y = e.clientY - b.top;
    if (mouse) { mouse.vx = x - mouse.x; mouse.vy = y - mouse.y; mouse.x = x; mouse.y = y; } else mouse = { x: x, y: y, vx: 0, vy: 0 };
    wind = 1.1 + ((x / Math.max(W, 1)) - 0.5) * 3;
  }
  var host = opt.host || cv.parentNode;
  host.addEventListener('pointermove', onMove);
  var ro = window.ResizeObserver ? new ResizeObserver(function () { resize(); if (reduce) staticDraw(); }) : null;
  if (ro) ro.observe(cv);
  resize();
  if (reduce) staticDraw(); else loop = saylLoop(cv, frame);
  return {
    set: function (o) { if (o.intensity != null) st.intensity = o.intensity; if (o.level !== undefined) st.level = o.level; if (reduce) staticDraw(); else loop.wake(); },
    dispose: function () { if (loop) loop.dispose(); if (ro) ro.disconnect(); host.removeEventListener('pointermove', onMove); }
  };
}
