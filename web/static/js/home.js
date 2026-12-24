/* Sayl home page (Arabic, right to left): rainy-window opening, dive from the Earth to Nablus, the 3D map story,
   the soil panel, how it works, a raindrop's trip and the checks. Data: /api/map (3D map) and /api/forecast.
   No sentence tells the visitor how to use the page: every control says what it does. */
(function () {
  var P = window.htmPreact, html = P.html;
  var COUNTS = null, BOTHC = null, MAP = null;           // status counts for uniform rain 0..100 mm (SaylModel, same rules as src/screening.py)
  var MONTHS = ['كانون الثاني', 'شباط', 'آذار', 'نيسان', 'أيار', 'حزيران', 'تموز', 'آب', 'أيلول', 'تشرين الأول', 'تشرين الثاني', 'كانون الأول'];
  function day(s) { if (!s) return ''; var p = s.split('-'); return +p[2] + ' ' + MONTHS[+p[1] - 1] + ' ' + p[0]; }
  function mix(a, b, t) { return '#' + [0, 2, 4].map(function (i) { var x = parseInt(a.substr(i, 2), 16), y = parseInt(b.substr(i, 2), 16); return ('0' + Math.round(x + (y - x) * t).toString(16)).slice(-2); }).join(''); }
  function ss(a, b, x) { var t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); }
  var TOWNS = [['Nablus', 'نابلس'], ['Beita', 'بيتا'], ['Huwwara', 'حوارة'], ['\u2018Aqrab\u0101', 'عقربا']];
  var PRESETS = [0, 10, 25, 50, 80];
  var GROUNDS = ['تربة وحقول', 'سفح صخري', 'أسطح وطرق'];
  function goAgent() { try { sessionStorage.setItem('sayl-wipe', '1'); } catch (e) { } window.location.href = '/app'; }

  class Home extends P.Component {
    constructor(props) {
      super(props);
      var self = this;
      this.state = { phase: 'open', ch: 0, rain: 0, town: 'Nablus', pop: null, noGL: false, soak: null, soakOn: false, wipe: false, place: 'الأرض', tiltReady: false, fc: null, H: this.stageH() };
      this.el = {};
      ['root', 'journey', 'stage', 'dive', 'rain2', 'h1', 'btns', 'card', 'alt', 'soak', 'trip', 'track', 'tripBar'].forEach(function (n) { self['set_' + n] = function (e) { if (e) self.el[n] = e; }; });
      this.set_alt = function (e) { if (e) { self.el.alt = e; if (self.altText) e.textContent = self.altText; } };
      this.cards = [];
      this.cardRef = [0, 1, 2].map(function (i) { return function (e) { if (e) self.cards[i] = e; }; });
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
      this.soakApi = saylSoak(el.soak, { names: GROUNDS, rtl: true, onChange: function (v) { self.setState({ soak: v }); }, onStop: function () { self.setState({ soakOn: false }); } });
      this.fx = saylFx(el.root);
      fetch('/api/forecast').then(function (r) { return r.json(); }).then(function (f) { self.setState({ fc: f }); }).catch(function () { self.setState({ fc: { ok: false } }); });
      window.saylMapData().then(function (d) {
        var t = [], b = []; for (var R = 0; R <= 100; R++) { t.push(SaylModel.counts(R, d.schools)); b.push(SaylModel.bothCounts((function (r) { return function (sc) { return SaylModel.status(r, sc); }; })(R), d.schools)); }
        COUNTS = t; BOTHC = b; MAP = d; self.forceUpdate();
      });
      var gl = false; try { var c = document.createElement('canvas'); gl = !!(c.getContext('webgl2') || c.getContext('webgl')); } catch (e) { }
      if (gl && window.THREE) {
        fetch('/static/data/globe.json').then(function (r) { return r.json(); }).then(function (d) { self.dive = saylDive(el.dive, d, { host: el.stage }); self.scrollStep(); self.restGlobe(); }).catch(function () { self.setState({ noGL: true }); });
      } else this.setState({ noGL: true });
      this.scrollStep();
    }
    componentWillUnmount() { window.removeEventListener('scroll', this.onScroll); window.removeEventListener('resize', this.onResize); ['dive', 'rain2', 'fx', 'soakApi'].forEach(function (k) { if (this[k]) this[k].dispose(); }, this); }
    lens() { var H = this.state.H; return { dive: 2.4 * H, ch: 0.9 * H }; }
    applyDive(p) {
      var e = ss(0.12, 1, p);
      if (this.dive) this.dive.set({ progress: p, glass: 1 - Math.min(1, p / 0.25) });
      if (this.rain2) this.rain2.set({ intensity: 0.55 * (1 - p), level: 0.42 * Math.max(0, 1 - p / 0.3) });
      var alt = 6371 * Math.exp(Math.log(2.4) * (1 - e) + Math.log(0.012) * e);
      this.altText = 'الارتفاع ' + Math.round(alt).toLocaleString('en-US') + ' كم';
      if (this.el.alt && this.el.alt.isConnected) this.el.alt.textContent = this.altText;
      var place = alt > 3000 ? 'الأرض' : alt > 600 ? 'شرق البحر المتوسط' : alt > 150 ? 'فلسطين' : 'محافظة نابلس';
      if (place !== this.state.place) this.setState({ place: place });
    }
    restGlobe() {                                        // the globe is behind the map: stop drawing it once it has faded out
      var self = this, on = this.state.phase === 'map'; clearTimeout(this.gt);
      if (!on) { if (this.dive) this.dive.pause(false); return; }
      this.gt = setTimeout(function () { if (self.dive && self.state.phase === 'map') self.dive.pause(true); }, 800);
    }
    componentDidUpdate(_, prev) { if (prev.phase !== this.state.phase) this.restGlobe(); }
    enterMap() {
      var self = this;
      if (this.state.phase === 'map') return;
      this.setState({ phase: 'map', tiltReady: false });
      clearTimeout(this.tt); this.tt = setTimeout(function () { self.setState({ tiltReady: true }); }, 900);
      this.syncRain(this.state.rain, this.state.ch);
    }
    syncRain(r, ch) {
      if (!this.rain2) return;
      var on = ch >= 2 && ch <= 4, rr = ch === 4 ? (r || 50) : r;
      this.rain2.set({ intensity: on ? Math.min(1, rr / 70) : 0, level: on ? Math.min(1, rr / 100) * 0.9 : 0 });
    }
    setCh(ch, scroll) {
      var r = ch === 3 && !this.state.rain ? 50 : this.state.rain;           // "both" step: show it with rain
      this.setState({ ch: ch, pop: null, rain: r }); this.syncRain(r, ch);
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
          var ch = Math.max(0, Math.min(5, Math.floor((px - L.dive) / L.ch)));
          if (ch !== this.state.ch) this.setCh(ch);
        }
      }
      this.cards.forEach(function (c, i, all) { var nx = all[i + 1]; if (!c || !nx) return; var a = c.getBoundingClientRect(), b = nx.getBoundingClientRect(), k = Math.max(0, Math.min(1, 1 - (b.top - a.top) / Math.max(1, a.height))); c.style.transform = 'scale(' + (1 - 0.06 * k).toFixed(4) + ')'; c.style.opacity = (1 - 0.35 * k).toFixed(3); });
      if (el.trip && el.track) {
        var tr = el.trip.getBoundingClientRect(), span = tr.height - this.tripH(), q = Math.max(0, Math.min(1, (68 - tr.top) / Math.max(1, span)));
        var max = Math.max(0, el.track.scrollWidth - el.track.parentElement.clientWidth);     // right to left: the row moves right
        el.track.style.transform = 'translateX(' + (q * max).toFixed(1) + 'px)';
        if (el.tripBar) el.tripBar.style.width = (q * 100).toFixed(1) + '%';
      }
    }
    tripH() { return Math.max(520, Math.min(window.innerHeight - 68, 760)); }
    setRain(r) { r = Math.max(0, Math.min(100, Math.round(r))); this.setState({ rain: r, pop: null }); this.syncRain(r, this.state.ch); }
    render(_, s) {
      var self = this, H = s.H, isMap = s.phase === 'map', ch = s.ch, fc = s.fc, fok = fc && fc.ok;
      var N = MAP ? MAP.schools.length : 323, NC = MAP ? MAP.n_cells.toLocaleString('en-US') : '';
      var fcAt = fok ? fc.counts.runoff_at_school : 0, fcNear = fok ? fc.counts.runoff_nearby : 0;
      var fcBoth = fok && MAP ? SaylModel.bothCounts(function (sc) { return (fc.schools[sc.id] || {}).status; }, MAP.schools).both : 0;
      var R = ch === 4 ? (s.rain || 50) : (ch === 2 || ch === 3) ? s.rain : 0;
      var CH = [
        { t: 'هذه محافظة نابلس.', b: 'الخريطة مقسّمة إلى خلايا مربعة، مساحة كل خلية 100 × 100 متر' + (NC ? '، وعددها ' + NC : '') + '. وكل دبوس مدرسة، وعدد المدارس ' + N + '.' },
        { t: 'بعض الأرض أكثر قابلية للفيضان.', b: 'تبيّن هذه الخريطة مدى قابلية كل خلية للفيضان، بخمس درجات من «منخفضة جدًا» إلى «مرتفعة جدًا». تجمع تسعة عوامل، منها انحدار الأرض ومجاري المياه ومعدل المطر السنوي ونوع الغطاء الأرضي والكثافة السكانية. وهي ثابتة لا تتغيّر مع المطر. المصدر: دراسة د. سمير شديد (2019).' },
        { t: 'ماذا لو أمطرت؟', b: 'هنا تسقط كمية المطر نفسها على المحافظة كلها. الخلايا الزرقاء هي حيث يزيد المطر على الكمية اللازمة قبل بدء الجريان، ففيها جريان سطحي محسوب. ولا تبيّن الخريطة إلى أين يذهب هذا الماء ولا كم يكون عمقه. وهذا سيناريو افتراضي، وليس توقع الغد.' },
        { t: 'حيث يجتمع الاثنان.', b: 'الأحمر هو حيث يجتمع أمران: جريان سطحي محسوب (\u2066Q\u00a0>\u00a00\u2069)، وقابلية مرتفعة أو مرتفعة جدًا للفيضان (FHI). المدارس في هذه الأماكن هي التي يُنظر إليها أولًا. وهذا للفحص الأولي، وليس إنذار فيضان، ولا يعني أن الماء سيصل إلى المدرسة. ولم يُتحقَّق من هذه النتيجة المركّبة بمقارنتها بأرصاد فيضانات تاريخية.' },
        { t: 'المدارس في البلدات.', b: 'لكل مدرسة نتيجتان: الخلية التي تقع فيها، والمنطقة حتى 500 متر حولها. والمطر هنا ' + R + ' مم في كل مكان، في سيناريو افتراضي وليس توقع الغد.' },
        { t: !fc || fok ? 'توقع الغد.' : 'لا يتوفر توقع للغد بعد.',
          b: !fc ? 'جارٍ تحميل التوقع…' : !fok ? (fc.text_ar || 'لا يتوفر توقع للمطر لليوم المطلوب.') + ' ولا يُعرض توقع قديم مكان توقع الغد. ولذلك فنتيجة كل مدرسة «بيانات غير كافية»، وليست «لا جريان».' :
            'مجموع المطر المتوقع ليوم ' + day(fc.forecast_day) + ' (بتوقيت فلسطين، من النموذج الأوروبي للطقس ECMWF): ' + (fc.rain_min === fc.rain_max ? fc.rain_max + ' مم في كل مكان' : 'من ' + fc.rain_min + ' إلى ' + fc.rain_max + ' مم') + '. ' +
            (fcAt + fcNear === 0 ? 'حسب هذا التوقع، لا جريان سطحي محسوب عند أي مدرسة ولا ضمن 500 متر منها. وهذا ليس ضمانًا للسلامة.'
              : 'حسب هذا التوقع، يوجد جريان سطحي محسوب في خلية ' + fcAt + ' مدرسة، وضمن 500 متر من ' + fcNear + ' مدرسة أخرى. ومن الأولى ' + fcBoth + ' أرضها ذات قابلية مرتفعة للفيضان. وهذا لا يعني أن الماء سيصل إليها.') }
      ];
      // No result is shown as "no runoff" when it is unknown: without tomorrow's forecast every school is "not enough data".
      var noFc = ch === 5 && fc && !fok;
      var cnt = ch === 5 ? (fok ? fc.counts : null) : (COUNTS ? COUNTS[Math.max(0, Math.min(100, Math.floor(R)))] : null);
      var bc = BOTHC ? BOTHC[Math.max(0, Math.min(100, Math.floor(R)))] : null;
      var storm = (ch >= 2 && ch <= 4) ? Math.min(1, R / 90) : 0;
      var pop = s.pop, T = MAP ? MAP.text : null, KEY = { 2: 'runoff_at_school', 1: 'runoff_nearby', 0: 'no_modelled_runoff', '-1': 'insufficient_data' };
      var rNow = ch === 5 ? null : R, popKey = pop ? KEY[pop.status] : 'no_modelled_runoff', popF = pop && ch === 5 && fok ? fc.schools[pop.id] : null;
      var STC = { no_modelled_runoff: ['#F2F4F7', '#344054'], runoff_nearby: ['#FFF6ED', '#C4320A'], runoff_at_school: ['#FEF3F2', '#D92D20'], insufficient_data: ['#F4F3FF', '#5925DC'] };
      var warn = function (k) { return T && T.warn ? T.warn[k] : ''; };
      var popWarn = !pop ? [] : (ch === 5 ? (popF ? [popF.nodata && warn('partial_nodata'), popF.cov !== 'ok' && warn('neighbourhood_partial_coverage')] : [])
        : [(pop.s == null || pop.fhi == null) && warn('partial_nodata'), pop.cov !== 'ok' && warn('neighbourhood_partial_coverage')]).filter(Boolean);
      var stText = function (k) { return T ? T.status[k].ar : ''; }, fhiText = function (k) { return T && T.fhi_class[String(k)] ? T.fhi_class[String(k)].ar : 'لا توجد بيانات'; };
      var soak = (s.soak || [{ P: 0, Q: 0, ia: 33.9 }, { P: 0, Q: 0, ia: 9 }, { P: 0, Q: 0, ia: 1 }]).map(function (v, i) { var run = v.Q > 0.05; return { name: GROUNDS[i], P: v.P.toFixed(0), S: (v.P - v.Q).toFixed(0), Q: v.Q.toFixed(1), ia: v.ia.toFixed(0), pill: v.P < 0.5 ? 'لا مطر بعد' : run ? 'جريان' : 'لم يبدأ الجريان المحسوب', bg: run ? '#1F4BFF' : v.P < 0.5 ? '#F2F4F7' : '#ECFDF3', fg: run ? '#FFFFFF' : v.P < 0.5 ? '#475467' : '#067647' }; });
      var L = this.lens(), Map3D = window.SaylMap3D;
      var cards = [
        { n: '01 · الأرض', t: 'كم مطرًا يلزم قبل بدء الجريان؟', b: 'أول المطر لا يصبح جريانًا: جزء منه يتسرّب في التربة، وجزء يعلق بالنبات، وجزء يتجمّع في الحفر الصغيرة على سطح الأرض. هذا هو الفاقد الأولي قبل بدء الجريان (Ia)، وله قيمة محسوبة لكل خلية (100 × 100 متر).', bg: '#FFFFFF', fg: '#0B0D12', art: '#F2F5FF', i: 0 },
        { n: '02 · المطر', t: 'كم مطرًا يُتوقع غدًا؟', b: 'يأخذ سَيل مجموع المطر المتوقع للغد، من منتصف الليل إلى منتصف الليل بتوقيت فلسطين، من النموذج الأوروبي للطقس ECMWF. وحين يكون التحديث التلقائي مفعّلًا يتجدّد التوقع كل ساعة. ويُكتب دائمًا تاريخ التوقع، ولا يُعرض توقع قديم على أنه توقع الغد.', bg: '#1F4BFF', fg: '#FFFFFF', art: 'rgba(255,255,255,.14)', i: 1 },
        { n: '03 · المدارس', t: 'هل يُحسب جريان عند المدرسة أو قربها؟', b: 'ينظر سَيل إلى الخلية التي تقع فيها كل مدرسة وإلى المنطقة حتى 500 متر حولها، ويعرض النتيجة بجانب قابلية الأرض للفيضان. ولا يقول إن كان الماء سيصل إلى المدرسة، ولا كم سيكون عمقه.', bg: '#0B0D12', fg: '#FFFFFF', art: '#F6F7F9', i: 2 }
      ];
      var ART = [
        html`<svg width="220" height="170" viewBox="0 0 220 170" aria-hidden="true"><rect x="10" y="70" width="200" height="90" rx="10" fill="#E7D3B3"/><rect x="10" y="70" width="200" height="12" rx="4" fill="#7BA05B"/><rect x="10" y="88" width="200" height="34" fill="#1F4BFF" opacity=".28"/><path d="M60 20v26M90 10v30M120 22v24M150 12v28" stroke="#1F4BFF" stroke-width="3" stroke-linecap="round"/></svg>`,
        html`<svg width="220" height="170" viewBox="0 0 220 170" aria-hidden="true"><path d="M60 100a28 28 0 0 1 4-56 38 38 0 0 1 72 8 24 24 0 0 1 4 48z" fill="#fff"/><path d="M70 120l-6 14M100 120l-6 14M130 120l-6 14" stroke="#fff" stroke-width="4" stroke-linecap="round"/><text x="40" y="160" font-family="IBM Plex Sans Arabic, sans-serif" font-size="17" font-weight="600" fill="#fff">غدًا</text></svg>`,
        html`<svg width="220" height="170" viewBox="0 0 220 170" aria-hidden="true"><circle cx="110" cy="95" r="62" fill="none" stroke="#1F4BFF" stroke-width="2" stroke-dasharray="5 6"/><path d="M84 112V88l26-16 26 16v24zM102 112v-14h16v14" fill="#fff" stroke="#0B0D12" stroke-width="3" stroke-linejoin="round"/><text x="22" y="40" font-family="IBM Plex Sans Arabic, sans-serif" font-size="15" font-weight="600" fill="#1F4BFF">500 م</text></svg>`
      ];
      var trip = [
        { n: '01 · الغيمة', t: 'مطر متوقع', b: 'يعطي التوقع مجموع مطر الغد، بالمليمتر، لكل خلية.', d: 'M30 60a16 16 0 0 1 3-31 22 22 0 0 1 42 4 14 14 0 0 1 3 27z', o: 1 },
        { n: '02 · الأرض', t: 'أول المطر لا يصبح جريانًا', b: 'أول المليمترات تتسرّب في التربة، أو تعلق بالنبات، أو تتجمّع في الحفر الصغيرة، فلا يُحسب جريان سطحي بعد.', d: 'M14 80h92M14 92h92M14 104h92', o: 0.7 },
        { n: '03 · الجريان', t: 'جزء مما يزيد يصبح جريانًا سطحيًا', b: 'حين يزيد المطر على هذه الكمية الأولى، يصبح جزء من المطر الزائد جريانًا سطحيًا، ويستمر جزء آخر في التسرّب إلى التربة.', d: 'M10 84c14-8 26-8 40 0s26 8 40 0 20-6 20-6', o: 0.5 },
        { n: '04 · المدرسة', t: 'سَيل يعطي النتيجة', b: 'جريان سطحي محسوب في خلية المدرسة، أو ضمن 500 متر منها، أو لا جريان محسوب، أو بيانات غير كافية. أما أين يذهب الماء بعد ذلك، فلا يتتبّعه سَيل.', d: 'M36 104V70l24-16 24 16v34zM52 104V88h16v16', o: 0.3 }
      ];
      var openAgent = function () { self.setState({ wipe: true }); setTimeout(goAgent, 600); };
      var btn = 'height:44px;padding:0 16px;border-radius:10px;border:1px solid #D0D5DD;background:#fff;font-weight:500;font-size:15px;cursor:pointer';
      var eyebrow = 'font-size:16px;font-weight:600;color:#1F4BFF';
      var h2 = 'margin:0;font-weight:700;font-size:clamp(34px,4.2vw,50px);line-height:1.3';
      var tag = 'font-size:14px;font-weight:600;opacity:.75';
      return html`<div ref=${this.set_root} dir="rtl" lang="ar" style="position:relative;font-family:'IBM Plex Sans Arabic',Geist,system-ui,sans-serif;font-size:17px;line-height:1.75">
<header style="position:sticky;top:0;z-index:40;height:68px;background:rgba(255,255,255,.9);backdrop-filter:blur(12px);border-bottom:1px solid #EEF0F3">
 <div style="max-width:1320px;margin:0 auto;padding:0 32px;height:68px;display:flex;align-items:center;gap:36px">
  <a href="#journey" style="display:flex;align-items:center;gap:10px;color:#0B0D12"><svg width="30" height="30" viewBox="0 0 28 28" aria-hidden="true"><rect width="28" height="28" rx="8" fill="#1F4BFF"/><path d="M9 6v6M14 5v7M19 6v6" stroke="#fff" stroke-width="2" stroke-linecap="round"/><path d="M5 18c3-2.5 6-2.5 9 0s6 2.5 9 0" stroke="#fff" stroke-width="2" fill="none" stroke-linecap="round"/></svg><span style="font-weight:700;font-size:23px">سَيل</span><span dir="ltr" style="font-family:Geist,sans-serif;font-weight:600;font-size:15px;color:#667085">Sayl</span></a>
  <nav aria-label="أقسام الصفحة" style="display:flex;gap:28px;font-size:16px"><a href="#journey" style="color:#475467">الخريطة</a><a href="#steps" style="color:#475467">كيف يعمل</a></nav>
  <div style="flex:1"></div>
  <button type="button" onClick=${openAgent} style="height:44px;padding:0 20px;border-radius:10px;border:0;background:#0B0D12;color:#fff;font-weight:600;font-size:16px;cursor:pointer">اسأل سَيل</button>
 </div>
</header>

<section id="journey" ref=${this.set_journey} style=${'position:relative;height:' + (H + L.dive + 6 * L.ch) + 'px'}>
 <div ref=${this.set_stage} class="sky" style=${'position:sticky;top:68px;height:' + H + 'px;overflow:hidden;background-color:' + mix('FFFFFF', '1B2436', storm)}>
  <canvas ref=${this.set_dive} role="img" aria-label="الكرة الأرضية من خلف زجاج نافذة عليه قطرات المطر" class="fade" style=${'position:absolute;inset:0;width:100%;height:100%;display:block;opacity:' + (isMap || s.noGL ? 0 : 1)}></canvas>
  <div class="fade" style=${'position:absolute;inset:0;opacity:' + (isMap ? 1 : 0) + ';pointer-events:' + (isMap ? 'auto' : 'none')}>
   <${Map3D} rain=${R} mode=${ch === 1 ? 'hazard' : ch === 3 ? 'both' : 'runoff'} lang="ar" h=${H + 'px'} view=${isMap && s.tiltReady ? 'tilt' : 'north'} fly=${ch === 4 ? s.town : ''} forecast=${ch === 5 && fok ? fc : null} missing=${noFc} onPick=${function (x) { self.setState({ pop: x || null }); }} legend=${false} controls=${isMap} paused=${!isMap} />
  </div>
  <canvas ref=${this.set_rain2} aria-hidden="true" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none"></canvas>

  ${s.phase === 'open' && html`<div style="position:absolute;inset:0;display:flex;align-items:center;pointer-events:none">
   <div style="max-width:1320px;width:100%;margin:0 auto;padding:0 32px 120px;box-sizing:border-box">
    <div style="max-width:700px;display:flex;flex-direction:column;gap:22px;pointer-events:auto">
     <h1 ref=${this.set_h1} style="margin:0;font-weight:700;font-size:clamp(42px,5.4vw,72px);line-height:1.25;text-shadow:0 2px 24px rgba(255,255,255,.9)">اعرف أين يتحوّل المطر إلى جريان حول كل مدرسة.</h1>
     <p style="margin:0;font-size:19px;color:#344054;max-width:580px;text-shadow:0 1px 12px rgba(255,255,255,.9)">يساعدك سَيل على معرفة أيّ مدارس محافظة نابلس (${N} مدرسة) يُنظر إليها أولًا حين يُتوقع المطر. وهو ليس توقعًا للفيضانات ولا إنذارًا.</p>
     <div ref=${this.set_btns} style="display:flex;gap:12px;flex-wrap:wrap">
      <button type="button" onClick=${function () { var r = self.el.journey.getBoundingClientRect(); window.scrollTo({ top: window.scrollY + r.top - 68 + L.dive + 2, behavior: 'smooth' }); }} style="height:56px;padding:0 28px;border-radius:14px;border:0;background:#1F4BFF;color:#fff;font-weight:600;font-size:17px;cursor:pointer;box-shadow:0 10px 24px -10px rgba(31,75,255,.7)">شاهد الخريطة</button>
      <button type="button" onClick=${openAgent} style="height:56px;padding:0 26px;border-radius:14px;border:1px solid #D0D5DD;background:rgba(255,255,255,.92);font-weight:600;font-size:17px;cursor:pointer">اسأل عن مدرسة</button>
     </div>
    </div>
   </div>
  </div>`}

  ${s.phase === 'dive' && html`<div style="position:absolute;right:32px;bottom:32px;display:flex;flex-direction:column;gap:2px;padding:14px 18px;border-radius:14px;background:rgba(255,255,255,.92);border:1px solid #E4E7EC">
   <span style="font-size:14px;color:#667085">في الطريق إلى</span>
   <span style="font-size:24px;font-weight:700">${s.place}</span>
   <span ref=${this.set_alt} style="font-size:14px;color:#1F4BFF;min-height:20px"></span>
  </div>`}

  ${isMap && html`<div ref=${this.set_card} style="position:absolute;right:32px;top:28px;width:420px;max-width:calc(100% - 64px);max-height:calc(100% - 44px);overflow:auto;background:#fff;border:1px solid #E4E7EC;border-radius:22px;box-shadow:0 24px 48px -20px rgba(16,24,40,.35);padding:24px 26px;display:flex;flex-direction:column;gap:14px;box-sizing:border-box">
   <div style="display:flex;align-items:center;gap:10px"><span style="font-size:14px;font-weight:600;color:#1F4BFF;white-space:nowrap">${ch + 1} من 6</span>
    <div style="flex:1;display:flex;gap:4px">${CH.map(function (c, i) { return html`<button type="button" aria-label=${c.t} aria-current=${i === ch ? 'step' : null} onClick=${function () { self.setCh(i, true); }} style="flex:1;height:20px;border:0;padding:0;background:transparent;cursor:pointer;display:flex;align-items:center"><span style=${'display:block;width:100%;height:4px;border-radius:2px;background:' + (i <= ch ? '#1F4BFF' : '#E4E7EC')}></span></button>`; })}</div></div>
   <h2 style="margin:0;font-weight:700;font-size:30px;line-height:1.35">${CH[ch].t}</h2>
   <p style="margin:0;font-size:16px;line-height:1.8;color:#475467">${CH[ch].b}</p>
   ${(ch === 2 || ch === 3) && html`<div role="group" aria-label="كمية المطر" style="display:flex;flex-direction:column;gap:10px;padding:14px;border-radius:14px;background:#F5F7FF">
    <div style="display:flex;justify-content:space-between;align-items:baseline"><label for="rain-mm" style="font-weight:600">كمية المطر</label><span style="font-size:24px;font-weight:700;color:#1F4BFF">${s.rain} مم</span></div>
    <input id="rain-mm" type="range" min="0" max="100" step="1" value=${s.rain} onInput=${function (e) { self.setRain(Number(e.target.value)); }} style="width:100%" />
    <div style="display:flex;gap:6px;flex-wrap:wrap">${PRESETS.map(function (v) { var on = s.rain === v; return html`<button type="button" aria-pressed=${on} onClick=${function () { self.setRain(v); }} style=${'flex:1;min-width:0;padding:0 4px;white-space:nowrap;height:40px;border-radius:10px;font-weight:600;font-size:14px;cursor:pointer;border:1px solid ' + (on ? '#1F4BFF' : '#D0D5DD') + ';background:' + (on ? '#1F4BFF' : '#fff') + ';color:' + (on ? '#fff' : '#0B0D12')}>${v === 0 ? 'بلا مطر' : v + ' مم'}</button>`; })}</div>
   </div>`}
   ${ch === 4 && html`<div role="group" aria-label="البلدة" style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px">${TOWNS.map(function (t) { var on = s.town === t[0]; return html`<button type="button" aria-pressed=${on} onClick=${function () { self.setState({ town: t[0], pop: null }); }} style=${'height:48px;border-radius:12px;border:1px solid ' + (on ? '#1F4BFF' : '#D0D5DD') + ';background:' + (on ? '#1F4BFF' : '#fff') + ';color:' + (on ? '#fff' : '#0B0D12') + ';font-weight:600;font-size:16px;cursor:pointer'}>${t[1]}</button>`; })}</div>`}
   ${ch === 3 && bc && html`<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px">
    <div style="border-radius:12px;background:#FDE8E7;padding:10px 12px"><div style="font-size:26px;font-weight:700;color:#B42318">${bc.both}</div><div style="font-size:13px;line-height:1.5;color:#7A271A">جريان سطحي محسوب عند المدرسة وقابلية مرتفعة للفيضان</div></div>
    <div style="border-radius:12px;background:#EEF2FF;padding:10px 12px"><div style="font-size:26px;font-weight:700;color:#1F4BFF">${bc.runoff_only}</div><div style="font-size:13px;line-height:1.5;color:#1D2F6F">جريان سطحي محسوب عند المدرسة فقط</div></div>
    <div style="border-radius:12px;background:#FBF5E8;padding:10px 12px"><div style="font-size:26px;font-weight:700;color:#93370D">${bc.hazard_only}</div><div style="font-size:13px;line-height:1.5;color:#7A2E0E">قابلية مرتفعة للفيضان دون جريان محسوب عند المدرسة</div></div></div>
   ${bc.insufficient > 0 && html`<span style="font-size:13px;color:#5925DC">بيانات غير كافية: ${bc.insufficient} مدرسة.</span>`}
   <span style="font-size:13px;line-height:1.7;color:#667085">«قابلية مرتفعة للفيضان» تعني أن الأرض مصنّفة «مرتفعة» أو «مرتفعة جدًا» في مؤشر خطر الفيضان (FHI).</span>`}
   ${noFc && html`<div style="border-radius:12px;background:#F4F3FF;padding:10px 12px"><div style="font-size:26px;font-weight:700;color:#5925DC">${N}</div><div style="font-size:13px;line-height:1.5;color:#3E1C96">مدرسة: بيانات غير كافية، لأنه لا يتوفر توقع للغد</div></div>`}
   ${ch >= 2 && ch !== 3 && cnt && html`<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px">
    <div style="border-radius:12px;background:#FEF3F2;padding:10px 12px"><div style="font-size:26px;font-weight:700;color:#D92D20">${cnt.runoff_at_school}</div><div style="font-size:13px;line-height:1.5;color:#7A271A">جريان عند المدرسة</div></div>
    <div style="border-radius:12px;background:#FFF6ED;padding:10px 12px"><div style="font-size:26px;font-weight:700;color:#C4320A">${cnt.runoff_nearby}</div><div style="font-size:13px;line-height:1.5;color:#7E2410">جريان ضمن 500 م</div></div>
    <div style="border-radius:12px;background:#F2F4F7;padding:10px 12px"><div style="font-size:26px;font-weight:700">${cnt.no_modelled_runoff}</div><div style="font-size:13px;line-height:1.5;color:#344054">لا جريان ضمن 500 م</div></div></div>
   ${ch !== 3 && cnt.insufficient_data > 0 && html`<span style="font-size:13px;color:#5925DC">بيانات غير كافية: ${cnt.insufficient_data} مدرسة.</span>`}
   ${ch !== 3 && html`<span style="font-size:13px;line-height:1.7;color:#667085">الجريان المحسوب لا يعني أن الماء يصل إلى المدرسة، وعدم وجوده ليس ضمانًا للسلامة.</span>`}`}
   <div style="display:flex;gap:8px;align-items:center">
    <button type="button" disabled=${ch === 0} onClick=${function () { self.setCh(Math.max(0, ch - 1), true); }} style=${btn + (ch === 0 ? ';opacity:.45;cursor:default' : '')}>السابق</button>
    <button type="button" onClick=${function () { self.setCh(ch === 5 ? 0 : ch + 1, true); }} style="height:44px;padding:0 20px;border-radius:10px;border:0;background:#1F4BFF;color:#fff;font-weight:600;font-size:15px;cursor:pointer">${ch === 5 ? 'من البداية' : 'التالي'}</button>
    <div style="flex:1"></div>
    <button type="button" onClick=${function () { self.el.journey.scrollIntoView({ behavior: 'smooth' }); }} style="height:44px;padding:0 8px;border:0;background:transparent;color:#475467;font-size:14px;cursor:pointer;text-decoration:underline">من الفضاء مرة أخرى</button>
   </div>
  </div>
  <div style="position:absolute;left:116px;bottom:32px;display:flex;flex-direction:column;gap:8px;padding:14px 16px;border-radius:16px;background:rgba(255,255,255,.95);border:1px solid #E4E7EC;font-size:13px;color:#344054">
   <span style="font-weight:600;font-size:14px;color:#0B0D12">${ch === 1 ? 'مؤشر خطر الفيضان (FHI)' : ch === 3 ? 'الأحمر: جريان سطحي محسوب (\u2066Q\u00a0>\u00a00\u2069) مع قابلية مرتفعة أو مرتفعة جدًا للفيضان' : ch === 5 ? 'الجريان السطحي المحسوب لتوقع الغد' : 'الجريان السطحي المحسوب (مم)، سيناريو افتراضي'}</span>
   ${ch === 3 && html`<span style="font-size:12px;color:#667085">للفحص الأولي، وليس إنذار فيضان.</span>`}
   <div style="display:flex;gap:3px;width:280px">${(ch === 3 ? [['#B42318', 'الاثنان معًا'], ['#9DB7FF', 'جريان فقط'], ['#F1E4C8', 'قابلية مرتفعة فقط'], ['#C4CCD8', 'لا شيء منهما'], ['#B692F6', stText('insufficient_data')]] : ch === 1 ? [['#D3DFEC', fhiText(1)], ['#A9C2E0', fhiText(2)], ['#F6D77A', fhiText(3)], ['#F5AB63', fhiText(4)], ['#E5352B', fhiText(5)], ['#B692F6', fhiText(0)]] : [['#C4CCD8', 'لا جريان'], ['#9DB7FF', 'قليل'], ['#1F4BFF', 'أكثر'], ['#B692F6', stText('insufficient_data')]]).map(function (l) { return html`<span style="flex:1;display:flex;flex-direction:column;gap:3px"><span style=${'height:8px;border-radius:2px;background:' + l[0]}></span><span style="font-size:12px;line-height:1.4;color:#475467">${l[1]}</span></span>`; })}</div>
   ${ch === 3 && html`<span style="display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12px;max-width:280px"><span style="display:flex;align-items:center;gap:5px"><span style="width:9px;height:9px;border-radius:50%;background:#B42318"></span>الاثنان معًا عند المدرسة</span><span style="display:flex;align-items:center;gap:5px"><span style="width:9px;height:9px;border-radius:50%;background:#0B0D12"></span>غير ذلك</span><span style="display:flex;align-items:center;gap:5px"><span style="width:9px;height:9px;border-radius:50%;background:#7F56D9"></span>${stText('insufficient_data')}</span></span>`}
   ${ch !== 1 && ch !== 3 && html`<span style="display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12px;max-width:280px"><span style="display:flex;align-items:center;gap:5px"><span style="width:9px;height:9px;border-radius:50%;background:#E5352B"></span>عند المدرسة</span><span style="display:flex;align-items:center;gap:5px"><span style="width:9px;height:9px;border-radius:50%;background:#EF8A3B"></span>ضمن 500 م</span><span style="display:flex;align-items:center;gap:5px"><span style="width:9px;height:9px;border-radius:50%;background:#0B0D12"></span>لا جريان ضمن 500 م</span><span style="display:flex;align-items:center;gap:5px"><span style="width:9px;height:9px;border-radius:50%;background:#7F56D9"></span>${stText('insufficient_data')}</span></span>`}
  </div>
  ${pop && html`<div role="dialog" aria-label=${pop.ar || 'مدرسة'} style=${'position:absolute;left:' + Math.max(170, pop.x) + 'px;top:' + Math.max(270, pop.y) + 'px;width:310px;transform:translate(-50%,calc(-100% - 18px));background:#fff;border-radius:18px;box-shadow:0 24px 48px -16px rgba(16,24,40,.4);border:1px solid #E4E7EC;padding:16px 18px;display:flex;flex-direction:column;gap:10px;z-index:5'}>
   <div style="display:flex;align-items:flex-start;gap:10px"><div style="flex:1"><div style="font-weight:700;font-size:17px;line-height:1.5">${pop.ar}</div><div dir="ltr" style="font-family:'Geist Mono',monospace;font-size:11px;color:#667085;text-align:right">${pop.id}</div></div><button type="button" aria-label="إغلاق" onClick=${function () { self.setState({ pop: null }); }} style="width:34px;height:34px;border-radius:8px;border:0;background:#F2F4F7;cursor:pointer;font-size:17px">×</button></div>
   <div style=${'border-radius:12px;padding:10px 12px;font-weight:600;line-height:1.6;background:' + STC[popKey][0] + ';color:' + STC[popKey][1]}>${stText(popKey)}<span style="font-weight:400">${rNow != null ? ' · سيناريو ' + rNow + ' مم على كل الخلايا' : fok ? ' · توقع الغد' : ' · لا يتوفر توقع للغد'}</span></div>
   ${ch === 3 && pop.status === 2 && pop.k >= 4 && html`<div style="border-radius:12px;padding:8px 12px;font-weight:600;background:#FDE8E7;color:#B42318">يجتمع هنا الأمران: جريان سطحي محسوب عند المدرسة (\u2066Q\u00a0>\u00a00\u2069)، وقابلية مرتفعة للفيضان.</div>`}
   ${popWarn.map(function (w) { return html`<div style="font-size:13px;color:#5925DC">${w}</div>`; })}
   <div style="font-size:14px;line-height:1.8;color:#344054">${popF && popF.R != null ? html`المطر المتوقع هنا <b>${popF.R} مم</b>${popF.Q > 0 ? html`، والجريان المحسوب <b>${popF.Q_ar}</b>` : ''}. ` : ''}${pop.ia != null ? html`يبدأ الجريان في هذه الخلية عندما يزيد المطر على <b>${pop.ia.toFixed(1)} مم</b>.` : html`كمية المطر اللازمة قبل بدء الجريان في هذه الخلية: <b>${stText('insufficient_data')}</b>.`} قابلية الأرض للفيضان: <b>${fhiText(pop.k)}</b>.</div>
  </div>`}`}
 </div>
</section>

<section id="soak" data-zoomout="1" style="position:relative;z-index:2;background:#F6F7F9;border-top:1px solid #EEF0F3">
 <div style="max-width:1240px;margin:0 auto;padding:104px 32px;display:flex;flex-direction:column;gap:32px">
  <div style="display:flex;flex-wrap:wrap;gap:20px 64px;align-items:flex-end;justify-content:space-between">
   <div style="display:flex;flex-direction:column;gap:10px;max-width:700px"><span style=${eyebrow}>التربة والمطر</span><h2 style=${h2}>لماذا يصبح المطر جريانًا سطحيًا على أرض دون أخرى؟</h2></div>
   <p style="margin:0;max-width:400px;font-size:18px;color:#475467">المطر نفسه يسقط على ثلاثة أنواع من الأرض في الوقت نفسه.</p>
  </div>
  <div style="background:#fff;border:1px solid #E4E7EC;border-radius:28px;padding:12px;box-shadow:0 30px 60px -40px rgba(16,24,40,.3)">
   <canvas ref=${this.set_soak} role="img" aria-label="غيوم تمطر على تربة وسفح صخري وأسطح وطرق. على التربة لا يصبح معظم المطر جريانًا، وعلى الأسطح والطرق يصبح معظمه جريانًا سطحيًا." style="display:block;width:100%;height:420px"></canvas>
   <div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;padding:8px 24px 16px">${soak.map(function (g) { return html`<div style="display:flex;flex-direction:column;gap:6px"><span style=${'align-self:flex-start;font-size:14px;font-weight:600;padding:2px 12px;border-radius:12px;background:' + g.bg + ';color:' + g.fg}>${g.pill}</span><span style="font-size:15px;color:#475467">المطر <b style="color:#0B0D12">${g.P} مم</b> · لم يصبح جريانًا <b style="color:#0B0D12">${g.S} مم</b> · الجريان <b style="color:#1F4BFF">${g.Q} مم</b></span><span style="font-size:14px;color:#667085">يبدأ الجريان هنا بعد ${g.ia} مم</span></div>`; })}</div>
  </div>
  <div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap">
   <button type="button" aria-pressed=${s.soakOn} onClick=${function () { var on = !s.soakOn; self.setState({ soakOn: on }); if (self.soakApi) self.soakApi.set({ raining: on }); }} style="height:48px;padding:0 24px;border-radius:12px;border:0;background:#1F4BFF;color:#fff;font-weight:600;font-size:16px;cursor:pointer">${s.soakOn ? 'أوقف المطر' : 'ابدأ المطر'}</button>
   <button type="button" onClick=${function () { self.setState({ soakOn: false }); if (self.soakApi) self.soakApi.reset(); }} style=${btn + ';height:48px'}>من جديد</button>
   <span style="font-size:15px;color:#667085">الأرقام هنا للتوضيح فقط، وليست قياسات من نابلس. أما الخريطة فتستخدم بيانات حقيقية لكل خلية.</span>
  </div>
 </div>
</section>

<section id="steps" data-zoomout="1" style="position:relative;z-index:3;background:#fff;border-top:1px solid #EEF0F3">
 <div style="max-width:1240px;margin:0 auto;padding:104px 32px 64px;display:flex;flex-direction:column;gap:40px">
  <div style="display:flex;flex-direction:column;gap:10px;max-width:760px"><span style=${eyebrow}>كيف يعمل</span><h2 style=${h2}>من مطر الغد إلى كل مدرسة، في ثلاث خطوات.</h2></div>
  <div style="display:flex;flex-direction:column;gap:24px">${cards.map(function (c, i) { return html`<div ref=${self.cardRef[i]} style=${'position:sticky;top:' + (100 + i * 28) + 'px;transform-origin:50% 0'}>
   <div style=${'min-height:340px;border-radius:28px;background:' + c.bg + ';color:' + c.fg + ';padding:44px;box-sizing:border-box;display:flex;flex-wrap:wrap;gap:32px;align-items:center;box-shadow:0 30px 60px -30px rgba(16,24,40,.35)'}>
    <div style="flex:1 1 380px;display:flex;flex-direction:column;gap:12px"><span style=${tag}>${c.n}</span><h3 style="margin:0;font-size:36px;font-weight:700;line-height:1.35">${c.t}</h3><p style="margin:0;font-size:18px;line-height:1.85;opacity:.88;max-width:560px">${c.b}</p></div>
    <div style=${'flex:0 1 300px;height:240px;border-radius:20px;background:' + c.art + ';display:flex;align-items:center;justify-content:center'}>${ART[c.i]}</div>
   </div></div>`; })}</div>
 </div>
</section>

<section id="trip" ref=${this.set_trip} style=${'position:relative;z-index:4;height:' + (this.tripH() + 2.2 * window.innerHeight) + 'px;background:#0E1B3D;color:#fff'}>
 <div style=${'position:sticky;top:68px;height:' + this.tripH() + 'px;overflow:hidden;display:flex;flex-direction:column;justify-content:center;gap:28px'}>
  <div style="max-width:1240px;width:100%;margin:0 auto;padding:0 32px;box-sizing:border-box"><h2 style=${h2}>من قطرة مطر إلى نتيجة لكل مدرسة.</h2></div>
  <div ref=${this.set_track} style="display:flex;gap:24px;padding:0 32px;width:max-content;will-change:transform">${trip.map(function (t) { return html`<div style="flex:0 0 560px;height:360px;box-sizing:border-box;border-radius:26px;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.14);padding:30px;display:flex;flex-direction:column;justify-content:space-between">
   <span style="font-size:14px;font-weight:600;color:#8FA9FF">${t.n}</span>
   <div style="height:120px;display:flex;align-items:center;justify-content:center"><svg width="120" height="120" viewBox="0 0 120 120" aria-hidden="true"><path d=${t.d} fill="none" stroke="#8FA9FF" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/><path d="M60 22c10 14 16 24 16 33a16 16 0 0 1-32 0c0-9 6-19 16-33z" fill="#1F4BFF" opacity=${t.o}/></svg></div>
   <div style="display:flex;flex-direction:column;gap:6px"><span style="font-size:26px;font-weight:700;line-height:1.4">${t.t}</span><span style="font-size:17px;line-height:1.8;color:#C9D5F2">${t.b}</span></div></div>`; })}</div>
  <div style="max-width:1240px;width:100%;margin:0 auto;padding:0 32px;box-sizing:border-box"><div style="height:4px;border-radius:2px;background:rgba(255,255,255,.15);overflow:hidden"><div ref=${this.set_tripBar} style="height:100%;width:0;background:#5B7BFF"></div></div></div>
 </div>
</section>

<footer style="position:relative;z-index:5;background:#fff">
 <div style="max-width:1240px;margin:0 auto;padding:80px 32px 56px;display:flex;flex-wrap:wrap;gap:40px;align-items:center;justify-content:space-between">
  <div style="display:flex;flex-direction:column;gap:14px;max-width:660px"><h2 style="margin:0;font-weight:700;font-size:40px;line-height:1.35">هل لديك سؤال عن مدرسة؟ اسأل سَيل.</h2><span style="font-size:15px;line-height:1.9;color:#667085">جامعة النجاح الوطنية · 2026. أداة فحص، وليست توقعًا للفيضانات ولا إنذارًا، وعدم وجود جريان محسوب ليس ضمانًا للسلامة. البيانات: شديد (2019)، ECMWF، وزارة التربية والتعليم (2015)، الجهاز المركزي للإحصاء الفلسطيني، COD-AB، GeoNames، Natural Earth.</span></div>
  <button type="button" onClick=${openAgent} style="height:60px;padding:0 32px;border-radius:16px;border:0;background:#1F4BFF;color:#fff;font-weight:600;font-size:18px;cursor:pointer">افتح المساعد</button>
 </div>
</footer>

<button class="launch" type="button" onClick=${openAgent} aria-label="اسأل سَيل عن مدرسة" style="position:fixed;left:28px;bottom:28px;z-index:60;width:66px;height:66px;border-radius:50%;border:0;padding:0;background:#1F4BFF;box-shadow:0 14px 30px -10px rgba(31,75,255,.8);cursor:pointer;display:flex;align-items:center;justify-content:center">
 <svg width="28" height="30" viewBox="0 0 28 30" aria-hidden="true"><path d="M14 2c7 9 11 15 11 20a11 11 0 0 1-22 0c0-5 4-11 11-20z" fill="#fff"/><circle cx="10" cy="21" r="2" fill="#1F4BFF"/><circle cx="18" cy="21" r="2" fill="#1F4BFF"/></svg>
 <span class="tip" style="position:absolute;left:78px;white-space:nowrap;height:40px;display:flex;align-items:center;padding:0 16px;border-radius:20px;background:#0B0D12;color:#fff;font-size:15px;font-weight:600;opacity:0;transform:translateX(-8px);transition:opacity .2s,transform .2s;pointer-events:none">اسأل سَيل عن مدرسة</span>
</button>
<div class="wipe" aria-hidden="true" style=${'clip-path:circle(' + (s.wipe ? '160%' : '0%') + ' at 61px calc(100% - 61px))'}></div>
</div>`;
    }
  }
  P.render(html`<${Home} />`, document.getElementById('root'));
})();
