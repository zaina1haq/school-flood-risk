/* Sayl: a section marked data-zoomout shrinks a little when the next one covers it. No effect follows the cursor. */
function saylFx(root) {
  var reduce = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  var zooms = [].slice.call(root.querySelectorAll('[data-zoomout]')), raf = 0;
  function step() {
    raf = 0;
    var vh = window.innerHeight, ps = zooms.map(function (el) { var b = el.getBoundingClientRect().bottom; return b < vh * 0.6 ? Math.min(1, (vh * 0.6 - b) / (vh * 0.6)) : 0; });
    zooms.forEach(function (el, i) {
      var p = ps[i]; if (el.saylP === p) return; el.saylP = p;
      el.style.transform = p ? 'scale(' + (1 - 0.07 * p).toFixed(4) + ')' : ''; el.style.borderRadius = p ? (28 * p).toFixed(1) + 'px' : ''; el.style.transformOrigin = '50% 100%';
    });
  }
  function onScroll() { if (!raf) raf = requestAnimationFrame(step); }
  if (!reduce) window.addEventListener('scroll', onScroll, { passive: true });
  return { dispose: function () { cancelAnimationFrame(raf); window.removeEventListener('scroll', onScroll); } };
}
