"""Arabic chat-and-map interface (Step 9.2).

Run from the project folder:   streamlit run app/streamlit_app.py

Talks to the assistant only through the H9 contract (app/contract.py, docs/INTERFACE_CONTRACT.md). Until
assistant/agent.py (Step 9.1) exists, it uses the test assistant (app/mock_agent.py), which calls the real MCP
tools without a language model. The interface itself never reads forecast or screening files: everything about
the rain comes from the answer.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import config  # noqa: E402,F401  (first: PROJ paths)

import streamlit as st  # noqa: E402
from streamlit_folium import st_folium  # noqa: E402

from app import components as ui  # noqa: E402
from app import mock_agent  # noqa: E402
from app.contract import normalize_response, validate_response  # noqa: E402

try:  # the real assistant (Step 9.1), when it is in the project
    from assistant.agent import answer as real_answer  # type: ignore
except Exception:  # noqa: BLE001
    real_answer = None

st.set_page_config(page_title="فحص تعرّض المدارس لخطر الفيضان — نابلس", page_icon="🌧️", layout="wide")
st.markdown(ui.RTL_CSS, unsafe_allow_html=True)

ss = st.session_state
for k, v in {"messages": [], "selection": None, "context": None, "layers": [], "seen": {}, "pending": None,
             "map_note": None}.items():
    ss.setdefault(k, v)

# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.header("الإعدادات")
    agents = (["المساعد الحقيقي"] if real_answer else []) + ["مساعد تجريبي (أدوات MCP بدون نموذج لغوي)"]
    agent_name = st.radio("المساعد", agents, index=0)
    technical = st.toggle("عرض التفاصيل التقنية", value=False,
                          help="العرض البسيط: الإجابة والخريطة والجدول والمصادر. التفاصيل التقنية: نظام الإحداثيات، استدعاءات الأدوات، JSON.")
    st.subheader("طبقات الخريطة")
    show_fhi = st.toggle("فئات مؤشر خطر الفيضان (FHI)", value=True)
    fhi_opacity = st.slider("شفافية طبقة FHI", 0.1, 1.0, 0.55, 0.05)
    show_schools = st.toggle("المدارس (323 مدرسة)", value=True)
    show_boundary = st.toggle("حدود محافظة نابلس", value=True)
    st.markdown("**مفتاح FHI:** " + " ".join(
        f"<span style='background:{c};padding:0 8px;border-radius:3px'>&nbsp;</span> {ui.FHI_LABELS_AR[k]}"
        for k, c in ui.FHI_COLORS.items()), unsafe_allow_html=True)
    if st.button("محادثة جديدة", width="stretch"):
        for k in ("messages", "layers"):
            ss[k] = []
        ss.selection = ss.context = ss.map_note = None
        st.rerun()
    st.markdown(f"<div class='credits'>{ui.CREDITS_HTML}</div>", unsafe_allow_html=True)

answer_fn = real_answer if agent_name == "المساعد الحقيقي" else mock_agent.answer

st.title("🌧️ فحص تعرّض المدارس لخطر الفيضان — نابلس")
st.caption(ui.DISCLAIMER_AR)

chat_col, map_col = st.columns([5, 6], gap="medium")


# ------------------------------------------------------------------ helpers
def ask(text: str) -> None:
    ss.messages.append({"role": "user", "content": text, "selection": ss.selection})
    history = [{"role": m["role"], "content": m["content"]} for m in ss.messages]
    with st.spinner("جارٍ تحليل السؤال…"):
        try:
            raw = answer_fn(history, ss.selection, ss.context)
        except Exception as e:  # noqa: BLE001
            raw = {"status": "error", "text": "تعذّر الاتصال بالمساعد.", "trace": [
                {"tool": "answer", "arguments": {}, "result_summary": f"{type(e).__name__}: {e}", "status": "error"}]}
    r = normalize_response(raw)
    r["_problems"] = validate_response(r)
    ss.messages.append({"role": "assistant", "content": r["text"], "response": r})
    ss.context = r["context"] or ss.context
    if r["layers"]:
        ss.layers = r["layers"]
        ss.map_note = ui.forecast_badge(r["technical"])   # the map says which rain its layers use
    ss.selection = None          # a selection goes with one question; follow-ups use the returned context


def render_response(r: dict, i: int) -> None:
    tech = r.get("technical") or {}
    badge = ui.forecast_badge(tech)
    if badge:
        (st.info if tech.get("scenario") else st.caption)(badge)
    st.markdown(r["text"], unsafe_allow_html=True)
    if r.get("options"):
        cols = st.columns(len(r["options"]))
        for j, (c, opt) in enumerate(zip(cols, r["options"])):
            if c.button(opt, key=f"opt_{i}_{j}"):
                ss.pending = opt
                st.rerun()
    for note in ui.warning_notes(tech):
        st.caption(f"ℹ️ {note}")
    must, rest = ui.split_limitations(r.get("limitations") or [], tech.get("limitation_keys"))
    for lim in must:
        st.warning(lim, icon="⚠️")
    if rest:
        with st.expander(f"حدود النتائج ({len(rest)})"):
            for lim in rest:
                st.markdown(f"- {lim}")
    df = ui.table_frame(r.get("table"))
    if df is not None:
        st.markdown(f"**{r['table'].get('title_ar', 'جدول')}**")
        st.dataframe(df, width="stretch", hide_index=True)
        st.download_button("⬇️ تنزيل الجدول (CSV)", ui.csv_bytes(df), file_name=f"table_{i}.csv",
                           mime="text/csv", key=f"dl_{i}")
    if r.get("sources"):
        with st.expander("المصادر"):
            for s in r["sources"]:
                line = f"[{s.get('title')}]({s['url']})" if s.get("url") else s.get("title", "")
                st.markdown(f"- {line}" + (f" — {s['date']}" if s.get("date") else ""))
    with st.expander(f"خطوات التحليل (الأدوات المستخدمة: {len(r.get('trace') or [])})"):
        st.dataframe(ui.trace_frame(r.get("trace")), width="stretch", hide_index=True)
        for line in ui.school_selection_notes(r.get("technical") or {}) + ui.document_store_notes(r.get("technical") or {}):
            st.caption(line)
    if technical:
        with st.expander("تفاصيل تقنية"):
            st.json(r.get("technical") or {})
            if r.get("_problems"):
                st.error("الإجابة لا تطابق العقد: " + "؛ ".join(r["_problems"]))
            st.code(json.dumps({k: v for k, v in r.items() if k != "_problems"}, ensure_ascii=False, indent=1,
                               default=str)[:20000], language="json")


# ------------------------------------------------------------------ map
with map_col:
    if ss.get("map_note"):
        st.caption(ss.map_note)
    m = ui.build_map(show_fhi, show_schools, show_boundary, ss.selection, ss.layers, fhi_opacity)
    state = st_folium(m, key="map", height=640, use_container_width=True,
                      returned_objects=["last_clicked", "last_active_drawing", "last_object_clicked"])
    new_sel = ui.selection_from_map(state, ss.seen)
    if state:
        ss.seen = ui.map_signature(state)
    if new_sel:
        ss.selection = new_sel
        st.rerun()
    st.caption("انقر على الخريطة لاختيار نقطة، أو ارسم مضلعاً/مستطيلاً بأدوات الرسم، أو انقر على مدرسة، أو اكتب اسم مكان في المحادثة.")

# ------------------------------------------------------------------ chat
with chat_col:
    sel_cols = st.columns([4, 1])
    sel_cols[0].markdown(f"<span class='selection-chip'>{ui.describe_selection(ss.selection)}</span>",
                         unsafe_allow_html=True)
    if ss.selection and sel_cols[1].button("إلغاء", key="clear_sel"):
        ss.selection = None
        st.rerun()
    box = st.container(height=560)
    with box:
        if not ss.messages:
            st.info("اسأل عن نقطة أو منطقة أو مدرسة في محافظة نابلس. أمثلة:")
            for j, ex in enumerate(ui.EXAMPLES):
                if st.button(ex, key=f"ex_{j}"):
                    ss.pending = ex
                    st.rerun()
        for i, msg in enumerate(ss.messages):
            with st.chat_message(msg["role"]):
                if msg["role"] == "user":
                    st.markdown(msg["content"])
                    if msg.get("selection"):
                        st.caption(ui.describe_selection(msg["selection"]))
                else:
                    render_response(msg["response"], i)
    typed = st.chat_input("اكتب سؤالك بالعربية…")
    text = typed or ss.pending
    if text:
        ss.pending = None
        ask(text)
        st.rerun()

st.markdown(f"<div class='credits'>{ui.CREDITS_HTML}</div>", unsafe_allow_html=True)
