import json
from datetime import time as dtime, timedelta

import pandas as pd
import streamlit as st

from agent import hm, load_rules
from dataset import load_frames
from pipeline import run
from qa import Analyst

st.set_page_config(page_title="Drone Security Analyst", page_icon="🛰️", layout="wide")
st.markdown("""
<style>
.block-container{padding-top:1.5rem;max-width:1250px}
.hero{background:linear-gradient(120deg,#0f172a,#1e3a8a);color:#fff;padding:22px 28px;border-radius:14px;margin-bottom:14px}
.hero h1{margin:0;font-size:1.7rem}.hero p{margin:4px 0 0;opacity:.85}
.sev{display:inline-block;padding:2px 10px;border-radius:999px;font-size:.75rem;font-weight:700;color:#fff}
.CRITICAL{background:#b91c1c}.HIGH{background:#ea580c}.MEDIUM{background:#ca8a04}.LOW{background:#2563eb}
</style>""", unsafe_allow_html=True)


@st.cache_resource
def boot():
    agent, idx = run()
    return agent, idx, Analyst(agent, idx)


agent, idx, analyst = boot()
alerts, logs = idx.alerts(), idx.logs()
ICON = {"CRITICAL": "🚨", "HIGH": "🔴", "MEDIUM": "🟠", "LOW": "🟡"}

st.markdown("""<div class="hero"><h1>🛰️ Drone Security Analyst Agent</h1>
<p>A docked drone patrols the property 24/7. The agent turns telemetry + video frames into logs, alerts and a searchable frame index.</p></div>""",
            unsafe_allow_html=True)

tab_over, tab_alerts, tab_logs, tab_idx, tab_replay, tab_ask, tab_sys = st.tabs(
    ["📊 Overview", "🚨 Alerts", "📝 Logs", "🔎 Frame index", "▶️ Replay", "💬 Ask the agent", "⚙️ Rules & scale"])

with tab_over:
    st.info(f"**AI summary:** {analyst.summary()}")
    c = st.columns(5)
    c[0].metric("Frames indexed", idx.frame_count())
    c[1].metric("Log entries", len(logs))
    c[2].metric("Alerts", len(alerts))
    c[3].metric("Critical", sum(a["severity"] == "CRITICAL" for a in alerts))
    c[4].metric("Truck entries today", agent.entries.get("blue ford f150 truck", 0))
    l, r = st.columns(2)
    with l:
        st.subheader("Activity by hour")
        df = pd.DataFrame(logs)
        df = df[df.category != "clear"]
        by = df.groupby(df.ts // 60).size().reindex(range(24), fill_value=0)
        st.bar_chart(by.rename("events"))
    with r:
        st.subheader("Alerts by severity")
        sev = pd.Series([a["severity"] for a in alerts]).value_counts().reindex(["CRITICAL", "HIGH", "MEDIUM", "LOW"]).dropna()
        st.bar_chart(sev)
    st.subheader("Objects seen")
    st.dataframe(pd.DataFrame(idx.object_counts()).rename(columns={"n": "sightings"})[["display", "category", "sightings", "first", "last"]],
                 width="stretch", hide_index=True)

with tab_alerts:
    pick = st.multiselect("Severity", ["CRITICAL", "HIGH", "MEDIUM", "LOW"], default=["CRITICAL", "HIGH", "MEDIUM", "LOW"])
    for a in alerts:
        if a["severity"] in pick:
            with st.container(border=True):
                st.markdown(f"{ICON[a['severity']]} <span class='sev {a['severity']}'>{a['severity']}</span> &nbsp; **{a['message']}**",
                            unsafe_allow_html=True)
                st.caption(f"Rule: `{a['rule']}` · Frame {a['frame_id']} · Zone: {a['zone']}")
                st.markdown(f"**Recommended action:** {a['recommendation']}")

with tab_logs:
    q = st.text_input("Filter logs", placeholder="e.g. truck, garage, 12:00")
    show_clear = st.checkbox("Include 'area clear' entries", value=False)
    ldf = pd.DataFrame(logs)
    if not show_clear:
        ldf = ldf[ldf.category != "clear"]
    if q:
        ldf = ldf[ldf.apply(lambda r: q.lower() in (r.message + r.context).lower(), axis=1)]
    st.dataframe(ldf[["time", "message", "context", "level"]], width="stretch", hide_index=True)

with tab_idx:
    st.caption("Frame-by-frame index (SQLite + FTS5). Try: object = truck → *all truck events*.")
    a, b, c2, d = st.columns([1, 1, 2, 2])
    obj = a.selectbox("Object", ["(any)", "truck", "van", "car", "person", "vehicle", "animal", "smoke", "fire"])
    loc = b.selectbox("Location", ["(any)"] + idx.locations())
    rng = c2.slider("Time range", value=(dtime(0, 0), dtime(23, 59)), step=timedelta(minutes=5), format="HH:mm")
    txt = d.text_input("Text search", placeholder="e.g. gate, rooftop, headlights")
    rows = idx.query(object=None if obj == "(any)" else obj, start=rng[0].hour * 60 + rng[0].minute,
                     end=rng[1].hour * 60 + rng[1].minute, location=None if loc == "(any)" else loc, text=txt or None)
    st.write(f"**{len(rows)}** frames match")
    st.dataframe(pd.DataFrame(rows)[["id", "time", "location", "objects", "description", "altitude", "battery"]] if rows else pd.DataFrame(),
                 width="stretch", hide_index=True)

with tab_replay:
    st.caption("Scrub through the patrol: see each frame, what the agent detected, and the alerts raised so far.")
    frames = load_frames()
    t = st.select_slider("Frame time", options=[f["time"] for f in frames], value="00:10")
    f = next(x for x in frames if x["time"] == t)
    col1, col2 = st.columns(2)
    with col1:
        st.markdown(f"#### Frame `{f['id']}` · {f['time']}")
        st.markdown(f"> {f['description']}")
        m = st.columns(3)
        m[0].metric("Location", f["location"]); m[1].metric("Altitude", f"{f['altitude']} m"); m[2].metric("Battery", f"{f['battery']}%")
        st.markdown("**Detected:** " + (idx.query(start=f["ts"], end=f["ts"])[0]["objects"] or "nothing of interest"))
        for l in [x for x in logs if x["frame_id"] == f["id"]]:
            st.success(f"{l['message']}" + (f"  \n_{l['context']}_" if l["context"] else ""))
    with col2:
        st.markdown("#### Alerts raised so far")
        sofar = [a for a in alerts if a["ts"] <= f["ts"]]
        for a in reversed(sofar[-6:]):
            st.markdown(f"{ICON[a['severity']]} **{a['time']}** {a['message']}")
        if not sofar:
            st.write("None yet.")

with tab_ask:
    st.caption("Ask follow-ups. Offline retrieval by default; uses Claude if `ANTHROPIC_API_KEY` is set.")
    if "chat" not in st.session_state:
        st.session_state.chat = []
    sugg = ["What objects were in the video?", "How many times did the truck enter?", "Show all truck events",
            "Was there anything suspicious at night?", "Which alerts are critical?"]
    cols = st.columns(len(sugg))
    for cc, s in zip(cols, sugg):
        if cc.button(s, width="stretch"):
            st.session_state.pending = s
    q = st.chat_input("Ask about the patrol…") or st.session_state.pop("pending", None)
    if q:
        st.session_state.chat += [{"role": "user", "content": q}, {"role": "assistant", "content": analyst.ask(q)}]
    for m in st.session_state.chat:
        st.chat_message(m["role"]).markdown(m["content"])

with tab_sys:
    l, r = st.columns(2)
    with l:
        st.subheader("Alert rules (editable config)")
        st.code(json.dumps(load_rules(), indent=2), language="json")
        st.markdown("""**Rules implemented:** after-hours person · loitering (continuous presence ≥ N min) ·
restricted zone · unrecognised vehicle at night · repeat vehicle entry · smoke/fire · low battery · altitude limit.""")
    with r:
        st.subheader("Pipeline")
        st.code("""telemetry + frames
   │  (queue per drone)
   ▼
Detector (VLM / rules)  ──► structured objects
   ▼
Agent (context memory: entries, last seen, presence streaks)
   ├──► Rules engine ──► Alerts (severity + action) ──► notify
   ├──► Logs
   └──► Frame index (SQLite FTS5 → vector DB at scale)
              ▲
   Q&A / summary (retrieval → LLM)""", language="text")
        st.subheader("How it scales")
        st.markdown("""- **Ingest:** one queue partition per drone (Kafka/SQS); stateless workers.
- **Cost:** sample frames, only call the VLM when a cheap motion/change filter fires.
- **State:** agent memory per property in Redis; durable events in Postgres/TimescaleDB.
- **Search:** SQLite FTS5 → pgvector/Qdrant with CLIP embeddings for semantic search.
- **Q&A:** retrieve relevant frames first, then LLM — context stays small for any video length.""")
