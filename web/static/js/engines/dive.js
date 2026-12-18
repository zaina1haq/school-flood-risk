function saylDive(cv, data, opt) {
  var T = window.THREE;
  var reduce = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  var renderer = new T.WebGLRenderer({ canvas: cv, antialias: true, alpha: false });
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
  renderer.setClearColor(0xffffff, 1);
  var scene = new T.Scene(), camera = new T.PerspectiveCamera(40, 1, 0.0005, 50);
  var D2R = Math.PI / 180;
  function v3(lat, lon, r) { var a = lat * D2R, b = lon * D2R; return new T.Vector3(r * Math.cos(a) * Math.sin(b), r * Math.sin(a), r * Math.cos(a) * Math.cos(b)); }
  function i16(b64) { var s = atob(b64), a = new Uint8Array(s.length); for (var i = 0; i < s.length; i++) a[i] = s.charCodeAt(i); return new Int16Array(a.buffer); }
  var dotVS = 'attribute vec3 color; varying vec3 vC; uniform float uSize; uniform float uScale; void main(){ vC = color; vec4 mv = modelViewMatrix * vec4(position,1.0); gl_PointSize = clamp(uSize * uScale / -mv.z, 1.0, 28.0); gl_Position = projectionMatrix * mv; }';
  var dotFS = 'varying vec3 vC; uniform float uOpacity; void main(){ vec2 p = gl_PointCoord - 0.5; float d = length(p); if (d > 0.5) discard; gl_FragColor = vec4(vC, uOpacity * smoothstep(0.5, 0.38, d)); }';
  function layer(pos, col, size, r) {
    var g = new T.BufferGeometry(); g.setAttribute('position', new T.BufferAttribute(pos, 3)); g.setAttribute('color', new T.BufferAttribute(col, 3));
    var m = new T.ShaderMaterial({ vertexShader: dotVS, fragmentShader: dotFS, transparent: true, depthWrite: false, uniforms: { uSize: { value: size }, uScale: { value: 1 }, uOpacity: { value: 1 } } });
    var p = new T.Points(g, m); p.renderOrder = r; scene.add(p); return p;
  }
  function build(a, lat0, lon0, k, rad, colf) {
    var n = a.length / 2, pos = new Float32Array(n * 3), col = new Float32Array(n * 3), c = new T.Color();
    for (var i = 0; i < n; i++) { var la = lat0 + a[2 * i] / k, lo = lon0 + a[2 * i + 1] / k, v = v3(la, lo, rad); pos[3 * i] = v.x; pos[3 * i + 1] = v.y; pos[3 * i + 2] = v.z; colf(i, la, lo, c); col[3 * i] = c.r; col[3 * i + 1] = c.g; col[3 * i + 2] = c.b; }
    return [pos, col];
  }
  var BLUE = new T.Color(0x1f4bff), LIGHT = new T.Color(0x7d97ff), INK = new T.Color(0x0b0d12), RED = new T.Color(0xe5352b);
  var w = build(i16(data.world), 0, 0, 100, 1.0005, function (i, la, lo, c) { c.copy(BLUE); });
  var worldL = layer(w[0], w[1], 0.0095, 2);
  var rg = build(i16(data.region), 0, 0, 100, 1.0006, function (i, la, lo, c) { c.copy(LIGHT); });
  var regionL = layer(rg[0], rg[1], 0.00105, 3);
  var nb = atob(data.fineNablus), nbits = function (i) { return (nb.charCodeAt(i >> 3) >> (7 - (i & 7))) & 1; };
  var fn = build(i16(data.fine), data.origin[0], data.origin[1], 1000, 1.0007, function (i, la, lo, c) { c.copy(nbits(i) ? RED : BLUE); });
  var fineL = layer(fn[0], fn[1], 0.00016, 4);
  var body = new T.Mesh(new T.SphereGeometry(1, 96, 64), new T.ShaderMaterial({
    vertexShader: 'varying vec3 vN; varying vec3 vV; void main(){ vN = normalize(normalMatrix*normal); vec4 mv = modelViewMatrix*vec4(position,1.0); vV = normalize(-mv.xyz); gl_Position = projectionMatrix*mv; }',
    fragmentShader: 'varying vec3 vN; varying vec3 vV; void main(){ float f = pow(1.0 - max(dot(vN, vV), 0.0), 2.5); gl_FragColor = vec4(mix(vec3(0.957,0.965,1.0), vec3(0.78,0.83,1.0), f), 1.0); }'
  }));
  scene.add(body);
  var halo = new T.Mesh(new T.SphereGeometry(1.06, 64, 48), new T.ShaderMaterial({
    transparent: true, side: T.BackSide, depthWrite: false,
    vertexShader: 'varying vec3 vN; varying vec3 vV; void main(){ vN = normalize(normalMatrix*normal); vec4 mv = modelViewMatrix*vec4(position,1.0); vV = normalize(-mv.xyz); gl_Position = projectionMatrix*mv; }',
    fragmentShader: 'uniform float uO; varying vec3 vN; varying vec3 vV; void main(){ float f = pow(max(dot(-vN, vV), 0.0), 3.0); gl_FragColor = vec4(0.12,0.29,1.0, f*0.35*uO); }',
    uniforms: { uO: { value: 1 } }
  }));
  scene.add(halo);
  var NAB = v3(data.nablus[0], data.nablus[1], 1.0008), nDir = NAB.clone().normalize();
  var north = new T.Vector3(0, 1, 0).sub(nDir.clone().multiplyScalar(nDir.y)).normalize();
  var ringTex = (function () { var c = document.createElement('canvas'); c.width = c.height = 128; var g = c.getContext('2d'); g.strokeStyle = '#E5352B'; g.lineWidth = 8; g.beginPath(); g.arc(64, 64, 52, 0, 6.283); g.stroke(); g.fillStyle = '#E5352B'; g.beginPath(); g.arc(64, 64, 14, 0, 6.283); g.fill(); return new T.CanvasTexture(c); })();
  var ring = new T.Sprite(new T.SpriteMaterial({ map: ringTex, transparent: true, depthTest: false })); ring.position.copy(NAB); ring.renderOrder = 9; scene.add(ring);
  var cloudTex = (function () { var c = document.createElement('canvas'); c.width = c.height = 256; var g = c.getContext('2d'); for (var i = 0; i < 26; i++) { var x = 60 + Math.random() * 136, y = 70 + Math.random() * 116, r = 30 + Math.random() * 50, gr = g.createRadialGradient(x, y, 0, x, y, r); gr.addColorStop(0, 'rgba(255,255,255,0.5)'); gr.addColorStop(0.6, 'rgba(236,241,252,0.25)'); gr.addColorStop(1, 'rgba(220,228,247,0)'); g.fillStyle = gr; g.beginPath(); g.arc(x, y, r, 0, 6.283); g.fill(); } return new T.CanvasTexture(c); })();
  var clouds = [];
  for (var k = 0; k < 10; k++) {
    var la = data.nablus[0] + (Math.random() - 0.5) * 1.6, lo = data.nablus[1] + (Math.random() - 0.5) * 1.6, alt = 1.012 + Math.random() * 0.02;
    var s = new T.Sprite(new T.SpriteMaterial({ map: cloudTex, transparent: true, depthWrite: false, color: 0xf3f6ff, opacity: 0.9 }));
    s.position.copy(v3(la, lo, alt)); var sz = 0.05 + Math.random() * 0.06; s.scale.set(sz, sz, 1); s.renderOrder = 8; scene.add(s); clouds.push(s);
  }

  // ---------- rain on glass ----------
  var rt = new T.WebGLRenderTarget(4, 4), W = 0, H = 0, dpr = renderer.getPixelRatio();
  var dc = document.createElement('canvas'), dg = dc.getContext('2d'), sc = document.createElement('canvas'), sg = sc.getContext('2d'), fc = document.createElement('canvas'), fg = fc.getContext('2d');
  var sprite = (function () { var c = document.createElement('canvas'), n = 64; c.width = c.height = n; var g = c.getContext('2d'), im = g.createImageData(n, n);
    for (var y = 0; y < n; y++) for (var x = 0; x < n; x++) { var dx = (x + 0.5) / n * 2 - 1, dy = (y + 0.5) / n * 2 - 1, d2 = dx * dx + dy * dy, o = (y * n + x) * 4; if (d2 > 1) { im.data[o + 3] = 0; continue; } var h = Math.sqrt(1 - d2); im.data[o] = 128 + 127 * dx; im.data[o + 1] = 128 - 127 * dy; im.data[o + 2] = 255 * h; im.data[o + 3] = 255 * Math.min(1, (1 - Math.sqrt(d2)) * 6); }
    g.putImageData(im, 0, 0); return c; })();
  var tDrops = new T.CanvasTexture(dc), tFog = new T.CanvasTexture(fc);
  var post = new T.Mesh(new T.PlaneGeometry(2, 2), new T.ShaderMaterial({
    uniforms: { tScene: { value: rt.texture }, tDrops: { value: tDrops }, tFog: { value: tFog }, res: { value: new T.Vector2(1, 1) }, glass: { value: 1 } },
    vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }',
    fragmentShader: [
      'uniform sampler2D tScene; uniform sampler2D tDrops; uniform sampler2D tFog; uniform vec2 res; uniform float glass; varying vec2 vUv;',
      'vec3 blur(vec2 uv){ vec3 c = vec3(0.0); for(int i=-2;i<=2;i++) for(int j=-2;j<=2;j++){ c += texture2D(tScene, uv + vec2(float(i), float(j)) * 4.0 / res).rgb; } return c / 25.0; }',
      'void main(){',
      '  vec3 sceneC = texture2D(tScene, vUv).rgb;',
      '  float fog = texture2D(tFog, vUv).a * glass;',
      '  vec3 base = mix(sceneC, blur(vUv) * 0.82 + 0.18, fog * 0.9);',
      '  vec4 d = texture2D(tDrops, vUv);',
      '  if (d.a > 0.01) {',
      '    vec2 n = (d.rg - 0.5) * 2.0;',
      '    vec2 ruv = vUv - n * d.b * 60.0 / res;',
      '    vec3 rc = texture2D(tScene, ruv).rgb;',
      '    float edge = 1.0 - d.b;',
      '    rc = mix(rc, rc * 0.62, smoothstep(0.35, 0.95, edge) * 0.75);',
      '    float spec = pow(max(dot(normalize(vec3(n, d.b + 0.2)), normalize(vec3(-0.45, 0.55, 0.7))), 0.0), 22.0);',
      '    rc += spec * 0.75;',
      '    base = mix(base, rc, min(1.0, d.a) * glass);',
      '  }',
      '  gl_FragColor = vec4(base, 1.0);',
      '}'].join('\n')
  }));
  var postScene = new T.Scene(), postCam = new T.OrthographicCamera(-1, 1, 1, -1, 0, 1); postScene.add(post);
  var drops = [], mouse = null, glass = 1, prog = 0, t0 = performance.now(), raf = 0, visible = true;
  function resize() {
    var w = cv.clientWidth, h = cv.clientHeight; if (!w || !h) return; W = w; H = h;
    renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
    rt.setSize(Math.round(w * dpr), Math.round(h * dpr)); post.material.uniforms.res.value.set(w * dpr, h * dpr);
    dc.width = sc.width = Math.round(w / 2); dc.height = sc.height = Math.round(h / 2); fc.width = Math.round(w / 4); fc.height = Math.round(h / 4);
    fg.fillStyle = 'rgba(255,255,255,1)'; fg.fillRect(0, 0, fc.width, fc.height);
    var sc2 = renderer.getDrawingBufferSize(new T.Vector2()).y / (2 * Math.tan(camera.fov * D2R / 2));
    [worldL, regionL, fineL].forEach(function (l) { l.material.uniforms.uScale.value = sc2; });
  }
  function spawn(big) {
    var r = big ? 7 + Math.random() * 9 : 1 + Math.random() * 2.2;
    if (!big) { sg.drawImage(sprite, Math.random() * sc.width - r, Math.random() * sc.height - r, 2 * r, 2 * r); return; }
    drops.push({ x: Math.random() * dc.width, y: Math.random() * dc.height * 0.9 - 20, r: r, vy: 0, last: 0 });
  }
  function wipe(x, y, rad) {
    for (var i = drops.length - 1; i >= 0; i--) { var d = drops[i]; if (Math.hypot(d.x - x / 2, d.y - y / 2) < rad / 2 + d.r) drops.splice(i, 1); }
    sg.save(); sg.globalCompositeOperation = 'destination-out'; sg.beginPath(); sg.arc(x / 2, y / 2, rad / 2, 0, 6.283); sg.fill(); sg.restore();
    fg.save(); fg.globalCompositeOperation = 'destination-out'; var gr = fg.createRadialGradient(x / 4, y / 4, 0, x / 4, y / 4, rad / 4); gr.addColorStop(0, 'rgba(0,0,0,1)'); gr.addColorStop(1, 'rgba(0,0,0,0)'); fg.fillStyle = gr; fg.beginPath(); fg.arc(x / 4, y / 4, rad / 4, 0, 6.283); fg.fill(); fg.restore();
  }
  function stepGlass() {
    var g = glass;
    if (g > 0.05 && Math.random() < 0.5 * g) spawn(true);
    for (var k = 0; k < Math.round(6 * g); k++) spawn(false);
    fg.fillStyle = 'rgba(255,255,255,' + (0.004 * g) + ')'; fg.fillRect(0, 0, fc.width, fc.height);
    for (var i = drops.length - 1; i >= 0; i--) {
      var d = drops[i];
      if (d.r > 9 && Math.random() < 0.03 + (1 - g) * 0.2) d.vy = Math.max(d.vy, 0.8 + Math.random() * 2.5 + (1 - g) * 6);
      d.vy *= 0.96; var oy = d.y; d.y += d.vy; d.x += (Math.random() - 0.5) * d.vy * 0.15;
      if (d.vy > 0.3) {
        sg.save(); sg.globalCompositeOperation = 'destination-out'; sg.beginPath(); sg.arc(d.x, d.y, d.r * 0.85, 0, 6.283); sg.fill(); sg.restore();
        fg.save(); fg.globalCompositeOperation = 'destination-out'; fg.beginPath(); fg.arc(d.x / 2, d.y / 2, d.r / 2, 0, 6.283); fg.fill(); fg.restore();
        if (d.y - d.last > 10) { d.last = d.y; var tr = d.r * (0.18 + Math.random() * 0.15); sg.drawImage(sprite, d.x - tr + (Math.random() - 0.5) * 3, oy - d.r - tr, 2 * tr, 2 * tr); d.r *= 0.985; }
      }
      if (d.y - d.r > dc.height || d.r < 3) { drops.splice(i, 1); continue; }
      for (var j = i - 1; j >= 0; j--) { var e = drops[j]; if (Math.hypot(d.x - e.x, d.y - e.y) < (d.r + e.r) * 0.7) { if (d.r >= e.r) { d.r = Math.min(26, Math.sqrt(d.r * d.r + e.r * e.r)); drops.splice(j, 1); i--; } else { e.r = Math.min(26, Math.sqrt(d.r * d.r + e.r * e.r)); e.y = Math.max(e.y, d.y); drops.splice(i, 1); break; } } }
    }
    if (drops.length > 220) drops.splice(0, drops.length - 220);
    dg.clearRect(0, 0, dc.width, dc.height); dg.drawImage(sc, 0, 0);
    for (i = 0; i < drops.length; i++) { d = drops[i]; dg.drawImage(sprite, d.x - d.r, d.y - d.r * 1.15, 2 * d.r, 2.3 * d.r); }
    tDrops.needsUpdate = true; tFog.needsUpdate = true;
  }
  var dirS = v3(28, -8, 1).normalize();
  function ss(a, b, x) { var t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); }
  function placeCamera(p, time) {
    var d = ss(0.12, 1, p);
    var spin = reduce ? 0 : time * 0.00004 * (1 - ss(0.05, 0.3, p));
    var start = dirS.clone().applyAxisAngle(new T.Vector3(0, 1, 0), spin);
    var dir = start.clone().lerp(nDir, ss(0, 0.62, d)).normalize();
    var alt = Math.exp(Math.log(2.4) * (1 - d) + Math.log(0.012) * d);
    camera.position.copy(dir.clone().multiplyScalar(1 + alt));
    var look = new T.Vector3(0, 0, 0).lerp(NAB, ss(0.35, 0.9, d));
    camera.up.copy(new T.Vector3(0, 1, 0).lerp(north, ss(0.5, 0.95, d)).normalize());
    camera.lookAt(look);
    worldL.material.uniforms.uOpacity.value = 1 - ss(0.12, 0.02, alt) * 0.0 - ss(0.25, 0.06, alt);
    regionL.material.uniforms.uOpacity.value = ss(0.9, 0.3, alt) * (1 - ss(0.05, 0.02, alt));
    fineL.material.uniforms.uOpacity.value = ss(0.25, 0.05, alt);
    halo.material.uniforms.uO.value = 1 - ss(0.6, 0.15, alt);
    var rs = Math.max(0.004, alt * 0.07); ring.scale.set(rs, rs, 1);
    ring.material.opacity = ss(1.6, 0.6, alt) * (1 - ss(0.03, 0.012, alt)) * (0.6 + 0.4 * Math.sin(time * 0.004));
    clouds.forEach(function (c) { var dd = camera.position.distanceTo(c.position); c.material.opacity = 0.75 * ss(0.14, 0.05, alt) * ss(0.004, 0.025, dd); });
    return alt;
  }
  function frame() {
    raf = requestAnimationFrame(frame);
    if (!visible) return;
    var time = performance.now() - t0;
    var u = post.material.uniforms.glass; u.value += (glass - u.value) * 0.05;
    if (glass < 0.5) { sg.save(); sg.globalCompositeOperation = 'destination-out'; sg.fillStyle = 'rgba(0,0,0,' + (0.04 * (1 - glass)) + ')'; sg.fillRect(0, 0, sc.width, sc.height); sg.restore(); }
    stepGlass();
    placeCamera(prog, time);
    renderer.setRenderTarget(rt); renderer.render(scene, camera);
    renderer.setRenderTarget(null); renderer.render(postScene, postCam);
  }
  function onMove(e) {
    var b = cv.getBoundingClientRect(), x = e.clientX - b.left, y = e.clientY - b.top;
    if (x < 0 || y < 0 || x > b.width || y > b.height) return;
    if (mouse) { var dx = x - mouse.x, dy = y - mouse.y, n = Math.max(1, Math.ceil(Math.hypot(dx, dy) / 12)); for (var i = 1; i <= n; i++) wipe(mouse.x + dx * i / n, mouse.y + dy * i / n, 90); }
    mouse = { x: x, y: y };
  }
  function onLeave() { mouse = null; }
  var host = opt.host || cv.parentNode;
  host.addEventListener('pointermove', onMove); host.addEventListener('pointerleave', onLeave);
  var ro = window.ResizeObserver ? new ResizeObserver(resize) : null; if (ro) ro.observe(cv); resize();
  var io = window.IntersectionObserver ? new IntersectionObserver(function (es) { visible = es[0].isIntersecting; }) : null; if (io) io.observe(cv);
  for (var q = 0; q < 900; q++) spawn(false);
  for (q = 0; q < 60; q++) spawn(true);
  frame();
  return {
    set: function (o) { if (o.progress != null) prog = o.progress; if (o.glass != null) glass = o.glass; },
    dispose: function () { cancelAnimationFrame(raf); if (ro) ro.disconnect(); if (io) io.disconnect(); host.removeEventListener('pointermove', onMove); host.removeEventListener('pointerleave', onLeave); renderer.dispose(); }
  };
}
