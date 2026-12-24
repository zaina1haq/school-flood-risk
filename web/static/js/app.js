/* Sayl assistant page (Arabic): chat with the real or the test assistant (/api/ask, the same functions as the
   Streamlit interface), the 3D map, a search bar (Ctrl K) and a card for the selected school. */
(function () {
  var P = window.htmPreact, html = P.html;
  // Wording: the tools' own labels (map.text, from point_query.STATUS_SHORT and FHI_CLASS_TEXT); only the colours live here.
  var CL = { 1: ['#D3DFEC', '#475467'], 2: ['#A9C2E0', '#475467'], 3: ['#F6D77A', '#93370D'], 4: ['#F5AB63', '#C2410C'], 5: ['#E5352B', '#D92D20'] };
  var ST = { runoff_at_school: ['#FEF3F2', '#D92D20'], runoff_nearby: ['#FFF6ED', '#C4320A'], no_modelled_runoff: ['#F2F4F7', '#344054'], insufficient_data: ['#F4F3FF', '#5925DC'] };
  var TOMORROW = ['#EEF2FF', '#1F4BFF'], SCENARIO = ['#FFF6ED', '#C4320A'];        // badges: tomorrow's forecast vs a scenario
  function fhiAr(map, k) { var t = map && map.text && map.text.fhi_class[String(k)]; return t ? t.ar : 'لا توجد بيانات'; }
  function stAr(map, k) { var t = map && map.text && map.text.status[k]; return t ? t.ar : k; }
  var SUGGEST = [
    ['ما المدارس ضمن 2 كم من بيتا؟', 'مدارس قريبة وفئة مؤشر خطر الفيضان لكل منها'],
    ['هل يُحسب جريان عند مدرسة بيتا الثانوية للبنين غدًا؟', 'بطاقة مدرسة'],
    ['ماذا يعني مؤشر خطر الفيضان؟', 'شرح من الأبحاث'],
    ['كم عدد سكان حوارة؟', 'سكان']
  ];
  function esc(t) { return String(t).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function md(t) {
    var out = [], list = null;
    String(t || '').split(/\n/).forEach(function (line) {
      var l = esc(line).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
      if (/^\s*[-•]\s+/.test(line)) { if (!list) { list = []; } list.push('<li>' + l.replace(/^\s*[-•]\s+/, '') + '</li>'); return; }
      if (list) { out.push('<ul>' + list.join('') + '</ul>'); list = null; }
      if (line.trim()) out.push('<p>' + l + '</p>');
    });
    if (list) out.push('<ul>' + list.join('') + '</ul>');
    return out.join('');
  }
  function plain(b) { return String(b || '').replace(/^[^\p{L}\d]+/u, ''); }
  // A result of one place or area: one block per section (first column), the section title once and not in every row. The CSV keeps all columns.
  function sections(t) {
    if (t.columns.join() !== 'القسم,البند,القيمة,الوحدة') return null;
    var out = [];
    (t.rows || []).forEach(function (r) {
      var m = /^الجزء ([12])(?:: (.*))?$/.exec(r[0]), title = !m ? r[0] : m[1] === '1' ? m[2] : 'الجريان السطحي المحسوب' + (m[2] ? ' — ' + m[2] : '');
      if (title === 'النتيجة') title = '';
      if (!out.length || out[out.length - 1].key !== r[0]) out.push({ key: r[0], title: title, rows: [] });
      out[out.length - 1].rows.push(r);
    });
    return out;
  }
  // A wide list: a value that is the same in every row is written once above the table (nothing is left out; the CSV keeps every column).
  function sameInAll(t) {
    var r = t.rows || [];
    return t.columns.map(function (c, i) { return i > 1 && t.columns.length > 5 && r.length > 1 && r[0][i] != null && r.every(function (x) { return x[i] === r[0][i]; }); });
  }
  function csv(t) { var rows = [t.columns].concat(t.rows || []); return rows.map(function (r) { return r.map(function (v) { var s = v == null ? '' : String(v); return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; }).join(','); }).join('\n'); }
  var Q = SaylModel.Q;                       // same equation as src/runoff.py (engines/model.js)

  class App extends P.Component {
    constructor(props) {
      super(props);
      var self = this, wipe = false;
      try { wipe = sessionStorage.getItem('sayl-wipe') === '1'; sessionStorage.removeItem('sayl-wipe'); } catch (e) { }
      this.state = { msgs: [], busy: false, assistant: 'real', status: null, fc: null, map: null, sel: null, context: null, mode: 'runoff', wi: 0, palette: false, q: '', hi: 0, text: '', wipe: wipe, showAll: {}, conv: 0 };
      this.onKey = function (e) { if ((e.ctrlKey || e.metaKey) && (e.key === 'k' || e.key === 'K')) { e.preventDefault(); self.setState({ palette: true, q: '', hi: 0 }); } };
      this.setEnd = function (el) { if (el) self.endEl = el; };
    }
    componentDidMount() {
      var self = this;
      window.addEventListener('keydown', this.onKey);
      if (this.state.wipe) setTimeout(function () { self.setState({ wipe: false }); }, 60);
      fetch('/api/status').then(function (r) { return r.json(); }).then(function (s) { self.setState({ status: s, assistant: s.real ? 'real' : 'test' }); });
      fetch('/api/forecast').then(function (r) { return r.json(); }).then(function (f) { self.setState({ fc: f }); }).catch(function () { self.setState({ fc: { ok: false } }); });
      window.saylMapData().then(function (d) { var by = {}; d.schools.forEach(function (s) { by[s.id] = s; }); d.byId = by; self.setState({ map: d }); });
    }
    componentWillUnmount() { window.removeEventListener('keydown', this.onKey); }
    componentDidUpdate(_, prev) { if (prev.msgs.length !== this.state.msgs.length && this.endEl) this.endEl.scrollIntoView({ behavior: 'smooth', block: 'end' }); }
    ask(text) {
      var self = this, s = this.state, conv = s.conv;      // an answer of an earlier conversation is dropped
      text = (text || '').trim(); if (!text || s.busy) return;
      var msgs = s.msgs.concat([{ role: 'user', content: text, sel: s.sel }]);
      var selection = s.sel ? { type: 'school', school_id: s.sel } : null;
      this.setState({ msgs: msgs, busy: true, text: '', palette: false });
      fetch('/api/ask', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
        messages: msgs.map(function (m) { return { role: m.role, content: m.content }; }), selection: selection, context: s.context, assistant: s.assistant }) })
        .then(function (r) { return r.json(); })
        .then(function (r) {
          if (self.state.conv !== conv) return;
          var ids = SaylModel.schoolIds(r.layers);
          self.setState({ busy: false, msgs: self.state.msgs.concat([{ role: 'assistant', content: r.text || '', r: r, ids: ids }]), context: r.context || self.state.context,
            sel: ids.length === 1 ? ids[0] : null, mode: ids.length ? 'hazard' : self.state.mode });
          var rain = SaylModel.answerRain(r.technical, r.trace); if (rain) self.showRain(rain);
        })
        .catch(function () { if (self.state.conv === conv) self.setState({ busy: false, msgs: self.state.msgs.concat([{ role: 'assistant', content: 'تعذّر الاتصال الآن. حاول مرة أخرى بعد قليل.', r: null, ids: [] }]) }); });
    }
    // A new conversation: no messages, no context for the assistant, no school, no scenario, and a new map (its key is conv).
    reset() { this.setState({ conv: this.state.conv + 1, msgs: [], busy: false, context: null, sel: null, mode: 'runoff', wi: 0, text: '', showAll: {}, palette: false }); }
    componentWillUpdate(_, next) { if (next.conv !== this.state.conv) { next.zero = false; next.rainNote = ''; } }       // a new conversation
    // The map shows the rain the answer was calculated with: the same scenario, or tomorrow's forecast again.
    showRain(rain) {
      var sc = rain.mode === 'scenario';
      this.setState({ wi: sc ? rain.mm : 0, zero: sc && rain.mm === 0, mode: this.state.mode === 'both' ? 'both' : 'runoff',
        rainNote: sc ? (rain.others ? 'في الإجابة أكثر من كمية مطر، والخريطة تعرض سيناريو ' + rain.mm + ' مم.' : '') : rain.tomorrow ? '' : 'الإجابة عن مطر يوم ' + (rain.day || 'آخر') + '، أما الخريطة فتعرض توقع الغد.' });
    }
    back() { var self = this; this.setState({ wipe: true }); setTimeout(function () { try { sessionStorage.setItem('sayl-wipe', '1'); } catch (e) { } window.location.href = '/'; }, 600); }
    render(_, s) {
      var self = this, map = s.map, fc = s.fc, fok = fc && fc.ok, Map3D = window.SaylMap3D;
      var last = null; for (var i = s.msgs.length - 1; i >= 0; i--) if (s.msgs[i].role === 'assistant') { last = s.msgs[i]; break; }
      var hl = (last ? last.ids : []).slice(); if (s.sel && hl.indexOf(s.sel) < 0) hl.push(s.sel);
      var school = map && s.sel ? map.byId[s.sel] : null;
      var counts = fok ? fc.counts : null, fcAll = counts ? counts.runoff_at_school + counts.runoff_nearby : 0;
      var chip = !fc ? ['جارٍ قراءة التوقع…', '#F2F4F7', '#475467'] : !fok ? ['لا يوجد توقع للغد بعد', '#F2F4F7', '#475467'] :
        [(fc.label_ar || 'توقع الغد') + ': ' + (fcAll ? 'جريان محسوب عند ' + counts.runoff_at_school + ' مدرسة وقرب ' + counts.runoff_nearby : 'لا جريان محسوب عند أي مدرسة'), fcAll ? '#FFF6ED' : '#F2F4F7', fcAll ? '#C4320A' : '#344054'];
      var items = [];
      if (s.palette) {
        var q = s.q.trim();
        SUGGEST.forEach(function (x) { if (!q || x[0].indexOf(q) >= 0) items.push({ kind: 'سؤال', t: x[0], run: function () { self.ask(x[0]); } }); });
        [['عرض', 'اعرض مؤشر خطر الفيضان (FHI) على الخريطة', function () { self.setState({ mode: 'hazard', palette: false }); }], ['عرض', 'اعرض الجريان السطحي المحسوب على الخريطة', function () { self.setState({ mode: 'runoff', palette: false }); }]].forEach(function (x) { if (!q || x[1].indexOf(q) >= 0) items.push({ kind: x[0], t: x[1], run: x[2] }); });
        if (map && q) map.schools.filter(function (sc) { return sc.ar.indexOf(q) >= 0 || sc.id.toLowerCase().indexOf(q.toLowerCase()) >= 0 || (sc.locality || '').indexOf(q) >= 0; }).slice(0, 8).forEach(function (sc) { items.push({ kind: 'مدرسة', t: sc.ar + ' · ' + (sc.locality || ''), run: function () { self.setState({ sel: sc.id, palette: false }); } }); });
        if (q) items.push({ kind: 'اسأل', t: q, run: function () { self.ask(q); } });
      }
      var hi = Math.min(s.hi, Math.max(0, items.length - 1));
      var curve = null;
      if (school && school.s != null) {
        var S = school.s, pts = [], ax = SaylModel.chartAxes(s.wi, S), px = function (R) { return (R / ax.rain * 300).toFixed(1) + ',' + (130 - Q(R, S) / ax.runoff * 120).toFixed(1); };
        for (var p = 0; p <= 50; p++) pts.push(px(p * ax.rain / 50));
        curve = { d: 'M' + pts.join(' L'), x: px(s.wi).split(',')[0], y: px(s.wi).split(',')[1], ax: ax };
      }
      var need = map ? (function () { var b = {}; map.schools.forEach(function (sc) { if (sc.ia != null) b[sc.ia] = (b[sc.ia] || 0) + 1; }); return Object.keys(b).map(Number).sort(function (a, c) { return a - c; }).map(function (k) { return [k, b[k]]; }); })() : [];
      var needMax = need.reduce(function (m, x) { return Math.max(m, x[1]); }, 1);
      var hz = map ? [5, 4, 3, 2, 1, 0].map(function (k) { return [k, map.schools.filter(function (sc) { return sc.k === k; }).length]; }).filter(function (x) { return x[1] > 0; }) : [];
      var hzMax = hz.reduce(function (m, x) { return Math.max(m, x[1]); }, 1);
      var uniform = s.wi > 0 || s.zero, beyond = s.wi > 100;      // beyond: a scenario of the assistant past the end of the slider
      var NS = map ? map.schools.length : 323;
      // Tomorrow and the scenario are two different results, kept apart everywhere. With no forecast for tomorrow there is
      // no result: every school is "not enough data", never "no runoff".
      var noFc = !!fc && !fok, NONE = { runoff_at_school: 0, runoff_nearby: 0, no_modelled_runoff: 0, insufficient_data: NS };
      var cntF = fok ? counts : noFc ? NONE : null, cntS = uniform && map ? SaylModel.counts(s.wi, map.schools) : null;
      var cnt = uniform ? cntS : cntF;
      var noIa = map ? map.schools.filter(function (sc) { return sc.ia == null; }).length : 0;
      var W = function (k) { return map && map.text && map.text.warn ? map.text.warn[k] : ''; };
      var seg = function (on) { return 'height:36px;padding:0 14px;border:0;border-radius:9px;font-weight:500;cursor:pointer;background:' + (on ? '#fff' : 'transparent') + ';color:#0B0D12;box-shadow:' + (on ? '0 1px 3px rgba(16,24,40,.12)' : 'none'); };
      var sf = school && fok ? fc.schools[school.id] || null : null, stKey = sf ? sf.status : null;
      var statusS = function (sc) { return SaylModel.status(s.wi, sc); }, statusF = function (sc) { return fok ? (fc.schools[sc.id] || {}).status : null; };
      var bcF = map && fc ? SaylModel.bothCounts(statusF, map.schools) : null, bcS = map && uniform ? SaylModel.bothCounts(statusS, map.schools) : null;
      var bc = uniform ? bcS : bcF;
      var stS = school && uniform ? statusS(school) : null, stF = school ? (fok ? stKey || 'insufficient_data' : fc ? 'insufficient_data' : null) : null;
      var warnF = sf ? [sf.nodata && W('partial_nodata'), sf.cov !== 'ok' && W('neighbourhood_partial_coverage')].filter(Boolean) : [];
      var warnS = school && uniform ? [(school.s == null || school.fhi == null) && W('partial_nodata'), school.cov !== 'ok' && W('neighbourhood_partial_coverage')].filter(Boolean) : [];
      var badge = function (c, t) { return html`<span style=${'align-self:flex-start;font-size:12px;font-weight:600;padding:2px 10px;border-radius:10px;background:#fff;color:' + c[1] + ';border:1px solid ' + c[1]}>${t}</span>`; };
      var bothLine = function (st, k) { return SaylModel.both(st, k) ? html`<span style="font-size:13px;font-weight:600;color:#B42318">يجتمع هنا الأمران: جريان سطحي محسوب في خلية المدرسة (\u2066Q\u00a0>\u00a00\u2069)، وقابلية مرتفعة للفيضان. للفحص الأولي، وليس إنذار فيضان.</span>` : ''; };

      return html`<div dir="rtl" lang="ar" style="min-height:100vh;background:#F6F7F9;font-family:'IBM Plex Sans Arabic',sans-serif;font-size:15px;line-height:1.6;display:flex;flex-direction:column">
<header style="height:64px;background:#fff;border-bottom:1px solid #EAECF0;display:flex;align-items:center;gap:16px;padding:0 20px;position:sticky;top:0;z-index:20">
 <button type="button" onClick=${function () { self.back(); }} style="height:40px;padding:0 12px;border-radius:10px;border:1px solid #D0D5DD;background:#fff;font-weight:500;cursor:pointer;display:flex;align-items:center;gap:6px"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>الرئيسية</button>
 <span style="display:flex;align-items:center;gap:8px"><svg width="30" height="30" viewBox="0 0 28 28" aria-hidden="true"><rect width="28" height="28" rx="8" fill="#1F4BFF"/><path d="M9 6v6M14 5v7M19 6v6" stroke="#fff" stroke-width="2" stroke-linecap="round"/><path d="M5 18c3-2.5 6-2.5 9 0s6 2.5 9 0" stroke="#fff" stroke-width="2" fill="none" stroke-linecap="round"/></svg><span style="font-weight:700;font-size:20px">سَيل</span></span>
 <button type="button" onClick=${function () { self.setState({ palette: true, q: '', hi: 0 }); }} style="flex:0 1 460px;margin-inline-start:12px;height:42px;display:flex;align-items:center;gap:10px;padding:0 14px;border:1px solid #D0D5DD;border-radius:12px;background:#F9FAFB;color:#667085;cursor:text">
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg><span style="flex:1;text-align:right">بحث عن مدرسة أو سؤال</span><span dir="ltr" style="font-family:'Geist Mono',monospace;font-size:12px;border:1px solid #D0D5DD;border-radius:6px;padding:1px 6px;background:#fff">Ctrl K</span></button>
 <div style="flex:1"></div>
 <span style=${'display:inline-flex;align-items:center;gap:8px;height:34px;padding:0 12px;border-radius:17px;font-size:13px;font-weight:500;background:' + chip[1] + ';color:' + chip[2]}>${chip[0]}</span>
 <div role="group" aria-label="المساعد" style="display:flex;gap:2px;padding:3px;background:#EAECF0;border-radius:11px">
  <button type="button" disabled=${s.status && !s.status.real} aria-pressed=${s.assistant === 'real'} onClick=${function () { self.setState({ assistant: 'real' }); }} style=${seg(s.assistant === 'real') + ';height:32px;font-size:13px'} title="Qwen عبر Ollama على هذا الجهاز">المساعد</button>
  <button type="button" aria-pressed=${s.assistant === 'test'} onClick=${function () { self.setState({ assistant: 'test' }); }} style=${seg(s.assistant === 'test') + ';height:32px;font-size:13px'} title="الأدوات نفسها، دون النموذج اللغوي">وضع الاختبار</button>
 </div>
</header>

<main style="flex:1;display:flex;flex-wrap:wrap;min-height:0">
<section aria-label="المحادثة" style="flex:0 1 440px;min-width:340px;background:#fff;border-left:1px solid #EAECF0;display:flex;flex-direction:column;height:calc(100vh - 64px);position:sticky;top:64px">
 <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 20px;border-bottom:1px solid #EAECF0"><span style="font-weight:600">المحادثة</span>
  <button type="button" onClick=${function () { self.reset(); }} style="height:36px;padding:0 14px;border-radius:10px;border:1px solid #D0D5DD;background:#fff;font-weight:500;font-size:14px;cursor:pointer;display:flex;align-items:center;gap:6px"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>محادثة جديدة</button></div>
 <div style="flex:1;overflow:auto;padding:22px 20px;display:flex;flex-direction:column;gap:16px">
 ${s.msgs.length === 0 && html`<div style="display:flex;flex-direction:column;gap:6px"><h1 style="margin:0;font-size:24px;font-weight:700;line-height:1.4">مرحبًا، عن أي مدرسة تريد أن تعرف؟</h1><p style="margin:0;color:#475467">أجيب من بيانات المدارس والمطر ومن الأبحاث، وأذكر مصدر كل معلومة.</p></div>
  <div style="display:flex;flex-direction:column;gap:10px">${SUGGEST.map(function (x) { return html`<button class="card" type="button" onClick=${function () { self.ask(x[0]); }} style="text-align:right;display:flex;flex-direction:column;padding:14px;border:1px solid #EAECF0;border-radius:14px;background:#fff;cursor:pointer"><span style="font-weight:600">${x[0]}</span><span style="font-size:13px;color:#667085">${x[1]}</span></button>`; })}</div>`}
 ${s.msgs.map(function (m, mi) {
    if (m.role === 'user') return html`<div style="align-self:flex-start;max-width:85%;background:#1F4BFF;color:#fff;border-radius:16px 16px 16px 6px;padding:10px 14px">${m.content}</div>`;
    var r = m.r || {}, d = r.display || {}, t = r.table, all = s.showAll[mi], rows = t ? (all ? t.rows : (t.rows || []).slice(0, 12)) : [], same = t ? sameInAll(t) : [];
    return html`<div style="display:flex;flex-direction:column;gap:10px">
     ${d.badge && html`<span style=${'align-self:flex-start;font-size:12px;padding:3px 10px;border-radius:12px;background:' + (d.scenario ? '#FFF6ED' : '#F2F5FF') + ';color:' + (d.scenario ? '#C4320A' : '#1F4BFF')}>${plain(d.badge)}</span>`}
     <div class="md" dangerouslySetInnerHTML=${{ __html: md(m.content) }}></div>
     ${(d.notes || []).map(function (n) { return html`<div style="font-size:13px;color:#475467">${n}</div>`; })}
     ${(d.must || []).map(function (n) { return html`<div style="font-size:13px;color:#93370D;background:#FFFAEB;border:1px solid #FEDF89;border-radius:10px;padding:8px 10px">${n}</div>`; })}
     ${(r.options || []).length > 0 && html`<div style="display:flex;flex-wrap:wrap;gap:8px">${r.options.map(function (o) { return html`<button type="button" onClick=${function () { self.ask(o); }} style="height:36px;padding:0 14px;border-radius:18px;border:1px solid #D0D5DD;background:#fff;cursor:pointer">${o}</button>`; })}</div>`}
     ${t && html`<div style="display:flex;flex-direction:column;gap:6px"><b style="font-size:14px">${t.title_ar || 'جدول'}</b>
      ${sections(t) ? sections(t).map(function (g) { return html`<div style="display:flex;flex-direction:column;gap:2px;border:1px solid #EAECF0;border-radius:12px;overflow:hidden">${g.title && html`<b style="font-size:13px;padding:8px 10px;background:#F9FAFB">${g.title}</b>`}
       <table class="t" aria-label=${g.title || t.title_ar} style="font-size:13px;border:0"><tbody>${g.rows.map(function (r) { return html`<tr><th scope="row" style="white-space:normal;font-weight:400;color:#475467">${r[1]}</th><td style="white-space:normal;font-weight:600">${r[2]}${r[3] ? ' ' + r[3] : ''}</td></tr>`; })}</tbody></table></div>`; })
      : html`${same.some(Boolean) && html`<span style="font-size:13px;color:#475467">لكل صفوف الجدول: ${t.columns.map(function (c, i) { return same[i] ? c + ': ' + t.rows[0][i] + ((t.units || {})[c] ? ' ' + t.units[c] : '') : ''; }).filter(Boolean).join('، ')}.</span>`}<div style="overflow-x:auto"><table class="t wrap" style="font-size:13px"><thead><tr>${t.columns.map(function (c, i) { return same[i] ? '' : html`<th scope="col">${c}${(t.units || {})[c] ? ' (' + t.units[c] + ')' : ''}</th>`; })}</tr></thead>
      <tbody>${rows.map(function (row) { var id = row[0]; return html`<tr style=${'cursor:pointer;background:' + (id === s.sel ? '#F5F7FF' : '#fff')} onClick=${function () { if (map && map.byId[id]) self.setState({ sel: id }); }}>${row.map(function (v, i) { return same[i] ? '' : html`<td style=${/^NBL-/.test(v) ? 'white-space:nowrap' : ''}>${v == null ? '—' : String(v)}</td>`; })}</tr>`; })}</tbody></table></div>`}
      <div style="display:flex;gap:12px;font-size:13px">${(t.rows || []).length > 12 && html`<button type="button" onClick=${function () { var o = Object.assign({}, s.showAll); o[mi] = !all; self.setState({ showAll: o }); }} style="border:0;background:none;color:#1F4BFF;cursor:pointer;padding:0">${all ? 'عرض أقل' : 'عرض كل الصفوف (' + t.rows.length + ')'}</button>`}
       <a href=${'data:text/csv;charset=utf-8,' + encodeURIComponent('\ufeff' + csv(t))} download=${'sayl_table_' + (mi + 1) + '.csv'}>تنزيل الجدول (CSV)</a></div></div>`}
     ${((d.rest || []).length > 0 || (r.sources || []).length > 0 || (r.trace || []).length > 0) && html`<details style="font-size:13px;color:#475467"><summary style="cursor:pointer">المصادر والحدود وخطوات التحليل</summary>
      ${(r.sources || []).length > 0 && html`<ul>${r.sources.map(function (x) { return html`<li>${x.url ? html`<a href=${x.url} target="_blank" rel="noopener">${x.title}</a>` : x.title}${x.date ? ' — ' + x.date : ''}</li>`; })}</ul>`}
      ${(d.rest || []).length > 0 && html`<ul>${d.rest.map(function (x) { return html`<li>${x}</li>`; })}</ul>`}
      ${(r.trace || []).length > 0 && html`<ul>${r.trace.map(function (x) { return html`<li><span dir="ltr" style="font-family:'Geist Mono',monospace">${x.tool}</span> · ${x.status}${x.duration_ms != null ? ' · ' + x.duration_ms + ' ms' : ''}</li>`; })}</ul>`}
      ${(d.steps || []).map(function (x) { return html`<div>${x}</div>`; })}</details>`}
     <span style="font-size:11px;color:#98A2B3">${r.assistant === 'real' ? 'المساعد' : r.assistant === 'test' ? 'وضع الاختبار (دون نموذج لغوي)' : ''}</span>
    </div>`;
  })}
 ${s.busy && html`<div style="display:flex;gap:6px;align-items:center;color:#475467"><span>يحلّل السؤال</span>${[0, 1, 2].map(function (k) { return html`<span style=${'width:6px;height:6px;border-radius:50%;background:#1F4BFF;animation:dots 1.2s ' + (k * 0.2) + 's infinite'}></span>`; })}</div>`}
 <span ref=${this.setEnd}></span>
 </div>
 <form onSubmit=${function (e) { e.preventDefault(); self.ask(s.text); }} style="padding:12px 16px 16px;border-top:1px solid #EAECF0;display:flex;flex-direction:column;gap:8px">
  ${school && html`<span style="align-self:flex-start;display:inline-flex;align-items:center;gap:6px;font-size:13px;background:#F2F5FF;color:#1F4BFF;border-radius:14px;padding:3px 6px 3px 12px">مدرسة مختارة: ${school.ar}<button type="button" aria-label="إلغاء الاختيار" onClick=${function () { self.setState({ sel: null }); }} style="width:24px;height:24px;border:0;border-radius:12px;background:#fff;cursor:pointer">×</button></span>`}
  <div style="display:flex;gap:8px;align-items:center;border:1px solid #D0D5DD;border-radius:14px;background:#fff;padding:6px">
   <label for="ask" class="vh">سؤالك</label>
   <input id="ask" type="text" value=${s.text} onInput=${function (e) { self.setState({ text: e.target.value }); }} placeholder=${school ? 'سؤالك عن هذه المدرسة' : 'سؤالك عن المدارس أو المطر'} style="flex:1;min-width:0;border:0;outline:none;background:transparent;font:inherit;padding:8px 10px" />
   <button type="submit" aria-label="إرسال" disabled=${s.busy} style=${'width:44px;height:44px;border-radius:10px;border:0;color:#fff;display:flex;align-items:center;justify-content:center;cursor:pointer;background:' + (s.busy ? '#98A2B3' : '#1F4BFF')}><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M19 12H5M11 6l-6 6 6 6"/></svg></button>
  </div>
  <span style="font-size:12px;color:#667085">سَيل أداة للفحص الأولي، وليس نظام إنذار للفيضانات. عدم وجود جريان محسوب لا يضمن السلامة.</span>
 </form>
</section>

<section aria-label="الخريطة" style="flex:999 1 480px;min-width:0;padding:16px;display:flex;flex-direction:column;gap:12px">
 <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">
  <div role="group" aria-label="ماذا تعرض الخريطة" style="display:flex;gap:4px;padding:4px;background:#EAECF0;border-radius:12px">
   <button type="button" aria-pressed=${s.mode === 'runoff'} onClick=${function () { self.setState({ mode: 'runoff' }); }} style=${seg(s.mode === 'runoff')}>الجريان السطحي المحسوب</button>
   <button type="button" aria-pressed=${s.mode === 'hazard'} onClick=${function () { self.setState({ mode: 'hazard' }); }} style=${seg(s.mode === 'hazard')}>مؤشر خطر الفيضان (FHI)</button>
   <button type="button" aria-pressed=${s.mode === 'both'} onClick=${function () { self.setState({ mode: 'both' }); }} style=${seg(s.mode === 'both')}>الاثنان معًا</button>
  </div>
  <span style=${'flex:1 1 340px;min-height:' + (s.mode === 'both' ? 92 : 46) + 'px;font-size:14px;color:#475467'}>${s.mode === 'hazard' ? 'قابلية الأرض للفيضان في كل خلية مساحتها 100 متر. وهي ثابتة لا تتغيّر مع المطر.' : html`<b style=${'color:' + (uniform ? SCENARIO[1] : TOMORROW[1])}>${uniform ? 'سيناريو افتراضي: ' + s.wi + ' مم على كل المحافظة (ليس توقعًا)' : fok ? fc.label_ar : noFc ? 'لا يتوفر توقع للغد: بيانات غير كافية' : 'توقع الغد'}</b>${s.mode === 'both' ? '. الأحمر: جريان سطحي محسوب (\u2066Q\u00a0>\u00a00\u2069) مع قابلية مرتفعة أو مرتفعة جدًا للفيضان (FHI).' : ''}`}</span>
 </div>
 <div style="height:calc(100vh - 64px - 170px);min-height:480px;position:relative;border-radius:20px;background:#fff;border:1px solid #EAECF0;overflow:hidden">
  <${Map3D} key=${s.conv} lang="ar" mode=${s.mode} rain=${s.wi} forecast=${!uniform && fok ? fc : null} missing=${!uniform && !fok} highlight=${hl.join(',')} help=${true} streets=${true} h="100%" onPick=${function (x) { if (x) self.setState({ sel: x.id }); }} />
 </div>
 <div style="display:flex;flex-direction:column;gap:10px;background:#fff;border:1px solid #EAECF0;border-radius:16px;padding:12px 18px">
  <div style="display:flex;align-items:center;gap:16px">
  <label for="wi" style="font-weight:600;white-space:nowrap">ماذا لو أمطرت؟</label>
  <input id="wi" type="range" min="0" max="100" step=${Number.isInteger(s.wi) ? 1 : 'any'} value=${Math.min(100, s.wi)} aria-valuetext=${uniform ? s.wi + ' مم' : 'توقع الغد'} onInput=${function (e) { self.setState({ wi: Math.round(Number(e.target.value)), zero: false, rainNote: '' }); }} style="flex:1 1 0;min-width:120px" />
  <span style=${'flex:0 0 130px;white-space:nowrap;font-weight:600;color:' + (uniform ? SCENARIO[1] : TOMORROW[1])}>${uniform ? html`سيناريو <span dir="ltr" style="font-family:'Geist Mono',monospace">${s.wi}</span> مم` : 'توقع الغد'}</span>
  </div>
  ${s.mode === 'both' && bc ? html`<span style="display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:4px 14px;font-size:14px;color:#475467"><span><b style="color:#B42318">${bc.both}</b> جريان سطحي محسوب عند المدرسة وقابلية مرتفعة للفيضان</span><span><b style="color:#1F4BFF">${bc.runoff_only}</b> جريان محسوب فقط</span><span><b style="color:#93370D">${bc.hazard_only}</b> قابلية مرتفعة فقط</span>${bc.insufficient > 0 && html`<span style="color:#5925DC"><b>${bc.insufficient}</b> بيانات غير كافية</span>`}</span>` : s.mode !== 'both' && cnt ? html`<span style="display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:4px 14px;font-size:14px;color:#475467"><span><b style="color:#D92D20">${cnt.runoff_at_school}</b> جريان عند المدرسة</span><span><b style="color:#C2410C">${cnt.runoff_nearby}</b> ضمن 500 م</span><span><b style="color:#0B0D12">${cnt.no_modelled_runoff}</b> لا جريان ضمن 500 م</span>${cnt.insufficient_data > 0 && html`<span style="color:#5925DC"><b>${cnt.insufficient_data}</b> بيانات غير كافية</span>`}</span>` : ''}
  ${(beyond || s.rainNote) && html`<span style="font-size:13px;color:#93370D">${[beyond ? 'الخريطة والأرقام محسوبة لكمية ' + s.wi + ' مم، وهي أكبر من مدى الشريط (0 إلى 100 مم).' : '', s.rainNote].filter(Boolean).join(' ')}</span>`}
 </div>
</section>

<aside aria-label="التفاصيل" style="flex:0 1 340px;min-width:300px;background:#fff;border-right:1px solid #EAECF0;padding:22px 20px;display:flex;flex-direction:column;gap:18px">
 ${school ? html`
  <div style="display:flex;flex-direction:column;gap:2px"><span style="font-size:13px;color:#667085">المدرسة المختارة</span><h2 style="margin:0;font-size:20px;font-weight:700">${school.ar}</h2><span style="font-size:13px;color:#667085">${school.locality || ''} · <span dir="ltr" style="font-family:'Geist Mono',monospace">${school.id}</span></span></div>
  <div style=${'border-radius:14px;padding:14px 16px;display:flex;flex-direction:column;gap:6px;background:' + (stF ? ST[stF][0] : '#F2F4F7')}>
   ${badge(TOMORROW, 'توقع الغد')}
   <span style="font-size:13px;color:#475467;font-weight:500">${fok ? fc.label_ar : noFc ? 'لا يتوفر توقع للغد' : 'جارٍ قراءة التوقع…'}</span>
   ${stF && html`<span style=${'font-size:18px;font-weight:700;color:' + ST[stF][1]}>${stAr(map, stF)}</span>`}
   <span style="font-size:13px;color:#344054">${sf && sf.R != null ? html`المطر المتوقع هنا <b>${sf.R} مم</b>${sf.Q > 0 ? html`، والجريان السطحي المحسوب <b>${sf.Q_ar}</b>` : ''}.` : noFc ? 'لا تُحسب نتيجة لهذه المدرسة دون توقع للغد، ولا يُعرض توقع قديم مكانه.' : ''}</span>
   ${fok && bothLine(stF, school.k)}
   ${warnF.map(function (w) { return html`<span style="font-size:12px;color:#5925DC">${w}</span>`; })}
  </div>
  ${uniform && html`<div style=${'border-radius:14px;padding:14px 16px;display:flex;flex-direction:column;gap:6px;border:1px dashed ' + SCENARIO[1] + ';background:' + ST[stS][0]}>
   ${badge(SCENARIO, 'سيناريو افتراضي، ليس توقعًا')}
   <span style="font-size:13px;color:#475467;font-weight:500">${s.wi} مم على كل المحافظة</span>
   <span style=${'font-size:18px;font-weight:700;color:' + ST[stS][1]}>${stAr(map, stS)}</span>
   ${school.s != null && html`<span style="font-size:13px;color:#344054">${Q(s.wi, school.s) > 0 ? html`الجريان السطحي المحسوب في خلية المدرسة نحو <b>${Q(s.wi, school.s).toFixed(1).replace(/^0\.0$/, 'أقل من 0.1')} مم</b>.` : 'لا جريان سطحي محسوب في خلية المدرسة: هذا المطر لا يزيد على الفاقد الأولي قبل بدء الجريان (Ia).'}</span>`}
   ${bothLine(stS, school.k)}
   ${warnS.map(function (w) { return html`<span style="font-size:12px;color:#5925DC">${w}</span>`; })}
  </div>`}
  <span style="font-size:12px;color:#667085">${school.ia != null ? html`الفاقد الأولي قبل بدء الجريان (Ia) في خلية هذه المدرسة <b>${school.ia} مم</b>، ويبدأ الجريان عندما يزيد المطر عليه. ` : html`الفاقد الأولي قبل بدء الجريان (Ia) في هذه الخلية: <b>${stAr(map, 'insufficient_data')}</b>. `}النتيجة لخلية المدرسة والمنطقة حتى 500 متر حولها، ولا تقول إن كان الماء سيصل إلى المدرسة أو كم يكون عمقه.</span>
  <div style="border:1px solid #EAECF0;border-radius:14px;padding:14px 16px;display:flex;flex-direction:column;gap:8px">
   <span style="font-size:13px;color:#667085;font-weight:500">قابلية الأرض للفيضان (ثابتة لا تتغيّر مع المطر)</span>
   <span style=${'font-size:18px;font-weight:700;color:' + (CL[school.k] ? CL[school.k][1] : '#475467')}>${fhiAr(map, school.k)}${school.fhi != null ? html` <span dir="ltr" style="font-family:'Geist Mono',monospace;font-size:13px;color:#667085">FHI ${school.fhi}</span>` : ''}</span>
   <div style="display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:3px">${[1, 2, 3, 4, 5].map(function (k) { return html`<span style=${'height:8px;border-radius:2px;background:' + (k <= school.k ? CL[k][0] : '#F2F4F7')}></span>`; })}</div>
  </div>
  ${curve && html`<figure style="margin:0;border:1px solid #EAECF0;border-radius:14px;padding:14px 16px;display:flex;flex-direction:column;gap:8px">
   <figcaption style="font-size:14px;font-weight:600">كم جريانًا سطحيًا يُحسب في خلية المدرسة، حسب كمية المطر؟</figcaption>
   <svg viewBox="0 0 300 150" role="img" aria-label="منحنى الجريان المحسوب حسب كمية المطر" style="width:100%;height:auto;direction:ltr">
    <line x1="0" y1="130" x2="300" y2="130" stroke="#D0D5DD"/><line x1="0" y1="70" x2="300" y2="70" stroke="#F2F4F7"/><line x1="0" y1="10" x2="300" y2="10" stroke="#F2F4F7"/>
    <path d=${curve.d} fill="none" stroke="#1F4BFF" stroke-width="2.5" stroke-linejoin="round"/>
    <line x1=${curve.x} y1="10" x2=${curve.x} y2="130" stroke="#0B0D12" stroke-dasharray="3 3"/><circle cx=${curve.x} cy=${curve.y} r="5" fill="#1F4BFF" stroke="#fff" stroke-width="2"/>
    <text x="0" y="146" font-size="11" fill="#667085" font-family="Geist Mono, monospace">0</text><text x="300" y="146" font-size="11" fill="#667085" text-anchor="end" font-family="Geist Mono, monospace">${curve.ax.rain} mm</text><text x="4" y="66" font-size="11" fill="#667085" font-family="Geist Mono, monospace">${curve.ax.runoff / 2} mm</text>
   </svg>
   <span style="font-size:12px;color:#667085">مطر واحد على كل المحافظة، من 0 إلى ${curve.ax.rain} مم. الخط المتقطع: ${uniform ? 'السيناريو المختار، ' + s.wi + ' مم.' : 'السيناريو المختار.'}</span>
  </figure>`}
  <button type="button" onClick=${function () { self.ask('اعرض بطاقة المدرسة ' + school.ar); }} style="height:44px;border-radius:12px;border:0;background:#0B0D12;color:#fff;font-weight:600;cursor:pointer">اسأل المساعد عن هذه المدرسة</button>`
  : html`
  <span style="font-size:13px;color:#667085">محافظة نابلس، ${NS} مدرسة</span>
  <div style="border-radius:14px;padding:14px 16px;display:flex;flex-direction:column;gap:6px;background:#F5F7FF">
   ${badge(TOMORROW, 'توقع الغد')}
   <h2 style="margin:0;font-size:19px;font-weight:700;line-height:1.45">${!fc ? 'جارٍ قراءة التوقع…' : noFc ? 'بيانات غير كافية لكل المدارس (' + NS + ')' : fcAll ? 'جريان سطحي محسوب عند ' + counts.runoff_at_school + ' مدرسة، وضمن 500 م من ' + counts.runoff_nearby : 'لا جريان سطحي محسوب في مواقع المدارس أو ضمن 500 متر منها'}</h2>
   ${fok && html`<span style="font-size:14px;color:#475467">كمية الأمطار المتوقعة: ${fc.rain_min === fc.rain_max ? fc.rain_min : fc.rain_min + ' إلى ' + fc.rain_max} مم، ليوم ${fc.forecast_day} (بتوقيت فلسطين، نموذج ECMWF).</span>`}
   ${fok && html`<span style="font-size:14px;color:#475467">أقل كمية لبدء الجريان المحسوب في خلايا المدارس: أكثر من ${fc.lowest_threshold} مم.</span>`}
   ${fok && counts.insufficient_data > 0 && html`<span style="font-size:14px;color:#5925DC">بيانات غير كافية: ${counts.insufficient_data} مدرسة.</span>`}
   ${fok && bcF && html`<span style="font-size:14px;color:#B42318;font-weight:600">مدارس تجمع بين الجريان المحسوب والقابلية المرتفعة أو المرتفعة جدًا للفيضان: ${bcF.both} مدرسة.</span>`}
   ${noFc && html`<span style="font-size:14px;color:#475467">${fc.text_ar || ''} لا يُعرض توقع قديم على أنه توقع الغد، ولا تُعدّ المدارس بلا جريان.</span>`}
  </div>
  ${uniform && cntS && html`<div style=${'border-radius:14px;padding:14px 16px;display:flex;flex-direction:column;gap:6px;border:1px dashed ' + SCENARIO[1] + ';background:#FFFAF5'}>
   ${badge(SCENARIO, 'سيناريو افتراضي، ليس توقعًا')}
   <h2 style="margin:0;font-size:19px;font-weight:700;line-height:1.45">${s.wi} مم على كل المحافظة</h2>
   <span style="font-size:14px;color:#475467">جريان سطحي محسوب عند ${cntS.runoff_at_school} مدرسة، وضمن 500 م من ${cntS.runoff_nearby}، ولا جريان محسوب ضمن 500 م عند ${cntS.no_modelled_runoff}.${cntS.insufficient_data > 0 ? ' بيانات غير كافية: ' + cntS.insufficient_data + '.' : ''}</span>
   ${bcS && html`<span style="font-size:14px;color:#B42318;font-weight:600">مدارس تجمع بين الجريان المحسوب والقابلية المرتفعة أو المرتفعة جدًا للفيضان: ${bcS.both} مدرسة.</span>`}
  </div>`}
  <span style="font-size:13px;color:#667085">النتائج تساعد في تحديد المدارس التي تحتاج إلى مزيد من الدراسة، ولا تمثل توقعًا مباشرًا لحدوث الفيضان أو وصول المياه إلى المدرسة.</span>
  <figure style="margin:0;display:flex;flex-direction:column;gap:8px"><figcaption style="font-size:14px;font-weight:600">ما كمية الأمطار اللازمة قبل بدء الجريان السطحي المحسوب عند كل مدرسة؟</figcaption>
   <span style="font-size:13px;color:#475467">الفاقد الأولي (Ia) هو كمية المطر التي تُفقد قبل بدء الجريان السطحي، نتيجة تسرب المياه إلى التربة، واحتجازها على النباتات، وتجمعها في المنخفضات الصغيرة. يبدأ الجريان المحسوب عندما تتجاوز كمية المطر هذه القيمة.</span>
   ${need.map(function (n) { return html`<div style="display:flex;align-items:center;gap:10px;font-size:13px"><span style="flex:0 0 64px;color:#475467"><span dir="ltr">${n[0]}</span> مم</span><span style="flex:1;height:16px;background:#F2F4F7;border-radius:4px;overflow:hidden;display:flex"><span style=${'width:' + (n[1] / needMax * 100).toFixed(1) + '%;background:#1F4BFF;border-radius:4px'}></span></span><span style="flex:0 0 30px;font-family:'Geist Mono',monospace;text-align:left">${n[1]}</span></div>`; })}
   ${noIa > 0 && html`<span style="font-size:13px;color:#5925DC">${stAr(map, 'insufficient_data')}: ${noIa} مدرسة</span>`}
  </figure>
  <figure style="margin:0;display:flex;flex-direction:column;gap:8px"><figcaption style="font-size:14px;font-weight:600">المدارس حسب قابلية الأرض للفيضان</figcaption>
   ${hz.map(function (z) { return html`<div style="display:flex;align-items:center;gap:10px;font-size:13px"><span style="flex:0 0 84px;color:#475467">${fhiAr(map, z[0])}</span><span style="flex:1;height:16px;background:#F2F4F7;border-radius:4px;overflow:hidden;display:flex"><span style=${'width:' + (z[1] / hzMax * 100).toFixed(1) + '%;background:' + (CL[z[0]] ? CL[z[0]][0] : '#B692F6') + ';border-radius:4px'}></span></span><span style="flex:0 0 30px;font-family:'Geist Mono',monospace;text-align:left">${z[1]}</span></div>`; })}
  </figure>
  `}
</aside>
</main>

${s.palette && html`<div style="position:fixed;inset:0;z-index:50;display:flex;justify-content:center;align-items:flex-start;padding-top:110px">
 <button type="button" aria-label="إغلاق" onClick=${function () { self.setState({ palette: false }); }} style="position:absolute;inset:0;border:0;padding:0;background:rgba(16,24,40,.35);cursor:default"></button>
 <div role="dialog" aria-modal="true" aria-label="البحث والأوامر" style="position:relative;width:min(620px,92vw);background:#fff;border-radius:16px;box-shadow:0 24px 48px -12px rgba(16,24,40,.25);overflow:hidden">
  <div style="display:flex;align-items:center;gap:10px;padding:0 16px;border-bottom:1px solid #EAECF0">
   <label for="pq" class="vh">ابحث</label>
   <input id="pq" type="text" autoFocus value=${s.q} onInput=${function (e) { self.setState({ q: e.target.value, hi: 0 }); }} onKeyDown=${function (e) {
     if (e.key === 'Escape') self.setState({ palette: false });
     else if (e.key === 'ArrowDown') { e.preventDefault(); self.setState({ hi: Math.min(hi + 1, items.length - 1) }); }
     else if (e.key === 'ArrowUp') { e.preventDefault(); self.setState({ hi: Math.max(hi - 1, 0) }); }
     else if (e.key === 'Enter') { e.preventDefault(); if (items[hi]) items[hi].run(); }
   }} placeholder="اسم مدرسة، بلدة، أو سؤال" style="flex:1;height:56px;border:0;outline:none;font:inherit;font-size:17px;background:transparent" />
   <span dir="ltr" style="font-family:'Geist Mono',monospace;font-size:12px;color:#667085;border:1px solid #D0D5DD;border-radius:6px;padding:1px 6px">Esc</span>
  </div>
  <div style="max-height:380px;overflow:auto;padding:8px">${items.map(function (it, k) { return html`<button class="item" type="button" onClick=${it.run} style=${'width:100%;display:flex;align-items:center;gap:12px;padding:10px 12px;border:0;border-radius:10px;text-align:right;cursor:pointer;background:' + (k === hi ? '#F5F7FF' : 'transparent')}><span style="flex:0 0 auto;font-size:12px;color:#1F4BFF;background:#F2F5FF;border-radius:6px;padding:2px 8px">${it.kind}</span><span style="flex:1">${it.t}</span></button>`; })}
   ${items.length === 0 && html`<p style="margin:0;padding:14px;color:#667085">لا نتائج.</p>`}</div>
 </div>
</div>`}
<div class="wipe" aria-hidden="true" style=${'clip-path:circle(' + (s.wipe ? '160%' : '0%') + ' at 50% 50%)'}></div>
</div>`;
    }
  }
  P.render(html`<${App} />`, document.getElementById('root'));
})();
