function saylFx(root, cv, opt) {
  var reduce = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  var fine = !(window.matchMedia && window.matchMedia('(pointer: coarse)').matches);
  var g = cv.getContext('2d'), W = 0, H = 0, raf = 0, rings = [], mx = -100, my = -100, tx = -100, ty = -100, lastRing = 0, active = 0;
  var mags = [], tilts = [], zooms = [], prev = null;
  function scan() { mags = [].slice.call(root.querySelectorAll('[data-magnetic]')); tilts = [].slice.call(root.querySelectorAll('[data-tilt]')); zooms = [].slice.call(root.querySelectorAll('[data-zoomout]')); }
  function resize() { W = cv.clientWidth; H = cv.clientHeight; cv.width = W; cv.height = H; }
  function local(e) { var r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }
  function onMove(e) {
    var p = local(e); tx = p[0]; ty = p[1]; active = 90;
    var now = performance.now();
    if (now - lastRing > 140 && !reduce) { lastRing = now; rings.push({ x: tx, y: ty, r: 2, a: 0.22, v: 0.9 }); }
    if (reduce) return;
    mags.forEach(function (el) {
      var b = el.getBoundingClientRect(), cx = b.left + b.width / 2, cy = b.top + b.height / 2, dx = e.clientX - cx, dy = e.clientY - cy, d = Math.hypot(dx, dy), R = Math.max(b.width, b.height) * 0.9 + 30;
      if (d < R) { el.style.transform = 'translate(' + (dx * 0.28).toFixed(1) + 'px,' + (dy * 0.35).toFixed(1) + 'px)'; el.style.transition = 'transform .15s ease-out'; }
      else if (el.style.transform) { el.style.transform = ''; el.style.transition = 'transform .5s cubic-bezier(.2,.9,.3,1.4)'; }
    });
    tilts.forEach(function (el) {
      var b = el.getBoundingClientRect();
      if (e.clientX >= b.left && e.clientX <= b.right && e.clientY >= b.top && e.clientY <= b.bottom) {
        var px = (e.clientX - b.left) / b.width, py = (e.clientY - b.top) / b.height;
        el.style.transform = 'perspective(900px) rotateX(' + ((0.5 - py) * 9).toFixed(2) + 'deg) rotateY(' + ((px - 0.5) * 11).toFixed(2) + 'deg) translateY(-4px)';
        el.style.transition = 'transform .08s linear'; el.style.setProperty('--gx', (px * 100).toFixed(1) + '%'); el.style.setProperty('--gy', (py * 100).toFixed(1) + '%'); el.style.setProperty('--go', '1');
      } else if (el.style.getPropertyValue('--go') === '1') { el.style.transform = ''; el.style.transition = 'transform .6s cubic-bezier(.2,.8,.2,1)'; el.style.setProperty('--go', '0'); }
    });
  }
  function onDown(e) { if (reduce) return; var p = local(e); rings.push({ x: p[0], y: p[1], r: 4, a: 0.55, v: 2.2 }, { x: p[0], y: p[1], r: 1, a: 0.4, v: 1.4 }); active = 120; }
  function onScroll() {
    if (reduce || opt.compact && opt.compact()) return;
    var vh = window.innerHeight;
    zooms.forEach(function (el) { var b = el.getBoundingClientRect(), p = Math.max(0, Math.min(1, (vh * 0.35 - b.bottom) / (vh * 0.35) + 1)); p = b.bottom < vh * 0.6 ? Math.min(1, (vh * 0.6 - b.bottom) / (vh * 0.6)) : 0; el.style.transform = p ? 'scale(' + (1 - 0.07 * p).toFixed(4) + ')' : ''; el.style.borderRadius = p ? (28 * p).toFixed(1) + 'px' : ''; el.style.transformOrigin = '50% 100%'; });
  }
  function frame() {
    raf = requestAnimationFrame(frame);
    if (active <= 0 && rings.length === 0) return;
    active--;
    mx += (tx - mx) * 0.22; my += (ty - my) * 0.22;
    if (prev) g.clearRect(prev[0], prev[1], prev[2] - prev[0], prev[3] - prev[1]);
    var bb = [1e9, 1e9, -1e9, -1e9];
    function grow(x0, y0, x1, y1) { bb[0] = Math.min(bb[0], x0); bb[1] = Math.min(bb[1], y0); bb[2] = Math.max(bb[2], x1); bb[3] = Math.max(bb[3], y1); }
    for (var i = rings.length - 1; i >= 0; i--) {
      var r = rings[i]; r.r += r.v; r.a *= 0.955; if (r.a < 0.01) { rings.splice(i, 1); continue; }
      grow(r.x - r.r - 3, r.y - r.r - 3, r.x + r.r + 3, r.y + r.r + 3); g.strokeStyle = 'rgba(31,75,255,' + r.a.toFixed(3) + ')'; g.lineWidth = 1.5; g.beginPath(); g.ellipse(r.x, r.y, r.r, r.r * 0.62, 0, 0, 6.283); g.stroke();
    }
    if (fine && active > 0) {
      grow(mx + 4, my + 4, mx + 26, my + 30); g.save(); g.translate(mx + 14, my + 16); g.fillStyle = 'rgba(31,75,255,0.85)';
      g.beginPath(); g.moveTo(0, -8); g.bezierCurveTo(5, -2, 6, 2, 6, 4); g.arc(0, 4, 6, 0, Math.PI); g.bezierCurveTo(-6, 2, -5, -2, 0, -8); g.fill();
      g.fillStyle = 'rgba(255,255,255,0.7)'; g.beginPath(); g.arc(-2, 4, 1.6, 0, 6.283); g.fill(); g.restore();
    }
    prev = bb[0] < 1e9 ? bb : (prev ? prev : null);
    if (bb[0] >= 1e9 && prev) { g.clearRect(prev[0], prev[1], prev[2] - prev[0], prev[3] - prev[1]); prev = null; }
  }
  scan(); resize();
  var t1 = setInterval(scan, 1500);
  root.addEventListener('pointermove', onMove); root.addEventListener('pointerdown', onDown);
  document.addEventListener('scroll', onScroll, true); window.addEventListener('resize', resize);
  var ro = window.ResizeObserver ? new ResizeObserver(resize) : null; if (ro) ro.observe(cv);
  raf = requestAnimationFrame(frame);
  return { dispose: function () { cancelAnimationFrame(raf); clearInterval(t1); root.removeEventListener('pointermove', onMove); root.removeEventListener('pointerdown', onDown); document.removeEventListener('scroll', onScroll, true); window.removeEventListener('resize', resize); if (ro) ro.disconnect(); } };
}
