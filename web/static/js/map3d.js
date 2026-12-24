/* Sayl: the 3D map as a Preact component (engine: engines/sayl3d.js). Props: rain, mode ("runoff" | "hazard"),
   lang ("en" | "ar"), highlight ("id,id"), view ("tilt" | "north" | "top"), fly (place name), forecast
   (from /api/forecast, or null), missing (true: no forecast for tomorrow, so no runoff result anywhere; the map
   shows "not enough data", never zero), onPick(school | null), paused (true: not shown, so not drawn), controls, legend,
   help (names the mouse controls), streets (true: button for the street map, engines/sayl2d.js), h (CSS height). */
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
      this.state = { noGL: false, top: false, flat: false, offline: false };
      this.setFlat = function (el) { self.flatEl = el; };
      this.setCanvas = function (el) { if (el) self.cv = el; };
      this.setArrow = function (el) { if (el) self.arrow = el; };
      this.turnFn = function (a) { if (self.arrow) self.arrow.style.transform = 'rotate(' + (a * 180 / Math.PI).toFixed(1) + 'deg)'; };   // points to the north
      this.pickFn = function (x) { if (self.props.onPick) self.props.onPick(x); };
    }
    opts() {
      var p = this.props;
      return { rain: Number(p.rain || 0), mode: p.mode || 'runoff', lang: p.lang || 'en', highlight: p.highlight || '',
        view: this.state.top ? 'top' : (p.view || 'tilt'),
        jump: p.view === 'north' && !this.state.top, fly: p.fly || '', forecast: p.forecast || null, missing: !!p.missing, paused: !!p.paused || this.state.flat, onPick: this.pickFn, onTurn: this.turnFn };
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
    componentDidUpdate() { if (this.map) this.map.set(this.opts()); this.syncFlat(); }
    syncFlat() {                                         // the street map exists only while it is shown
      var self = this;
      if (!this.state.flat) { if (this.flat) { this.flat.dispose(); this.flat = null; } return; }
      if (this.flat) { this.flat.set(this.opts()); return; }
      window.saylMapData().then(function (d) {
        if (self.dead || self.flat || !self.state.flat || !self.flatEl) return;
        self.flat = window.saylFlatMap(self.flatEl, d, Object.assign(self.opts(), { onStreets: function (ok) { if (!self.dead && self.state.offline === ok) self.setState({ offline: !ok }); } }));
      }).catch(function (e) { console.error(e); if (!self.dead) self.setState({ flat: false }); });
    }
    componentWillUnmount() { this.dead = true; if (this.flat) this.flat.dispose(); if (this.map) this.map.dispose(); }
    render(p, s) {
      var o = this.opts(), ar = o.lang === 'ar', hz = o.mode === 'hazard', self = this;
      var T = (window.saylMapText || null), lab = function (grp, k, fb) { return T && T[grp][k] ? T[grp][k][ar ? 'ar' : 'en'] : fb; };
      var bt = o.mode === 'both';
      var nd = ['#B692F6', lab('status', 'insufficient_data', 'Not enough data')];
      var sw = bt ? [['#B42318', ar ? 'الاثنان معًا' : 'both'], ['#9DB7FF', ar ? 'جريان فقط' : 'runoff only'], ['#F1E4C8', ar ? 'قابلية مرتفعة فقط' : 'high susceptibility only'], ['#C4CCD8', ar ? 'لا شيء منهما' : 'neither'], nd] : hz
        ? [['#D3DFEC', lab('fhi_class', '1', 'Very low')], ['#A9C2E0', lab('fhi_class', '2', 'Low')], ['#F6D77A', lab('fhi_class', '3', 'Medium')], ['#F5AB63', lab('fhi_class', '4', 'High')], ['#E5352B', lab('fhi_class', '5', 'Very high')], ['#B692F6', lab('fhi_class', '0', 'No data')]]
        : [['#C4CCD8', ar ? 'لا جريان' : 'none'], ['#9DB7FF', ar ? 'قليل' : 'a little'], ['#1F4BFF', ar ? 'أكثر' : 'more'], nd];
      var pk = hz ? [] : bt ? [['#B42318', ar ? 'جريان سطحي محسوب عند المدرسة (\u2066Q\u00a0>\u00a00\u2069) وقابلية مرتفعة أو مرتفعة جدًا للفيضان' : 'computed runoff at the school (\u2066Q\u00a0>\u00a00\u2069) and FHI High or Very high'], ['#0B0D12', ar ? 'غير ذلك' : 'other'], ['#7F56D9', nd[1]]] : [['#E5352B', ar ? 'جريان محسوب في خلية المدرسة' : lab('status', 'runoff_at_school', 'Runoff computed here')], ['#EF8A3B', ar ? 'جريان محسوب بالقرب من المدرسة (ضمن 500 م) فقط' : lab('status', 'runoff_nearby', 'Runoff computed nearby (within 500 m)')], ['#0B0D12', ar ? 'لا جريان محسوب عند المدرسة أو ضمن 500 م منها' : lab('status', 'no_modelled_runoff', 'No runoff computed within 500 m')], ['#7F56D9', nd[1]]];
      var small = 'height:36px;padding:0 12px;border:1px solid #E4E7EC;border-radius:10px;background:#fff;font-size:13px;font-weight:500;cursor:pointer;display:flex;align-items:center;gap:6px';
      var showControls = p.controls !== false && (!s.noGL || p.streets), showLegend = p.legend !== false;
      var label = ar ? 'خريطة ثلاثية الأبعاد لمحافظة نابلس' : '3D map of Nablus Governorate';
      return html`<div dir=${ar ? 'rtl' : 'ltr'} style=${'position:relative;width:100%;height:' + (p.h || '100%') + ';min-height:320px;overflow:hidden;font-family:' + (ar ? "'IBM Plex Sans Arabic',sans-serif" : 'Geist,Inter,sans-serif')}>
        <canvas ref=${this.setCanvas} role="img" aria-label=${label} style="position:absolute;inset:0;width:100%;height:100%;display:block;touch-action:none;cursor:grab"></canvas>
        ${s.flat && html`<div ref=${this.setFlat} dir="ltr" role="region" aria-label="خريطة الشوارع مع المدارس والطبقات" style="position:absolute;inset:0;z-index:0;isolation:isolate;background:#F2F4F7"></div>`}
        ${s.flat && s.offline && html`<div role="status" style="position:absolute;top:16px;inset-inline-start:16px;max-width:300px;background:#FFFAEB;border:1px solid #FEDF89;border-radius:12px;padding:10px 14px;display:flex;flex-direction:column;gap:8px;align-items:flex-start;font-size:13px;color:#93370D">تعذّر تحميل الشوارع من الإنترنت. الطبقات والمدارس ما زالت ظاهرة وصحيحة.<button type="button" onClick=${function () { self.setState({ flat: false }); }} style=${small}>الخريطة ثلاثية الأبعاد</button></div>`}
        ${s.noGL && !s.flat && html`<div style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;padding:24px;text-align:center;color:#475467;background:#F6F7F9">${ar ? 'الخريطة ثلاثية الأبعاد تحتاج متصفحاً يدعم WebGL.' : 'The 3D map needs a browser with WebGL.'}</div>`}
        ${showControls && html`<div style="position:absolute;top:16px;inset-inline-end:16px;display:flex;flex-direction:column;gap:8px;align-items:flex-end">
          <div style="display:flex;flex-direction:column;background:#fff;border:1px solid #E4E7EC;border-radius:10px;overflow:hidden;box-shadow:0 1px 2px rgba(16,24,40,.06)">
            <button type="button" aria-label=${ar ? 'تكبير' : 'Zoom in'} onClick=${function () { var m = self.flat || self.map; if (m) m.zoom(0.8); }} style="width:40px;height:40px;border:0;border-bottom:1px solid #E4E7EC;background:#fff;font-size:20px;cursor:pointer">+</button>
            <button type="button" aria-label=${ar ? 'تصغير' : 'Zoom out'} onClick=${function () { var m = self.flat || self.map; if (m) m.zoom(1.25); }} style="width:40px;height:40px;border:0;background:#fff;font-size:20px;cursor:pointer">−</button>
          </div>
          ${p.streets && html`<button type="button" aria-pressed=${s.flat} onClick=${function () { self.setState({ flat: !s.flat, offline: false }); }} style=${small + ';border-color:#1F4BFF;color:#1F4BFF'}>${s.flat ? 'خريطة ثلاثية الأبعاد' : 'خريطة الشوارع'}</button>`}
          ${!s.flat && html`<button type="button" onClick=${function () { self.setState({ top: !s.top }); }} style="height:36px;padding:0 12px;border:1px solid #E4E7EC;border-radius:10px;background:#fff;font-size:13px;font-weight:500;cursor:pointer">${s.top ? (ar ? 'منظر مائل' : 'Tilted view') : (ar ? 'منظر من الأعلى' : 'View from above')}</button>`}
          ${!s.flat && html`<button type="button" onClick=${function () { if (self.map) self.map.north(); }} style=${small}><svg ref=${this.setArrow} width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1l4 7H4z" fill="#E5352B"/><path d="M8 15l4-7H4z" fill="#98A2B3"/></svg>${ar ? 'الشمال للأعلى' : 'North up'}</button>`}
          <button type="button" onClick=${function () { var m = self.flat || self.map; if (m) m.home(); }} style=${small}>${ar ? 'المحافظة كاملة' : 'Whole governorate'}</button>
        </div>
        `}
        ${p.help && !s.noGL && html`<div style="position:absolute;bottom:16px;inset-inline-end:16px;max-width:230px;background:rgba(255,255,255,.92);border-radius:8px;padding:6px 10px;font-size:11px;line-height:1.7;color:#475467">${s.flat ? 'تحريك: زر الفأرة الأيسر' : 'تدوير: زر الفأرة الأيسر · تحريك: الزر الأيمن'} · تكبير: <span dir="ltr">Ctrl</span> مع عجلة الفأرة</div>`}
        ${showLegend && html`<div style="position:absolute;bottom:16px;inset-inline-start:16px;max-width:300px;background:rgba(255,255,255,.95);border:1px solid #E4E7EC;border-radius:12px;padding:12px 14px;display:flex;flex-direction:column;gap:8px">
          <span style="font-size:13px;font-weight:600">${bt ? (ar ? 'الأحمر: جريان سطحي محسوب (\u2066Q\u00a0>\u00a00\u2069) مع قابلية مرتفعة أو مرتفعة جدًا للفيضان (FHI)' : 'Red: computed runoff (\u2066Q\u00a0>\u00a00\u2069) with FHI High or Very high') : hz ? (ar ? 'مؤشر خطر الفيضان (FHI)، لا يتغير مع المطر' : 'Flood Hazard Index (FHI), does not change with rain') : (ar ? 'الجريان السطحي المحسوب (مم)' : 'Modelled runoff (mm)')}</span>
          <div style="display:flex;gap:3px">${sw.map(function (x) { return html`<span style="flex:1;display:flex;flex-direction:column;gap:4px"><span style=${'height:8px;border-radius:2px;background:' + x[0]}></span><span style="font-size:11px;color:#475467">${x[1]}</span></span>`; })}</div>
          ${bt && html`<span style="font-size:11px;color:#667085">${ar ? 'للفحص الأولي، وليس إنذار فيضان. ولم يُتحقَّق من هذه النتيجة المركّبة بمقارنتها بأرصاد فيضانات تاريخية.' : 'For a first screening; not a flood warning. This combined result has not been checked against records of historical floods.'}</span>`}
          ${!hz && html`<span style="font-size:11px;color:#667085">${ar ? 'مؤشرات مواقع المدارس:' : 'School pins:'}</span>`}
          ${pk.map(function (x) { return html`<span style="display:flex;align-items:center;gap:8px;font-size:12px;color:#344054"><span style=${'width:10px;height:10px;border-radius:50%;background:' + x[0]}></span>${x[1]}</span>`; })}
        </div>`}
      </div>`;
    }
  }
  window.SaylMap3D = Map3D;
})();
