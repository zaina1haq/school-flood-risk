function saylTank(cv, opt) {
  var g = cv.getContext('2d'), dpr = Math.min(2, window.devicePixelRatio || 1), W = 0, H = 0, raf = 0, t = 0;
  var reduce = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  var fill = reduce ? opt.level : 0, target = 0, amp = 0, tilt = 0, tiltT = 0, seen = false, hover = false, idle = 0;
  function resize() { W = cv.clientWidth; H = cv.clientHeight; if (!W || !H) return; cv.width = W * dpr; cv.height = H * dpr; g.setTransform(dpr, 0, 0, dpr, 0, 0); draw(); }
  function font() { var s = Math.min(H * 0.92, W / (opt.text.length * 0.6)); return '600 ' + Math.floor(s) + 'px Geist, Inter, sans-serif'; }
  function draw() {
    g.clearRect(0, 0, W, H); g.font = font(); g.textBaseline = 'alphabetic'; var right = opt.align === 'right', tx = right ? W - 2 : 0; g.textAlign = right ? 'right' : 'left';
    var m = g.measureText(opt.text), asc = m.actualBoundingBoxAscent || H * 0.7, y = (H + asc) / 2 - 2;
    g.lineWidth = 1.5; g.strokeStyle = opt.outline || 'rgba(255,255,255,0.5)'; g.strokeText(opt.text, tx, y);
    g.save(); g.fillStyle = '#000'; g.fillText(opt.text, tx, y); g.globalCompositeOperation = 'source-in';
    var top = y - asc, lvl = y - (asc + 4) * fill;
    var gr = g.createLinearGradient(0, top, 0, y); gr.addColorStop(0, '#5B7BFF'); gr.addColorStop(1, '#1F4BFF'); g.fillStyle = gr;
    g.beginPath(); g.moveTo(0, H);
    for (var x = 0; x <= W; x += 4) g.lineTo(x, lvl + Math.sin(t * 0.06 + x * 0.035) * (2 + amp) + (x / W - 0.5) * tilt * 40);
    g.lineTo(W, H); g.closePath(); g.fill(); g.restore();
  }
  function frame() {
    raf = requestAnimationFrame(frame); t++;
    fill += (target - fill) * 0.03; amp *= 0.97; tilt += (tiltT - tilt) * 0.08; if (!hover) tiltT *= 0.9;
    if (Math.abs(target - fill) < 0.001 && amp < 0.05 && Math.abs(tilt) < 0.002) { if (++idle > 240) return draw(); } else idle = 0;
    draw();
  }
  function onMove(e) { var r = cv.getBoundingClientRect(), x = (e.clientX - r.left) / r.width - 0.5; tiltT = x * 0.5; amp = Math.min(10, amp + 0.6); hover = true; if (idle > 240) { idle = 0; } }
  function onLeave() { hover = false; amp = Math.min(10, amp + 4); }
  cv.addEventListener('pointermove', onMove); cv.addEventListener('pointerleave', onLeave);
  var io = window.IntersectionObserver ? new IntersectionObserver(function (es) { if (es[0].isIntersecting && !seen) { seen = true; target = opt.level; amp = 6; } }, { threshold: 0.4 }) : null;
  if (io) io.observe(cv); else target = opt.level;
  var ro = window.ResizeObserver ? new ResizeObserver(resize) : null; if (ro) ro.observe(cv); resize();
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(resize);
  if (reduce) { target = opt.level; draw(); } else raf = requestAnimationFrame(frame);
  var kick = function () { if (reduce) return; cancelAnimationFrame(raf); idle = 0; raf = requestAnimationFrame(frame); };
  cv.addEventListener('pointerenter', kick);
  return { dispose: function () { cancelAnimationFrame(raf); if (io) io.disconnect(); if (ro) ro.disconnect(); } };
}
