/* Sayl: the 3D map as a Preact component (engine: engines/sayl3d.js). Props: rain, mode ("runoff" | "hazard"),
   lang ("en" | "ar"), highlight ("id,id"), view ("tilt" | "north" | "top"), fly (place name), forecast
   (from /api/forecast, or null), onPick(school | null), autorotate, controls, legend, h (CSS height). */
(function () {
  var P = window.htmPreact, html = P.html;
  var dataPromise = null;
  window.saylMapData = function () {
    if (!dataPromise) dataPromise = fetch('/api/map').then(function (r) { if (!r.ok) throw new Error('map ' + r.status); return r.json(); });
    return dataPromise;
  };
  function hasGL() { try { var c = document.createElement('canvas'); return !!(c.getContext('webgl2') || c.getContext('webgl')); } catch (e) { return false; } }

  class Map3D extends P.Component {
    constructor(props) {
      super(props);
      var self = this;
      this.state = { noGL: false, top: false };
      this.setCanvas = function (el) { if (el) self.cv = el; };
      this.pickFn = function (x) { if (self.props.onPick) self.props.onPick(x); };
    }
    opts() {
      var p = this.props;
      return { rain: Number(p.rain || 0), mode: p.mode || 'runoff', lang: p.lang || 'en', highlight: p.highlight || '',
        autorotate: p.autorotate !== false, view: this.state.top ? 'top' : (p.view || null),
        jump: p.view === 'north' && !this.state.top, fly: p.fly || '', forecast: p.forecast || null, onPick: this.pickFn };
    }
    componentDidMount() {
      var self = this;
      if (!hasGL() || !window.THREE) { this.setState({ noGL: true }); return; }
      (document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve()).then(function () { return window.saylMapData(); }).then(function (d) {
        if (self.dead || !self.cv) return;
        try { self.map = window.saylMap(self.cv, d, self.opts()); } catch (e) { console.error(e); self.setState({ noGL: true }); }
      }).catch(function (e) { console.error(e); self.setState({ noGL: true }); });
    }
    componentDidUpdate() { if (this.map) this.map.set(this.opts()); }
    componentWillUnmount() { this.dead = true; if (this.map) this.map.dispose(); }
    render(p, s) {
      var o = this.opts(), ar = o.lang === 'ar', hz = o.mode === 'hazard', self = this;
      var sw = hz
        ? [['#D3DFEC', ar ? 'منخفض جداً' : 'very low'], ['#A9C2E0', ar ? 'منخفض' : 'low'], ['#F6D77A', ar ? 'متوسط' : 'medium'], ['#F5AB63', ar ? 'عالٍ' : 'high'], ['#E5352B', ar ? 'عالٍ جداً' : 'very high']]
        : [['#C4CCD8', ar ? 'جافة' : 'dry'], ['#9DB7FF', ar ? 'قليل' : 'a little'], ['#1F4BFF', ar ? 'كثير' : 'a lot']];
      var pk = hz ? [] : [['#E5352B', ar ? 'ماء عند المدرسة' : 'water at the school'], ['#EF8A3B', ar ? 'ماء قرب المدرسة (حتى 500 م)' : 'water near the school (within 500 m)'], ['#0B0D12', ar ? 'المدرسة جافة' : 'school stays dry']];
      var showControls = p.controls !== false && !s.noGL, showLegend = p.legend !== false;
      var label = ar ? 'خريطة ثلاثية الأبعاد لمحافظة نابلس' : '3D map of Nablus Governorate';
      return html`<div dir=${ar ? 'rtl' : 'ltr'} style=${'position:relative;width:100%;height:' + (p.h || '100%') + ';min-height:320px;overflow:hidden;font-family:' + (ar ? "'IBM Plex Sans Arabic',sans-serif" : 'Geist,Inter,sans-serif')}>
        <canvas ref=${this.setCanvas} role="img" aria-label=${label} style="position:absolute;inset:0;width:100%;height:100%;display:block;touch-action:none;cursor:grab"></canvas>
        ${s.noGL && html`<div style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;padding:24px;text-align:center;color:#475467;background:#F6F7F9">${ar ? 'الخريطة ثلاثية الأبعاد تحتاج متصفحاً يدعم WebGL.' : 'The 3D map needs a browser with WebGL.'}</div>`}
        ${showControls && html`<div style="position:absolute;top:16px;inset-inline-end:16px;display:flex;flex-direction:column;gap:8px;align-items:flex-end">
          <div style="display:flex;flex-direction:column;background:#fff;border:1px solid #E4E7EC;border-radius:10px;overflow:hidden;box-shadow:0 1px 2px rgba(16,24,40,.06)">
            <button type="button" aria-label=${ar ? 'تكبير' : 'Zoom in'} onClick=${function () { if (self.map) self.map.zoom(0.8); }} style="width:40px;height:40px;border:0;border-bottom:1px solid #E4E7EC;background:#fff;font-size:20px;cursor:pointer">+</button>
            <button type="button" aria-label=${ar ? 'تصغير' : 'Zoom out'} onClick=${function () { if (self.map) self.map.zoom(1.25); }} style="width:40px;height:40px;border:0;background:#fff;font-size:20px;cursor:pointer">−</button>
          </div>
          <button type="button" onClick=${function () { self.setState({ top: !s.top }); }} style="height:36px;padding:0 12px;border:1px solid #E4E7EC;border-radius:10px;background:#fff;font-size:13px;font-weight:500;cursor:pointer">${s.top ? (ar ? 'منظر مائل' : 'Tilted view') : (ar ? 'منظر من الأعلى' : 'View from above')}</button>
        </div>
        <span style="position:absolute;bottom:16px;left:50%;transform:translateX(-50%);white-space:nowrap;display:inline-flex;align-items:center;gap:8px;height:32px;padding:0 12px;border-radius:16px;background:rgba(255,255,255,.92);border:1px solid #E4E7EC;font-size:13px;color:#475467">${ar ? 'اسحب لتدوير الخريطة، وانقر على مدرسة' : 'Drag to turn the map, click a school'}</span>`}
        ${showLegend && html`<div style="position:absolute;bottom:16px;inset-inline-start:16px;max-width:300px;background:rgba(255,255,255,.95);border:1px solid #E4E7EC;border-radius:12px;padding:12px 14px;display:flex;flex-direction:column;gap:8px">
          <span style="font-size:13px;font-weight:600">${hz ? (ar ? 'مدى سهولة غمر الأرض بالمياه' : 'How easily the land floods') : (ar ? 'مياه المطر الجارية على الأرض' : 'Rainwater running off the ground')}</span>
          <div style="display:flex;gap:3px">${sw.map(function (x) { return html`<span style="flex:1;display:flex;flex-direction:column;gap:4px"><span style=${'height:8px;border-radius:2px;background:' + x[0]}></span><span style="font-size:11px;color:#475467">${x[1]}</span></span>`; })}</div>
          ${pk.map(function (x) { return html`<span style="display:flex;align-items:center;gap:8px;font-size:12px;color:#344054"><span style=${'width:10px;height:10px;border-radius:50%;background:' + x[0]}></span>${x[1]}</span>`; })}
        </div>`}
      </div>`;
    }
  }
  window.SaylMap3D = Map3D;
})();
