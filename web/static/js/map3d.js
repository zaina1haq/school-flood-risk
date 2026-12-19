/* Sayl: the 3D map as a Preact component (engine: engines/sayl3d.js). Props: rain, mode ("runoff" | "hazard"),
   lang ("en" | "ar"), highlight ("id,id"), view ("tilt" | "north" | "top"), fly (place name), forecast
   (from /api/forecast, or null), onPick(school | null), autorotate, controls, legend, h (CSS height). */
(function () {
  var P = window.htmPreact, html = P.html;
  var dataPromise = null;
  window.saylMapData = function () {
    if (!dataPromise) dataPromise = fetch('/api/map').then(function (r) { if (!r.ok) throw new Error('map ' + r.status); return r.json(); }).then(function (d) { window.saylMapText = d.text; return d; });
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
      window.saylMapData().then(function () { if (!self.dead) self.forceUpdate(); }).catch(function () { });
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
      var T = (window.saylMapText || null), lab = function (grp, k, fb) { return T && T[grp][k] ? T[grp][k][ar ? 'ar' : 'en'] : fb; };
      var bt = o.mode === 'both';
      var sw = bt ? [['#B42318', ar ? 'الاثنان معًا' : 'both'], ['#9DB7FF', ar ? 'جريان فقط' : 'runoff only'], ['#F1E4C8', ar ? 'خطر مرتفع فقط' : 'high hazard only'], ['#C4CCD8', ar ? 'لا شيء منهما' : 'neither']] : hz
        ? [['#D3DFEC', lab('fhi_class', '1', 'Very low')], ['#A9C2E0', lab('fhi_class', '2', 'Low')], ['#F6D77A', lab('fhi_class', '3', 'Medium')], ['#F5AB63', lab('fhi_class', '4', 'High')], ['#E5352B', lab('fhi_class', '5', 'Very high')]]
        : [['#C4CCD8', ar ? 'لا جريان' : 'none'], ['#9DB7FF', ar ? 'قليل' : 'a little'], ['#1F4BFF', ar ? 'أكثر' : 'more']];
      var pk = hz ? [] : bt ? [['#B42318', ar ? 'جريان عند المدرسة وخطر مرتفع أو مرتفع جدًا' : 'runoff at the school and FHI High or Very high'], ['#0B0D12', ar ? 'غير ذلك' : 'other']] : [['#E5352B', lab('status', 'runoff_at_school', 'Runoff computed here')], ['#EF8A3B', lab('status', 'runoff_nearby', 'Runoff computed nearby (within 500 m)')], ['#0B0D12', lab('status', 'no_modelled_runoff', 'No runoff computed within 500 m')], ['#98A2B3', lab('status', 'insufficient_data', 'Not enough data')]];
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
        `}
        ${showLegend && html`<div style="position:absolute;bottom:16px;inset-inline-start:16px;max-width:300px;background:rgba(255,255,255,.95);border:1px solid #E4E7EC;border-radius:12px;padding:12px 14px;display:flex;flex-direction:column;gap:8px">
          <span style="font-size:13px;font-weight:600">${bt ? (ar ? 'حيث يجتمع الجريان والخطر المرتفع' : 'Where runoff and high hazard meet') : hz ? (ar ? 'مؤشر خطر الفيضان (FHI)، لا يتغير مع المطر' : 'Flood Hazard Index (FHI), does not change with rain') : (ar ? 'الجريان السطحي المحسوب (مم)' : 'Modelled runoff (mm)')}</span>
          <div style="display:flex;gap:3px">${sw.map(function (x) { return html`<span style="flex:1;display:flex;flex-direction:column;gap:4px"><span style=${'height:8px;border-radius:2px;background:' + x[0]}></span><span style="font-size:11px;color:#475467">${x[1]}</span></span>`; })}</div>
          ${!hz && html`<span style="font-size:11px;color:#667085">${ar ? 'دبابيس المدارس:' : 'School pins:'}</span>`}
          ${pk.map(function (x) { return html`<span style="display:flex;align-items:center;gap:8px;font-size:12px;color:#344054"><span style=${'width:10px;height:10px;border-radius:50%;background:' + x[0]}></span>${x[1]}</span>`; })}
        </div>`}
      </div>`;
    }
  }
  window.SaylMap3D = Map3D;
})();
