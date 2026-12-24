/* Sayl: one drawing loop that runs only while its canvas is on screen and not paused, so nothing is drawn unseen.
   frame(now) may return false: nothing left to draw, the loop sleeps until wake(). API: wake(), pause(on), dispose().
   gap: the shortest time between two frames in milliseconds (for scenes that never rest, on a slow browser). */
function saylLoop(el, frame, gap) {
  var raf = 0, at = 0, paused = false, visible = !window.IntersectionObserver;
  function tick(now) { raf = 0; if (!visible || paused) return; if (gap && now - at < gap) { wake(); return; } at = now; if (frame(now) !== false) wake(); }
  function wake() { if (!raf && visible && !paused) raf = requestAnimationFrame(tick); }
  var io = window.IntersectionObserver ? new IntersectionObserver(function (es) { visible = es[es.length - 1].isIntersecting; wake(); }) : null;
  if (io) io.observe(el); else wake();
  return { wake: wake, pause: function (on) { paused = !!on; wake(); }, dispose: function () { paused = true; cancelAnimationFrame(raf); if (io) io.disconnect(); } };
}
/* True when the browser draws WebGL on the processor (graphics acceleration off, or no graphics card): the scenes are then
   drawn without shadows, edge smoothing and movement. Only the drawing is simpler; cells, colours and numbers are the same. */
var saylSlow = (function () {
  var slow = null;
  return function () {
    if (slow !== null) return slow;
    try {
      var g = document.createElement('canvas').getContext('webgl'), e = g.getExtension('WEBGL_debug_renderer_info');
      slow = /basic render|swiftshader|llvmpipe|software/i.test(String(g.getParameter(e ? e.UNMASKED_RENDERER_WEBGL : g.RENDERER)));
      var x = g.getExtension('WEBGL_lose_context'); if (x) x.loseContext();
    } catch (err) { slow = false; }
    return slow;
  };
})();
