/* Sayl home page: rainy-window opening, dive from the Earth to Nablus, the 3D map story, the soak test,
   three daily checks, a raindrop's trip and the numbers. Data: /api/map (3D map) and /api/forecast. */
(function () {
  var P = window.htmPreact, html = P.html;
  var COUNTS = null, MAP = null;           // status counts for uniform rain 0..100 mm (SaylModel, same rules as src/screening.py)
  var MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  function day(s) { if (!s) return ''; var p = s.split('-'); return +p[2] + ' ' + MONTHS[+p[1] - 1] + ' ' + p[0]; }
  function mix(a, b, t) { return '#' + [0, 2, 4].map(function (i) { var x = parseInt(a.substr(i, 2), 16), y = parseInt(b.substr(i, 2), 16); return ('0' + Math.round(x + (y - x) * t).toString(16)).slice(-2); }).join(''); }
  function ss(a, b, x) { var t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); }
  // Each number is documented: tests counted with pytest --collect-only (19 Dec); 104,329 and 8,221 in docs/DATABASE.md and
  // docs/SCIENCE_SUMMARY.md; 10 documents and 253 passages in catalogue/layers.yaml.
  var NUMBERS = [['1,630', 'automated tests in the repository, run with pytest (by hand; there is no automatic test service)'], ['104,329', 'distances between schools checked again in QGIS: no difference'],
    ['8,221', 'PCBS census values loaded into the database, all equal to the source'], ['253', 'passages from 10 documents that the assistant can search and cite']];
  function goAgent() { try { sessionStorage.setItem('sayl-wipe', '1'); } catch (e) { } window.location.href = '/app'; }

  class Home extends P.Component {
    constructor(props) {
      super(props);
      var self = this;
      this.state = { phase: 'open', ch: 0, rain: 0, town: 'Nablus', pop: null, noGL: false, soak: null, wipe: false, place: 'the Earth', tiltReady: false, fc: null, H: this.stageH() };
      this.el = {};
      ['root', 'fx', 'journey', 'stage', 'dive', 'rain2', 'h1', 'btns', 'card', 'alt', 'soak', 'trip', 'track', 'tripBar'].forEach(function (n) { self['set_' + n] = function (e) { if (e) self.el[n] = e; }; });
      this.cards = []; this.tanks = [];
      this.cardRef = [0, 1, 2].map(function (i) { return function (e) { if (e) self.cards[i] = e; }; });
      this.tankRef = [0, 1, 2, 3].map(function (i) { return function (e) { if (e) self.tanks[i] = e; }; });
      this.onScroll = function () { if (!self.ticking) { self.ticking = true; requestAnimationFrame(function () { self.ticking = false; self.scrollStep(); }); } };
      this.onResize = function () { self.setState({ H: self.stageH() }); self.scrollStep(); };
    }
    stageH() { return Math.max(560, Math.min(window.innerHeight - 68, 900)); }
    componentDidMount() {
      var self = this, el = this.el;
      window.addEventListener('scroll', this.onScroll, { passive: true });
      window.addEventListener('resize', this.onResize);
      this.rain2 = saylRain(el.rain2, { host: el.stage, intensity: 0.55, level: 0.42, rects: function () {
        var b = el.rain2.getBoundingClientRect(), els = self.state.phase === 'map' ? [el.card] : [el.h1, el.btns];
        return els.filter(function (e) { return e && e.isConnected; }).map(function (e) { var q = e.getBoundingClientRect(); return { x: q.left - b.left, y: q.top - b.top, w: q.width }; });
      } });
      this.soakApi = saylSoak(el.soak, { onChange: function (v) { self.setState({ soak: v }); } });
      this.fx = saylFx(el.root, el.fx, {});
      var texts = NUMBERS.map(function (x) { return x[0]; }), lv = [0.86, 0.8, 0.9, 0.84];
      this.tanks.forEach(function (c, i) { saylTank(c, { text: texts[i], level: lv[i] }); });
      fetch('/api/forecast').then(function (r) { return r.json(); }).then(function (f) { self.setState({ fc: f }); }).catch(function () { self.setState({ fc: { ok: false } }); });
      window.saylMapData().then(function (d) {
        var t = []; for (var R = 0; R <= 100; R++) t.push(SaylModel.counts(R, d.schools));
        COUNTS = t; MAP = d; self.forceUpdate();
      });
      var gl = false; try { var c = document.createElement('canvas'); gl = !!(c.getContext('webgl2') || c.getContext('webgl')); } catch (e) { }
      if (gl && window.THREE) {
        fetch('/static/data/globe.json').then(function (r) { return r.json(); }).then(function (d) { self.dive = saylDive(el.dive, d, { host: el.stage }); self.scrollStep(); }).catch(function () { self.setState({ noGL: true }); });
      } else this.setState({ noGL: true });
      this.scrollStep();
    }
    componentWillUnmount() { window.removeEventListener('scroll', this.onScroll); window.removeEventListener('resize', this.onResize); clearInterval(this.holdT); ['dive', 'rain2', 'fx', 'soakApi'].forEach(function (k) { if (this[k]) this[k].dispose(); }, this); }
    lens() { var H = this.state.H; return { dive: 2.4 * H, ch: 0.9 * H }; }
    applyDive(p) {
      var e = ss(0.12, 1, p);
      if (this.dive) this.dive.set({ progress: p, glass: 1 - Math.min(1, p / 0.25) });
      if (this.rain2) this.rain2.set({ intensity: 0.55 * (1 - p), level: 0.42 * Math.max(0, 1 - p / 0.3) });
      var alt = 6371 * Math.exp(Math.log(2.4) * (1 - e) + Math.log(0.012) * e);
      if (this.el.alt && this.el.alt.isConnected) this.el.alt.textContent = 'altitude ' + Math.round(alt).toLocaleString('en-US') + ' km';
      var place = alt > 3000 ? 'the Earth' : alt > 600 ? 'the Eastern Mediterranean' : alt > 150 ? 'Palestine' : 'Nablus Governorate';
      if (place !== this.state.place) this.setState({ place: place });
    }
    enterMap() {
      var self = this;
      if (this.state.phase === 'map') return;
      this.setState({ phase: 'map', tiltReady: false });
      clearTimeout(this.tt); this.tt = setTimeout(function () { self.setState({ tiltReady: true }); }, 900);
      this.syncRain(this.state.rain, this.state.ch);
    }
    syncRain(r, ch) {
      if (!this.rain2) return;
      var on = ch === 2 || ch === 3, rr = ch === 3 ? (r || 50) : r;
      this.rain2.set({ intensity: on ? Math.min(1, rr / 70) : 0, level: on ? Math.min(1, rr / 100) * 0.9 : 0 });
    }
    setCh(ch, scroll) {
      this.setState({ ch: ch, pop: null }); this.syncRain(this.state.rain, ch);
      if (scroll && this.el.journey) { var L = this.lens(), top = window.scrollY + this.el.journey.getBoundingClientRect().top - 68 + L.dive + ch * L.ch + 2; window.scrollTo({ top: top, behavior: 'smooth' }); }
    }
    scrollStep() {
      var el = this.el, L = this.lens(), self = this;
      if (el.journey) {
        var px = 68 - el.journey.getBoundingClientRect().top;
        if (px < L.dive) {
          var p = Math.max(0, px / L.dive);
          if (p < 0.08) { if (this.state.phase !== 'open') this.setState({ phase: 'open' }); if (this.dive) this.dive.set({ progress: 0, glass: 1 }); if (this.rain2) this.rain2.set({ intensity: 0.55, level: 0.42 }); }
          else { if (this.state.phase !== 'dive') this.setState({ phase: 'dive' }); this.applyDive((p - 0.08) / 0.92); }
        } else {
          if (this.state.phase !== 'map') { if (this.dive) this.dive.set({ progress: 1, glass: 0 }); this.enterMap(); }
          var ch = Math.max(0, Math.min(4, Math.floor((px - L.dive) / L.ch)));
          if (ch !== this.state.ch) this.setCh(ch);
        }
      }
      this.cards.forEach(function (c, i, all) { var nx = all[i + 1]; if (!c || !nx) return; var a = c.getBoundingClientRect(), b = nx.getBoundingClientRect(), k = Math.max(0, Math.min(1, 1 - (b.top - a.top) / Math.max(1, a.height))); c.style.transform = 'scale(' + (1 - 0.06 * k).toFixed(4) + ')'; c.style.opacity = (1 - 0.35 * k).toFixed(3); });
      if (el.trip && el.track) {
        var tr = el.trip.getBoundingClientRect(), span = tr.height - this.tripH(), q = Math.max(0, Math.min(1, (68 - tr.top) / Math.max(1, span)));
        var max = el.track.scrollWidth - el.track.clientWidth; el.track.style.transform = 'translateX(' + (-q * Math.max(0, max)).toFixed(1) + 'px)';
        if (el.tripBar) el.tripBar.style.width = (q * 100).toFixed(1) + '%';
      }
    }
    tripH() { return Math.max(520, Math.min(window.innerHeight - 68, 760)); }
    hold(on) {
      var self = this; clearInterval(this.holdT);
      if (!on) return;
      var t0 = performance.now(), r0 = this.state.rain;            // 18 mm per second of holding, whatever the frame rate
      this.holdT = setInterval(function () { var r = Math.min(100, Math.round(r0 + (performance.now() - t0) / 1000 * 18)); if (r !== self.state.rain) { self.setState({ rain: r }); self.syncRain(r, 2); } if (r >= 100) clearInterval(self.holdT); }, 50);
    }
    render(_, s) {
      var self = this, H = s.H, isMap = s.phase === 'map', ch = s.ch, fc = s.fc, fok = fc && fc.ok;
      var N = MAP ? MAP.schools.length : 323, NC = MAP ? MAP.n_cells.toLocaleString('en-US') : '';
      var fcTitle = !fc ? 'Tomorrow\u2019s forecast.' : !fok ? 'No forecast for tomorrow yet.' : 'Tomorrow\u2019s forecast.';
      var fcAt = fok ? fc.counts.runoff_at_school : 0, fcNear = fok ? fc.counts.runoff_nearby : 0;
      var CH = [
        { t: 'Welcome to Nablus Governorate.', b: 'Every square is 100 m wide' + (NC ? ', ' + NC + ' of them' : '') + '. Every pin is one of its ' + N + ' schools. Drag the map to turn it.' },
        { t: 'Some land is more prone to flooding.', b: 'This is the Flood Hazard Index (FHI) of Shadeed et al. (2019), in five classes. It combines nine factors, among them slope, drainage, mean yearly rainfall, surface cover and population density. It has no date and does not change with the rain.' },
        { t: 'Now you make it rain.', b: 'Press and hold to drop the same rain on every square. Blue squares are where the model computes runoff: rain the ground does not hold. The map does not show where that water flows or how deep it gets.' },
        { t: 'Fly to a town.', b: 'Pick a town, then click any school pin to see what the model computes for its square and the 500 m around it.' },
        { t: fcTitle,
          b: !fc ? 'Loading the forecast\u2026' : !fok ? (fc.text_en || 'No forecast for tomorrow is available yet.') + ' Sayl never shows an older forecast as tomorrow\u2019s.' :
            'Rain forecast for ' + day(fc.forecast_day) + ' (Palestine time, ECMWF model, about 9 km): ' + (fc.rain_min === fc.rain_max ? fc.rain_max + ' mm everywhere' : fc.rain_min + ' to ' + fc.rain_max + ' mm') + '. ' +
            (fcAt + fcNear === 0 ? 'No runoff is computed at any school or within 500 m of one. That is not a guarantee of safety.'
              : 'Runoff is computed at ' + fcAt + ' schools and within 500 m of ' + fcNear + ' more. This does not say that water reaches them.') }
      ];
      var R = ch === 3 ? (s.rain || 50) : ch === 2 ? s.rain : 0;
      var C0 = { runoff_at_school: 0, runoff_nearby: 0, no_modelled_runoff: N, insufficient_data: 0 };
      var cnt = ch === 4 ? (fok ? fc.counts : C0) : (COUNTS ? COUNTS[Math.max(0, Math.min(100, Math.floor(R)))] : C0);
      var storm = (ch === 2 || ch === 3) ? Math.min(1, R / 90) : 0;
      var TOWNS = [['Nablus', 'Nablus city'], ['Beita', 'Beita'], ['Huwwara', 'Huwwara'], ['\u2018Aqrab\u0101', 'Aqraba']];
      var pop = s.pop, T = MAP ? MAP.text : null, KEY = { 2: 'runoff_at_school', 1: 'runoff_nearby', 0: 'no_modelled_runoff', '-1': 'insufficient_data' };
      var rNow = ch === 4 && fok ? null : R, popKey = pop ? KEY[pop.status] : 'no_modelled_runoff', popF = pop && ch === 4 && fok ? fc.schools[pop.id] : null;
      var STC = { no_modelled_runoff: ['#F2F4F7', '#344054'], runoff_nearby: ['#FFF6ED', '#C4320A'], runoff_at_school: ['#FEF3F2', '#D92D20'], insufficient_data: ['#F2F4F7', '#475467'] };
      var stText = function (k) { return T ? T.status[k].en : k; }, fhiText = function (k) { return T && T.fhi_class[String(k)] ? T.fhi_class[String(k)].en : 'no data'; };
      var soak = (s.soak || [{ P: 0, Q: 0, ia: 33.9 }, { P: 0, Q: 0, ia: 9 }, { P: 0, Q: 0, ia: 1 }]).map(function (v) { var run = v.Q > 0.05; return { P: v.P.toFixed(0), S: (v.P - v.Q).toFixed(0), Q: v.Q.toFixed(1), ia: v.ia.toFixed(0), pill: v.P < 0.5 ? 'No rain yet' : run ? 'Runoff' : 'All held by the ground', bg: run ? '#1F4BFF' : v.P < 0.5 ? '#F2F4F7' : '#ECFDF3', fg: run ? '#FFFFFF' : v.P < 0.5 ? '#475467' : '#067647' }; });
      var L = this.lens(), Map3D = window.SaylMap3D;
      var cards = [
        { n: '01 \u00b7 THE GROUND', t: 'How much rain can the ground hold?', b: 'Soil holds rain. Rock, roofs and roads hold little. For every 100 m square the published data give how many millimetres it holds before runoff starts.', bg: '#FFFFFF', fg: '#0B0D12', art: '#F2F5FF', i: 0 },
        { n: '02 \u00b7 THE RAIN', t: 'How much rain is forecast for tomorrow?', b: 'Sayl uses the total rain forecast for tomorrow, from midnight to midnight Palestine time, from the European ECMWF model (points about 9 km apart). Where the hourly update is installed, a new model run is checked for every hour. An older forecast is never shown as tomorrow\u2019s.', bg: '#1F4BFF', fg: '#FFFFFF', art: 'rgba(255,255,255,.14)', i: 1 },
        { n: '03 \u00b7 THE SCHOOLS', t: 'Is runoff computed at or near a school?', b: 'Sayl looks at the square under each school and the 500 m around it, and shows the result next to the Flood Hazard Index. It does not say whether water reaches the school or how deep it would be.', bg: '#0B0D12', fg: '#FFFFFF', art: '#F6F7F9', i: 2 }
      ];
      var ART = [
        html`<svg width="220" height="170" viewBox="0 0 220 170" aria-hidden="true"><rect x="10" y="70" width="200" height="90" rx="10" fill="#E7D3B3"/><rect x="10" y="70" width="200" height="12" rx="4" fill="#7BA05B"/><rect x="10" y="88" width="200" height="34" fill="#1F4BFF" opacity=".28"/><path d="M60 20v26M90 10v30M120 22v24M150 12v28" stroke="#1F4BFF" stroke-width="3" stroke-linecap="round"/></svg>`,
        html`<svg width="220" height="170" viewBox="0 0 220 170" aria-hidden="true"><path d="M60 100a28 28 0 0 1 4-56 38 38 0 0 1 72 8 24 24 0 0 1 4 48z" fill="#fff"/><path d="M70 120l-6 14M100 120l-6 14M130 120l-6 14" stroke="#fff" stroke-width="4" stroke-linecap="round"/><text x="150" y="160" font-family="Geist Mono, monospace" font-size="15" fill="#fff">tomorrow</text></svg>`,
        html`<svg width="220" height="170" viewBox="0 0 220 170" aria-hidden="true"><circle cx="110" cy="95" r="62" fill="none" stroke="#1F4BFF" stroke-width="2" stroke-dasharray="5 6"/><path d="M84 112V88l26-16 26 16v24zM102 112v-14h16v14" fill="#fff" stroke="#0B0D12" stroke-width="3" stroke-linejoin="round"/><text x="150" y="40" font-family="Geist Mono, monospace" font-size="14" fill="#1F4BFF">500 m</text></svg>`
      ];
      var trip = [
        { n: '01 \u00b7 CLOUD', t: 'Rain is forecast', b: 'The forecast gives tomorrow\u2019s rain total, in mm, for each square.', d: 'M30 60a16 16 0 0 1 3-31 22 22 0 0 1 42 4 14 14 0 0 1 3 27z', o: 1 },
        { n: '02 \u00b7 GROUND', t: 'The ground holds the first rain', b: 'Soil, plants and small dips hold the first millimetres (Ia). No runoff yet.', d: 'M14 80h92M14 92h92M14 104h92', o: 0.7 },
        { n: '03 \u00b7 RUNOFF', t: 'Part of the rest runs off', b: 'Above Ia, part of the extra rain becomes runoff. The ground still keeps some of it.', d: 'M10 84c14-8 26-8 40 0s26 8 40 0 20-6 20-6', o: 0.5 },
        { n: '04 \u00b7 SCHOOL', t: 'Sayl reports a status', b: 'Runoff computed at the school, within 500 m, or not at all. Where the water then flows is not modelled.', d: 'M36 104V70l24-16 24 16v34zM52 104V88h16v16', o: 0.3 }
      ];
      var tanks = NUMBERS.map(function (x) { return x[1]; });
      var openAgent = function () { self.setState({ wipe: true }); setTimeout(goAgent, 600); };
      var btn = 'height:42px;padding:0 14px;border-radius:10px;border:1px solid #D0D5DD;background:#fff;font-weight:500;cursor:pointer';
      return html`<div ref=${this.set_root} style="position:relative;font-family:Geist,Inter,system-ui,sans-serif;font-size:16px;line-height:1.55">
<canvas ref=${this.set_fx} aria-hidden="true" style="position:fixed;inset:0;width:100vw;height:100vh;pointer-events:none;z-index:85"></canvas>
<header style="position:sticky;top:0;z-index:40;height:68px;background:rgba(255,255,255,.88);backdrop-filter:blur(12px);border-bottom:1px solid #EEF0F3">
 <div style="max-width:1320px;margin:0 auto;padding:0 32px;height:68px;display:flex;align-items:center;gap:36px">
  <a href="#journey" style="display:flex;align-items:center;gap:10px;color:#0B0D12"><svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true"><rect width="28" height="28" rx="8" fill="#1F4BFF"/><path d="M9 6v6M14 5v7M19 6v6" stroke="#fff" stroke-width="2" stroke-linecap="round"/><path d="M5 18c3-2.5 6-2.5 9 0s6 2.5 9 0" stroke="#fff" stroke-width="2" fill="none" stroke-linecap="round"/></svg><span style="font-weight:700;font-size:20px;letter-spacing:-.02em">Sayl</span><span style="font-family:'IBM Plex Sans Arabic',sans-serif;font-weight:600;font-size:17px;color:#1F4BFF">سَيل</span></a>
  <nav aria-label="Main" style="display:flex;gap:28px;font-size:15px"><a href="#journey" style="color:#475467">The map</a><a href="#soak" style="color:#475467">How it works</a><a href="#numbers" style="color:#475467">Checks</a></nav>
  <div style="flex:1"></div>
  <button type="button" data-magnetic="1" onClick=${openAgent} style="height:42px;padding:0 18px;border-radius:10px;border:0;background:#0B0D12;color:#fff;font-weight:500;font-size:15px;cursor:pointer">Ask Sayl</button>
 </div>
</header>

<section id="journey" ref=${this.set_journey} style=${'position:relative;height:' + (H + L.dive + 5 * L.ch) + 'px'}>
 <div ref=${this.set_stage} class="sky" style=${'position:sticky;top:68px;height:' + H + 'px;overflow:hidden;background-color:' + mix('FFFFFF', '1B2436', storm)}>
  <canvas ref=${this.set_dive} role="img" aria-label="The Earth seen through a rainy window" class="fade" style=${'position:absolute;inset:0;width:100%;height:100%;display:block;opacity:' + (isMap || s.noGL ? 0 : 1)}></canvas>
  <div class="fade" style=${'position:absolute;inset:0;opacity:' + (isMap ? 1 : 0) + ';pointer-events:' + (isMap ? 'auto' : 'none')}>
   <${Map3D} rain=${R} mode=${ch === 1 ? 'hazard' : 'runoff'} lang="en" h=${H + 'px'} view=${isMap && s.tiltReady ? 'tilt' : 'north'} fly=${ch === 3 ? s.town : ''} forecast=${ch === 4 && fok ? fc : null} onPick=${function (x) { self.setState({ pop: x || null }); }} legend=${false} controls=${isMap} autorotate=${ch === 0 || ch === 1} />
  </div>
  <canvas ref=${this.set_rain2} aria-hidden="true" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none"></canvas>

  ${s.phase === 'open' && html`<div style="position:absolute;inset:0;display:flex;align-items:center;pointer-events:none">
   <div style="max-width:1320px;width:100%;margin:0 auto;padding:0 32px 120px;box-sizing:border-box">
    <div style="max-width:640px;display:flex;flex-direction:column;gap:22px;pointer-events:auto">
     <span style="align-self:flex-start;display:inline-flex;align-items:center;gap:8px;height:32px;padding:0 14px;border-radius:16px;background:rgba(255,255,255,.9);border:1px solid #E4E7EC;color:#344054;font-size:14px">${s.noGL ? 'Scroll down to start' : 'Move your mouse to wipe the glass'}</span>
     <h1 ref=${this.set_h1} style="margin:0;font-weight:600;font-size:clamp(44px,6vw,76px);line-height:1;letter-spacing:-.04em;text-shadow:0 2px 24px rgba(255,255,255,.9)">See where rain turns into runoff around each school.</h1>
     <p lang="ar" dir="rtl" style="margin:0;font-family:'IBM Plex Sans Arabic',sans-serif;font-size:22px;font-weight:600;color:#1F4BFF;text-align:left">اعرف أين يتحوّل المطر إلى جريان سطحي حول كل مدرسة.</p>
     <p style="margin:0;font-size:15px;color:#344054;max-width:560px;text-shadow:0 1px 12px rgba(255,255,255,.9)">A screening tool for the ${MAP ? MAP.schools.length : 323} schools of Nablus Governorate. Not a flood forecast and not a warning.</p>
     <div ref=${this.set_btns} style="display:flex;gap:12px;flex-wrap:wrap">
      <button type="button" data-magnetic="1" onClick=${function () { var r = self.el.journey.getBoundingClientRect(); window.scrollTo({ top: window.scrollY + r.top - 68 + L.dive + 2, behavior: 'smooth' }); }} style="height:54px;padding:0 26px;border-radius:14px;border:0;background:#1F4BFF;color:#fff;font-weight:600;font-size:16px;cursor:pointer;box-shadow:0 10px 24px -10px rgba(31,75,255,.7)">Dive into Nablus</button>
      <button type="button" data-magnetic="1" onClick=${openAgent} style="height:54px;padding:0 24px;border-radius:14px;border:1px solid #D0D5DD;background:rgba(255,255,255,.92);font-weight:500;font-size:16px;cursor:pointer">Check a school</button>
     </div>
    </div>
   </div>
  </div>`}

  ${s.phase === 'dive' && html`<div style="position:absolute;left:32px;bottom:32px;display:flex;flex-direction:column;gap:4px;padding:14px 18px;border-radius:14px;background:rgba(255,255,255,.9);border:1px solid #E4E7EC">
   <span style="font-family:'Geist Mono',monospace;font-size:12px;color:#667085">FLYING TO</span>
   <span style="font-size:22px;font-weight:600;letter-spacing:-.02em">${s.place}</span>
   <span ref=${this.set_alt} style="font-family:'Geist Mono',monospace;font-size:13px;color:#1F4BFF;min-height:18px"></span>
  </div>`}

  ${isMap && html`<div ref=${this.set_card} data-tilt="1" style="position:absolute;left:32px;top:32px;width:400px;max-width:calc(100% - 64px);background:#fff;border:1px solid #E4E7EC;border-radius:22px;box-shadow:0 24px 48px -20px rgba(16,24,40,.35);padding:26px;display:flex;flex-direction:column;gap:16px;box-sizing:border-box">
   <div style="display:flex;align-items:center;gap:10px"><span style="font-family:'Geist Mono',monospace;font-size:12px;color:#1F4BFF">STEP ${ch + 1} / 5</span>
    <div style="flex:1;display:flex;gap:4px">${CH.map(function (c, i) { return html`<button type="button" aria-label=${c.t} onClick=${function () { self.setCh(i, true); }} style="flex:1;height:20px;border:0;padding:0;background:transparent;cursor:pointer;display:flex;align-items:center"><span style=${'display:block;width:100%;height:4px;border-radius:2px;background:' + (i <= ch ? '#1F4BFF' : '#E4E7EC')}></span></button>`; })}</div></div>
   <h2 style="margin:0;font-weight:600;font-size:34px;line-height:1.08;letter-spacing:-.03em">${CH[ch].t}</h2>
   <p style="margin:0;font-size:16px;color:#475467">${CH[ch].b}</p>
   ${ch === 2 && html`<div style="display:flex;align-items:center;gap:12px">
    <button class="hold" type="button" onPointerDown=${function (e) { try { e.currentTarget.setPointerCapture(e.pointerId); } catch (x) { } self.hold(true); }} onPointerUp=${function () { self.hold(false); }} onPointerCancel=${function () { self.hold(false); }} onKeyDown=${function (e) { if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) { e.preventDefault(); self.hold(true); } }} onKeyUp=${function () { self.hold(false); }} style="position:relative;overflow:hidden;flex:1;height:64px;border:0;border-radius:16px;background:#0B0D12;color:#fff;font-weight:600;font-size:17px;cursor:pointer;touch-action:none">
     <span style=${'position:absolute;left:0;top:0;bottom:0;width:' + s.rain + '%;background:#1F4BFF'}></span><span style="position:relative">${s.rain > 0 ? 'Hold to rain \u00b7 ' + s.rain + ' mm' : 'Press and hold to rain'}</span></button>
    <button type="button" onClick=${function () { self.hold(false); self.setState({ rain: 0 }); self.syncRain(0, 2); }} style="height:64px;padding:0 16px;border-radius:16px;border:1px solid #D0D5DD;background:#fff;font-weight:500;cursor:pointer">Reset</button></div>`}
   ${ch === 3 && html`<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px">${TOWNS.map(function (t) { var on = s.town === t[0]; return html`<button type="button" data-magnetic="1" aria-pressed=${on} onClick=${function () { self.setState({ town: t[0], pop: null }); }} style=${'height:46px;border-radius:12px;border:1px solid ' + (on ? '#1F4BFF' : '#D0D5DD') + ';background:' + (on ? '#1F4BFF' : '#fff') + ';color:' + (on ? '#fff' : '#0B0D12') + ';font-weight:500;cursor:pointer'}>${t[1]}</button>`; })}</div>`}
   ${ch >= 2 && html`<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px">
    <div style="border-radius:12px;background:#FEF3F2;padding:10px 12px"><div style="font-size:26px;font-weight:600;color:#D92D20">${cnt.runoff_at_school}</div><div style="font-size:12px;color:#7A271A">runoff at the school</div></div>
    <div style="border-radius:12px;background:#FFF6ED;padding:10px 12px"><div style="font-size:26px;font-weight:600;color:#C4320A">${cnt.runoff_nearby}</div><div style="font-size:12px;color:#7E2410">runoff within 500 m</div></div>
    <div style="border-radius:12px;background:#F2F4F7;padding:10px 12px"><div style="font-size:26px;font-weight:600">${cnt.no_modelled_runoff}</div><div style="font-size:12px;color:#344054">none within 500 m</div></div></div>
   ${cnt.insufficient_data > 0 && html`<span style="font-size:12px;color:#475467">${cnt.insufficient_data} schools: not enough data.</span>`}
   <span style="font-size:12px;color:#667085">Computed runoff does not mean water reaches a school. No runoff is not a guarantee of safety.</span>`}
   <div style="display:flex;gap:8px;align-items:center">
    <button type="button" onClick=${function () { self.setCh(Math.max(0, ch - 1), true); }} style=${btn}>Back</button>
    <button type="button" data-magnetic="1" onClick=${function () { self.setCh(ch === 4 ? 0 : ch + 1, true); }} style="height:42px;padding:0 18px;border-radius:10px;border:0;background:#1F4BFF;color:#fff;font-weight:500;cursor:pointer">${ch === 4 ? 'Start again' : 'Next'}</button>
    <div style="flex:1"></div>
    <button type="button" onClick=${function () { self.el.journey.scrollIntoView({ behavior: 'smooth' }); }} style="height:42px;padding:0 8px;border:0;background:transparent;color:#475467;font-size:14px;cursor:pointer;text-decoration:underline">Replay the dive</button>
   </div>
  </div>
  <div style="position:absolute;left:32px;bottom:32px;display:flex;flex-direction:column;gap:8px;padding:14px 16px;border-radius:16px;background:rgba(255,255,255,.94);border:1px solid #E4E7EC;font-size:13px;color:#344054">
   <span style="font-weight:600;color:#0B0D12">${ch === 1 ? 'Flood Hazard Index (FHI)' : ch === 4 ? 'Modelled runoff, tomorrow' : 'Modelled runoff (mm)'}</span>
   <div style="display:flex;gap:3px;width:260px">${(ch === 1 ? [['#D3DFEC', fhiText(1)], ['#A9C2E0', fhiText(2)], ['#F6D77A', fhiText(3)], ['#F5AB63', fhiText(4)], ['#E5352B', fhiText(5)]] : [['#C4CCD8', 'none'], ['#9DB7FF', 'a little'], ['#1F4BFF', 'more']]).map(function (l) { return html`<span style="flex:1;display:flex;flex-direction:column;gap:3px"><span style=${'height:8px;border-radius:2px;background:' + l[0]}></span><span style="font-size:11px;color:#475467">${l[1]}</span></span>`; })}</div>
   ${ch !== 1 && html`<span style="display:flex;flex-wrap:wrap;gap:4px 12px;font-size:12px;max-width:260px"><span style="display:flex;align-items:center;gap:5px"><span style="width:9px;height:9px;border-radius:50%;background:#E5352B"></span>at the school</span><span style="display:flex;align-items:center;gap:5px"><span style="width:9px;height:9px;border-radius:50%;background:#EF8A3B"></span>within 500 m</span><span style="display:flex;align-items:center;gap:5px"><span style="width:9px;height:9px;border-radius:50%;background:#0B0D12"></span>none within 500 m</span></span>`}
  </div>
  ${pop && html`<div role="dialog" aria-label="School" style=${'position:absolute;left:' + Math.max(160, pop.x) + 'px;top:' + Math.max(260, pop.y) + 'px;width:290px;transform:translate(-50%,calc(-100% - 18px));background:#fff;border-radius:18px;box-shadow:0 24px 48px -16px rgba(16,24,40,.4);border:1px solid #E4E7EC;padding:16px 18px;display:flex;flex-direction:column;gap:10px;z-index:5'}>
   <div style="display:flex;align-items:flex-start;gap:10px"><div style="flex:1"><div dir="rtl" lang="ar" style="font-family:'IBM Plex Sans Arabic',sans-serif;font-weight:600;font-size:17px;text-align:left">${pop.ar}</div><div style="font-family:'Geist Mono',monospace;font-size:11px;color:#667085">${pop.id}</div></div><button type="button" aria-label="Close" onClick=${function () { self.setState({ pop: null }); }} style="width:32px;height:32px;border-radius:8px;border:0;background:#F2F4F7;cursor:pointer;font-size:16px">×</button></div>
   <div style=${'border-radius:12px;padding:10px 12px;font-weight:600;background:' + STC[popKey][0] + ';color:' + STC[popKey][1]}>${stText(popKey)}<span style="font-weight:400">${rNow != null ? ' \u00b7 ' + rNow + ' mm on every square' : ' \u00b7 tomorrow\u2019s forecast'}</span></div>
   <div style="font-size:14px;color:#344054">${popF && popF.R != null ? html`Forecast rain here <b>${popF.R} mm</b>${popF.Q > 0 ? html`, modelled runoff <b>${popF.Q_en}</b>` : ''}. ` : ''}The model computes runoff in this square once the rain passes <b>${pop.ia != null ? pop.ia.toFixed(1) : '?'} mm</b>. Flood Hazard Index (long-term): <b>${fhiText(pop.k)}</b>.</div>
  </div>`}`}
 </div>
</section>

<section id="soak" data-zoomout="1" style="position:relative;z-index:2;background:#F6F7F9;border-top:1px solid #EEF0F3">
 <div style="max-width:1240px;margin:0 auto;padding:104px 32px;display:flex;flex-direction:column;gap:36px">
  <div style="display:flex;flex-wrap:wrap;gap:24px 64px;align-items:flex-end;justify-content:space-between">
   <div style="display:flex;flex-direction:column;gap:12px;max-width:680px"><span style="font-size:15px;font-weight:500;color:#1F4BFF">Try it</span><h2 style="margin:0;font-weight:600;font-size:clamp(36px,4.5vw,52px);line-height:1.04;letter-spacing:-.035em">Why does rain run off some ground and not other ground?</h2></div>
   <p style="margin:0;max-width:380px;font-size:17px;color:#475467">Drag the cloud over each kind of ground and watch what the rain does.</p>
  </div>
  <div style="background:#fff;border:1px solid #E4E7EC;border-radius:28px;padding:12px;box-shadow:0 30px 60px -40px rgba(16,24,40,.3)">
   <canvas ref=${this.set_soak} role="img" aria-label="A cloud you can drag over soil, rock and a road. Rain soaks into soil but runs off the road." style="display:block;width:100%;height:440px;touch-action:none"></canvas>
   <div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;padding:8px 24px 16px">${soak.map(function (g) { return html`<div style="display:flex;flex-direction:column;gap:6px"><span style=${'align-self:flex-start;font-size:13px;font-weight:600;padding:3px 10px;border-radius:12px;background:' + g.bg + ';color:' + g.fg}>${g.pill}</span><span style="font-size:14px;color:#475467">Rain <b style="color:#0B0D12">${g.P} mm</b> \u00b7 held <b style="color:#0B0D12">${g.S} mm</b> \u00b7 runoff <b style="color:#1F4BFF">${g.Q} mm</b></span><span style="font-size:13px;color:#667085">Runoff starts after ${g.ia} mm (Ia)</span></div>`; })}</div>
  </div>
  <div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap"><button type="button" onClick=${function () { if (self.soakApi) self.soakApi.reset(); }} style=${btn}>Start again</button><span style="font-size:14px;color:#667085">Illustration with example values, not measurements from Nablus. Sayl applies the same equation to every 100 m square, with the published ground data.</span></div>
 </div>
</section>

<section id="steps" data-zoomout="1" style="position:relative;z-index:3;background:#fff;border-top:1px solid #EEF0F3">
 <div style="max-width:1240px;margin:0 auto;padding:104px 32px 64px;display:flex;flex-direction:column;gap:40px">
  <div style="display:flex;flex-direction:column;gap:12px;max-width:720px"><span style="font-size:15px;font-weight:500;color:#1F4BFF">How it works</span><h2 style="margin:0;font-weight:600;font-size:clamp(36px,4.5vw,52px);line-height:1.04;letter-spacing:-.035em">From tomorrow\u2019s rain to each school, in three steps.</h2></div>
  <div style="display:flex;flex-direction:column;gap:24px">${cards.map(function (c, i) { return html`<div ref=${self.cardRef[i]} style=${'position:sticky;top:' + (100 + i * 28) + 'px;transform-origin:50% 0'}>
   <div data-tilt="1" style=${'min-height:340px;border-radius:28px;background:' + c.bg + ';color:' + c.fg + ';padding:44px;box-sizing:border-box;display:flex;flex-wrap:wrap;gap:32px;align-items:center;box-shadow:0 30px 60px -30px rgba(16,24,40,.35)'}>
    <div style="flex:1 1 380px;display:flex;flex-direction:column;gap:14px"><span style="font-family:'Geist Mono',monospace;font-size:14px;opacity:.7">${c.n}</span><h3 style="margin:0;font-size:40px;font-weight:600;letter-spacing:-.03em;line-height:1.05">${c.t}</h3><p style="margin:0;font-size:18px;opacity:.85;max-width:520px">${c.b}</p></div>
    <div style=${'flex:0 1 300px;height:240px;border-radius:20px;background:' + c.art + ';display:flex;align-items:center;justify-content:center'}>${ART[c.i]}</div>
   </div></div>`; })}</div>
 </div>
</section>

<section id="trip" ref=${this.set_trip} style=${'position:relative;z-index:4;height:' + (this.tripH() + 2.2 * window.innerHeight) + 'px;background:#0E1B3D;color:#fff'}>
 <div style=${'position:sticky;top:68px;height:' + this.tripH() + 'px;overflow:hidden;display:flex;flex-direction:column;justify-content:center;gap:28px'}>
  <div style="max-width:1240px;width:100%;margin:0 auto;padding:0 32px;box-sizing:border-box;display:flex;justify-content:space-between;align-items:flex-end;gap:24px;flex-wrap:wrap"><h2 style="margin:0;font-weight:600;font-size:clamp(36px,4.5vw,52px);line-height:1.04;letter-spacing:-.035em">From a raindrop to a school\u2019s status.</h2><span style="font-size:15px;color:#AFC0E6">Keep scrolling: the drop moves sideways.</span></div>
  <div ref=${this.set_track} style="display:flex;gap:24px;padding:0 32px;width:max-content;will-change:transform">${trip.map(function (t) { return html`<div data-tilt="1" style="flex:0 0 560px;height:360px;box-sizing:border-box;border-radius:26px;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.14);padding:30px;display:flex;flex-direction:column;justify-content:space-between">
   <span style="font-family:'Geist Mono',monospace;font-size:13px;color:#8FA9FF">${t.n}</span>
   <div style="height:120px;display:flex;align-items:center;justify-content:center"><svg width="120" height="120" viewBox="0 0 120 120" aria-hidden="true"><path d=${t.d} fill="none" stroke="#8FA9FF" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/><path d="M60 22c10 14 16 24 16 33a16 16 0 0 1-32 0c0-9 6-19 16-33z" fill="#1F4BFF" opacity=${t.o}/></svg></div>
   <div style="display:flex;flex-direction:column;gap:8px"><span style="font-size:26px;font-weight:600;letter-spacing:-.02em">${t.t}</span><span style="font-size:16px;color:#C9D5F2">${t.b}</span></div></div>`; })}</div>
  <div style="max-width:1240px;width:100%;margin:0 auto;padding:0 32px;box-sizing:border-box"><div style="height:4px;border-radius:2px;background:rgba(255,255,255,.15);overflow:hidden"><div ref=${this.set_tripBar} style="height:100%;width:0;background:#5B7BFF"></div></div></div>
 </div>
</section>

<section id="numbers" style="position:relative;z-index:5;background:#0B0D12;color:#fff">
 <div style="max-width:1240px;margin:0 auto;padding:104px 32px;display:flex;flex-direction:column;gap:44px">
  <div style="display:flex;flex-direction:column;gap:12px"><span style="font-size:15px;font-weight:500;color:#8FA9FF">Checks</span><h2 style="margin:0;font-weight:600;font-size:clamp(36px,4.5vw,52px);line-height:1.04;letter-spacing:-.035em">Built carefully. Checked twice.</h2><span style="font-size:16px;color:#98A2B3">Hover a number to make the water move.</span></div>
  <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(440px,1fr));gap:36px 48px">${tanks.map(function (t, i) { return html`<div style="display:flex;flex-direction:column;gap:6px;border-top:1px solid #1F2430;padding-top:18px"><canvas ref=${self.tankRef[i]} role="img" aria-label=${NUMBERS[i][0] + ' ' + t} style="display:block;width:100%;height:130px"></canvas><span style="font-size:16px;color:#98A2B3">${t}</span></div>`; })}</div>
 </div>
</section>

<footer style="position:relative;z-index:5;background:#fff">
 <div style="max-width:1240px;margin:0 auto;padding:80px 32px 56px;display:flex;flex-wrap:wrap;gap:40px;align-items:center;justify-content:space-between">
  <div style="display:flex;flex-direction:column;gap:14px;max-width:620px"><h2 style="margin:0;font-weight:600;font-size:44px;line-height:1.05;letter-spacing:-.03em">Have a question about a school? Ask Sayl in Arabic.</h2><span style="font-size:15px;color:#667085">Basmala Shtayeh and Zaina Abdalhaq \u00b7 An-Najah National University \u00b7 2026. A screening tool: not a flood forecast and not a warning. No computed runoff is not a guarantee of safety. Data: Shadeed et al. (2019), ECMWF, Ministry of Education (2015), PCBS, COD-AB, GeoNames, Natural Earth.</span></div>
  <button type="button" data-magnetic="1" onClick=${openAgent} style="height:60px;padding:0 30px;border-radius:16px;border:0;background:#1F4BFF;color:#fff;font-weight:600;font-size:17px;cursor:pointer">Open the assistant</button>
 </div>
</footer>

<button class="launch" type="button" onClick=${openAgent} aria-label="Ask Sayl" style="position:fixed;right:28px;bottom:28px;z-index:60;width:66px;height:66px;border-radius:50%;border:0;padding:0;background:#1F4BFF;box-shadow:0 14px 30px -10px rgba(31,75,255,.8);cursor:pointer;display:flex;align-items:center;justify-content:center">
 <svg width="28" height="30" viewBox="0 0 28 30" aria-hidden="true"><path d="M14 2c7 9 11 15 11 20a11 11 0 0 1-22 0c0-5 4-11 11-20z" fill="#fff"/><circle cx="10" cy="21" r="2" fill="#1F4BFF"/><circle cx="18" cy="21" r="2" fill="#1F4BFF"/></svg>
 <span class="tip" style="position:absolute;right:78px;white-space:nowrap;height:38px;display:flex;align-items:center;padding:0 14px;border-radius:19px;background:#0B0D12;color:#fff;font-size:14px;font-weight:500;opacity:0;transform:translateX(8px);transition:opacity .2s,transform .2s;pointer-events:none">Ask Sayl about a school</span>
</button>
<div class="wipe" aria-hidden="true" style=${'clip-path:circle(' + (s.wipe ? '160%' : '0%') + ' at calc(100% - 61px) calc(100% - 61px))'}></div>
</div>`;
    }
  }
  P.render(html`<${Home} />`, document.getElementById('root'));
})();
