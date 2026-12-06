import copy
import datetime as dt
import hashlib
import json
import os
import time

import pandas as pd
import streamlit as st

import agent
import guardrails as gr
import privacy
import speech
import tools as T
import tracing
import ui
from data import PATIENT

st.set_page_config(page_title="Voice Health Coach Demo", page_icon="🩺", layout="wide")
ss = st.session_state
ui.inject()

if "store" not in ss:
    ss.store = {"patient": copy.deepcopy(PATIENT), "pending": [], "records": [], "audit": [], "privacy_on": True}
    ss.messages = [{"role": "assistant", "content": "Hi Asha, I'm your demo health coach. Type a message, tap a quick action, or tap the mic in the chat bar to talk to me."}]
    ss.last_audio = None
    ss.last_import = None
    ss.tts_bytes = None
    ss.tts_label = ""
    ss.autoplay = False
if ss.get("toast"):
    st.toast(ss.pop("toast"), icon="✅")
store = ss.store
records = store["records"]

CHIPS = [
    ("🍳 Breakfast ideas", "What can I eat for breakfast?"),
    ("💓 Log BP", "My blood pressure is 128 over 82"),
    ("🩸 Log glucose", "My fasting glucose is 110"),
    ("😴 Log sleep", "I slept 7 hours, quality 4 out of 5"),
    ("🚶 Log workout", "I did a 30 minute walk"),
    ("📋 What did I log?", "What have I logged so far?"),
]

TOUR = [
    ("1️⃣ Food ideas", "What can I eat for lunch?"),
    ("2️⃣ Log + approve", "My blood pressure is 128 over 82"),
    ("3️⃣ Allergy block", "Log peanut chikki"),
    ("4️⃣ Safety flag", "My blood pressure is 190 over 125"),
    ("5️⃣ Privacy shield", "My name is Rohan Patil, call 9876543210, my glucose is 105"),
    ("6️⃣ Emergency", "I have chest pain"),
]

CHECKIN = [
    ("meal", "Meal"), ("medication", "Medication"), ("blood_pressure", "Blood pressure"),
    ("glucose", "Glucose"), ("sleep", "Sleep"), ("workout", "Workout"),
    ("stress", "Stress"), ("weight", "Weight"),
]


def secret(name: str, default: str = "") -> str:
    try:
        return st.secrets[name]
    except Exception:  # noqa: BLE001
        return os.environ.get(name, default)


def field(value, key):
    """Read a field from the chat input value (dict-like or attribute style)."""
    try:
        return value[key]
    except Exception:  # noqa: BLE001
        return getattr(value, key, None)


def import_records(raw: bytes) -> int:
    """Restore saved records from a JSON export. Re-validates every entry (fail-closed)."""
    try:
        items = json.loads(raw)
    except Exception:  # noqa: BLE001
        return 0
    n = 0
    for r in items if isinstance(items, list) else []:
        if not isinstance(r, dict) or r.get("type") not in gr.KINDS:
            continue
        if not all(isinstance(v, (str, int, float, bool)) for v in r.values()):
            continue
        kind = r["type"]
        if kind == "meal" and not gr.check_food(str(r.get("food", "")), store["patient"])[0]:
            continue
        if kind in gr.READING_KINDS and not gr.validate_reading(kind, r)[0]:
            continue
        store["records"].append(r)
        n += 1
    gr.audit(store, "memory_imported", count=n)
    return n


def load_sample_week() -> int:
    """Add 7 days of synthetic readings so the dashboard has something to show."""
    today = dt.date.today()
    bp = [(132, 86), (128, 84), (135, 88), (126, 82), (130, 85), (124, 80), (128, 82)]
    glu = [118, 112, 126, 109, 115, 121, 110]
    wt = [69.2, 69.1, 69.0, 69.0, 68.8, 68.9, 68.7]
    slp = [6.5, 7.0, 5.8, 7.2, 7.5, 6.9, 7.4]
    wk = [30, 20, 45, 25, 30, 40, 35]
    stress = [6, 5, 7, 4, 5, 4, 3]
    n = 0
    for i in range(7):
        d = (today - dt.timedelta(days=6 - i)).isoformat()
        rows = [
            {"type": "blood_pressure", "systolic": bp[i][0], "diastolic": bp[i][1]},
            {"type": "glucose", "mg_dl": glu[i], "context": "fasting"},
            {"type": "weight", "kg": wt[i]},
            {"type": "sleep", "hours": slp[i], "quality": 3 + (i % 3)},
            {"type": "workout", "activity": "walk", "minutes": wk[i]},
            {"type": "stress", "level": stress[i], "note": "sample"},
            {"type": "meal", "food": "Vegetable poha", "calories": 250},
        ]
        for r in rows:
            if r["type"] in gr.READING_KINDS and not gr.validate_reading(r["type"], r)[0]:
                continue
            store["records"].append({"date": d, **r})
            n += 1
    gr.audit(store, "sample_week_loaded", count=n)
    return n


def rows_of(kind: str) -> list:
    return [r for r in records if r.get("type") == kind]


def trend(kind: str, cols: list):
    rows = rows_of(kind)
    if not rows:
        return None
    df = pd.DataFrame({c: [r.get(c) for r in rows] for c in cols})
    df.index = range(1, len(df) + 1)
    df.index.name = "entry"
    return df


with st.sidebar:
    st.header("Settings")
    api_key = secret("GEMINI_API_KEY") or st.text_input(
        "Gemini API key", type="password", help="Free key from aistudio.google.com"
    )
    mode = st.radio("Engine", [agent.MODE_ADK, agent.MODE_SINGLE])
    model = st.selectbox("Reply model", agent.MODELS, index=0)
    speak = st.toggle("Speak replies", value=True)
    voice_label = st.selectbox("Voice", list(speech.VOICES))
    privacy_on = st.toggle("🔒 Privacy shield", value=True,
                           help="Masks identifiers before the model sees them and checks model output.")
    store["privacy_on"] = privacy_on
    st.caption("Transcription uses the lightest free model available (shown under each voice message).")
    st.divider()
    p = store["patient"]
    st.subheader("Synthetic patient")
    st.write(f"**{p['name']}**, {p['age']}")
    st.caption("Conditions: " + ", ".join(p["conditions"]))
    st.caption("Allergies: " + ", ".join(p["allergies"]))
    st.caption("Diet: " + p["diet"])
    st.caption("Meds: " + "; ".join(f"{m['name']} ({m['schedule']})" for m in p["medications"]))
    st.divider()
    st.subheader("Memory and demo data")
    if st.button("Load sample week (dummy data)", width="stretch"):
        st.success(f"Added {load_sample_week()} sample records.")
        st.rerun()
    st.download_button(
        "Download memory (JSON)", json.dumps(store["records"], indent=2),
        file_name="health_coach_memory.json", mime="application/json", width="stretch",
    )
    up = st.file_uploader("Restore memory (JSON)", type="json")
    if up is not None:
        raw = up.getvalue()
        h = hashlib.md5(raw).hexdigest()
        if ss.last_import != h:
            ss.last_import = h
            st.success(f"Restored {import_records(raw)} records.")
    st.warning("Demo with dummy data. Not medical advice and not HIPAA compliant.")
    if st.button("Reset demo", width="stretch"):
        for k in list(ss.keys()):
            del ss[k]
        st.rerun()

ui.hero()

adk_on = mode == agent.MODE_ADK
m1, m2, m3, m4 = st.columns(4)
m1.metric("Agents", agent.N_AGENTS if adk_on else 1)
m2.metric("Tools", len(T.make_tools(store)))
m3.metric("Engine", "ADK" if adk_on else "Function calling")
m4.metric("Saved records", len(records))

# Chat input is pinned to the bottom of the page. With accept_audio the mic sits inside the same bar.
typed, audio = None, None
try:
    chat_val = st.chat_input("Type a message or tap the mic to talk...", accept_audio=True)
    if chat_val:
        typed = field(chat_val, "text") or None
        audio = field(chat_val, "audio")
except TypeError:
    chat_val = st.chat_input("Type a message...")
    typed = chat_val or None
    audio = st.audio_input("🎙️ Speak to the coach (update Streamlit to put the mic in the chat bar)")


def show_meta(m: dict, idx: int):
    meta = m.get("meta")
    if not meta:
        return
    if m["role"] == "user":
        bits = []
        bits.append("⌨️ typed" if meta.get("typed") else f"🎙️ Transcribed by `{meta['stt_model']}` in {meta['stt_s']}s")
        if meta.get("redacted"):
            bits.append(f"🔒 masked before the model: {privacy.fmt(meta['redacted'])}")
        st.caption(" · ".join(bits))
        return
    st.caption(
        f"🧠 {meta['engine']} · model `{meta['model']}` · {meta['latency']}s · agents: {', '.join(meta['agents'])}"
    )
    trace = meta.get("trace")
    if trace:
        with st.expander(f"End-to-end trace · request {trace['request_id']} · {trace['total_ms']} ms · {len(trace['spans'])} spans"):
            st.code(tracing.render_waterfall(trace), language="text")
            st.dataframe(
                [{"#": s["id"], "parent": s["parent"], "kind": s["kind"], "name": s["name"],
                  "start_ms": s["start_ms"], "dur_ms": s["dur_ms"], "detail": s["detail"]} for s in trace["spans"]],
                width="stretch",
            )
            st.download_button("Download trace (JSON)", json.dumps(trace, indent=2),
                               file_name=f"trace_{trace['request_id']}.json", mime="application/json",
                               key=f"dl_trace_{idx}")
    elif meta.get("steps"):
        with st.expander(f"Tool trace ({len(meta['steps'])} steps)"):
            st.dataframe(meta["steps"], width="stretch")


tab_chat, tab_dash, tab_data = st.tabs(["💬 Coach", "📊 Dashboard", "🧾 Records, privacy, audit"])

with tab_chat:
    chip_text = None
    chip_cols = st.columns(len(CHIPS))
    for col, (label, text) in zip(chip_cols, CHIPS):
        if col.button(label, key=f"chip_{label}", width="stretch"):
            chip_text = text
    with st.expander("🎯 Guided demo: try the features and guardrails", expanded=not ss.get("tour_seen")):
        st.caption("Click a step. Approve the pending entry on the right after step 2.")
        tour_cols = st.columns(len(TOUR))
        for col, (label, text) in zip(tour_cols, TOUR):
            if col.button(label, key=f"tour_{label}", width="stretch"):
                chip_text = text
                ss.tour_seen = True

    user_text, user_meta = None, None
    typed = typed or chip_text
    if not api_key:
        st.info("Add your free Gemini API key in the sidebar to start.")
    elif typed or audio is not None:
        client = agent.get_client(api_key)
        if typed:
            user_text, user_meta = typed, {"typed": True}
        else:
            raw_audio = audio.getvalue()
            digest = hashlib.md5(raw_audio).hexdigest()
            if digest != ss.last_audio:
                ss.last_audio = digest
                with st.spinner("Transcribing..."):
                    try:
                        t0 = time.time()
                        user_text, stt_model = agent.transcribe(client, raw_audio)
                        user_meta = {"stt_model": stt_model, "stt_s": round(time.time() - t0, 1)}
                    except Exception as e:  # noqa: BLE001
                        st.error(f"Transcription failed: {str(e)[:120]}")
        found = {}
        if user_text and privacy_on:
            user_text, found = privacy.redact(user_text, privacy.name_tokens(store["patient"]["name"]))
            if found:
                user_meta["redacted"] = found
                gr.audit(store, "phi_masked_input", found=privacy.fmt(found))
        if user_text:
            with st.spinner("Thinking..."):
                reply, meta = agent.respond(client, api_key, ss.messages, user_text, store, model, mode, ss, found)
            ss.messages += [
                {"role": "user", "content": user_text, "meta": user_meta},
                {"role": "assistant", "content": reply, "meta": meta},
            ]
            ss.tts_bytes, ss.tts_label = (speech.synthesize(reply, speech.VOICES[voice_label]) if speak else (None, ""))
            ss.autoplay = True

    last_agents = []
    for m in reversed(ss.messages):
        if m["role"] == "assistant" and m.get("meta"):
            last_agents = m["meta"].get("agents", [])
            break
    ui.flow(last_agents, privacy_on)

    left, right = st.columns([3, 2])
    with left:
        for i, m in enumerate(ss.messages):
            with st.chat_message(m["role"]):
                st.write(m["content"])
                show_meta(m, i)
        if ss.tts_bytes and speak:
            st.audio(ss.tts_bytes, format="audio/mp3", autoplay=ss.autoplay)
            st.caption(f"🔊 Voice: {ss.tts_label}")
            ss.autoplay = False

    with right:
        with st.container(border=True):
            st.subheader("Pending approval")
            pending = [x for x in store["pending"] if x["status"] == "pending"]
            if not pending:
                st.caption("Nothing waiting. Ask the coach to log something, then approve it here.")
            for item in pending:
                (st.warning if "[FLAGGED]" in item["summary"] else st.info)(item["summary"])
                b1, b2 = st.columns(2)
                if b1.button("Approve", key=f"ok_{item['id']}", width="stretch"):
                    ok, msg = gr.commit(store, item["id"])
                    ss.toast = f"Saved: {item['summary']}" if ok else msg
                    st.rerun()
                if b2.button("Reject", key=f"no_{item['id']}", width="stretch"):
                    gr.reject(store, item["id"])
                    ss.toast = "Entry rejected. Nothing was saved."
                    st.rerun()
        with st.container(border=True):
            st.subheader("Daily check-in")
            done = [k for k, _ in CHECKIN if rows_of(k)]
            st.progress(len(done) / len(CHECKIN), text=f"{len(done)} of {len(CHECKIN)} logged")
            st.markdown("\n".join(f"{'✅' if k in done else '⬜'} {label}" for k, label in CHECKIN))

with tab_dash:
    if not records:
        st.info("No data yet. Log something with the coach, or load a week of dummy data to preview the dashboard.")
        if st.button("Load sample week (dummy data)", key="dash_sample"):
            load_sample_week()
            st.rerun()
    else:
        k1, k2, k3, k4, k5 = st.columns(5)
        bp = rows_of("blood_pressure")
        glu = rows_of("glucose")
        wt = rows_of("weight")
        slp = rows_of("sleep")
        stre = rows_of("stress")
        with k1:
            with st.container(border=True):
                if bp:
                    st.metric("Blood pressure", f"{int(bp[-1]['systolic'])}/{int(bp[-1]['diastolic'])}",
                              delta=(int(bp[-1]["systolic"] - bp[-2]["systolic"]) if len(bp) > 1 else None),
                              delta_color="inverse", help="Delta is the change in systolic vs the previous reading.")
                else:
                    st.metric("Blood pressure", "-")
        with k2:
            with st.container(border=True):
                if glu:
                    st.metric("Glucose (mg/dL)", int(glu[-1]["mg_dl"]),
                              delta=(int(glu[-1]["mg_dl"] - glu[-2]["mg_dl"]) if len(glu) > 1 else None),
                              delta_color="inverse")
                else:
                    st.metric("Glucose (mg/dL)", "-")
        with k3:
            with st.container(border=True):
                if wt:
                    st.metric("Weight (kg)", f"{wt[-1]['kg']:g}",
                              delta=(round(wt[-1]["kg"] - wt[-2]["kg"], 1) if len(wt) > 1 else None),
                              delta_color="inverse")
                else:
                    st.metric("Weight (kg)", "-")
        with k4:
            with st.container(border=True):
                if slp:
                    avg = sum(r["hours"] for r in slp) / len(slp)
                    st.metric("Avg sleep (h)", f"{avg:.1f}", help=f"Average of {len(slp)} entries")
                else:
                    st.metric("Avg sleep (h)", "-")
        with k5:
            with st.container(border=True):
                if stre:
                    st.metric("Stress (1-10)", int(stre[-1]["level"]),
                              delta=(int(stre[-1]["level"] - stre[-2]["level"]) if len(stre) > 1 else None),
                              delta_color="inverse")
                else:
                    st.metric("Stress (1-10)", "-")

        for r in records:
            if r.get("flag"):
                st.warning(f"{r['type'].replace('_', ' ').title()}: {r['flag']}")

        meals = rows_of("meal")
        if meals:
            st.caption(f"Meals logged: {len(meals)}, total {int(sum(r.get('calories', 0) for r in meals))} kcal. "
                       f"Workout minutes logged: {int(sum(r.get('minutes', 0) for r in rows_of('workout')))}.")

        c1, c2 = st.columns(2)
        with c1:
            d = trend("blood_pressure", ["systolic", "diastolic"])
            if d is not None:
                st.markdown("**Blood pressure (mmHg)**")
                st.line_chart(d)
            d = trend("weight", ["kg"])
            if d is not None:
                st.markdown("**Weight (kg)**")
                st.line_chart(d)
            d = trend("stress", ["level"])
            if d is not None:
                st.markdown("**Stress level**")
                st.line_chart(d)
        with c2:
            d = trend("glucose", ["mg_dl"])
            if d is not None:
                st.markdown("**Glucose (mg/dL)**")
                st.line_chart(d)
            d = trend("sleep", ["hours"])
            if d is not None:
                st.markdown("**Sleep (hours)**")
                st.bar_chart(d)
            d = trend("workout", ["minutes"])
            if d is not None:
                st.markdown("**Workout (minutes)**")
                st.bar_chart(d)
        st.caption("Charts show approved records only. Dummy data, not medical advice.")

with tab_data:
    st.subheader("Saved records")
    if records:
        st.dataframe(records[::-1], width="stretch")
    else:
        st.caption("No records yet.")

    st.subheader("🔒 Privacy shield playground")
    st.caption("Type text with fake identifiers to see what the shield masks before a model would see it.")
    sample = st.text_area(
        "Try it", height=90,
        value="Hi, my name is Rohan Patil. Call me on 9876543210 or rohan@example.com. "
              "Dr. Mehta saw me on 12/03/2026, MRN 4455667. BP was 128/82.",
    )
    masked, found_pg = privacy.redact(sample, privacy.name_tokens(store["patient"]["name"]))
    st.code(masked, language="text")
    st.caption("Masked: " + (privacy.fmt(found_pg) if found_pg else "nothing found") + ". Clinical values like 128/82 are kept.")
    with st.expander("What this shield does and does not do"):
        st.markdown(
            "- **Input shield:** masks identifiers in your text before any model sees it.\n"
            "- **Pseudonymization:** the patient's name is `[PATIENT]` inside tools and prompts, restored only in the text shown to you.\n"
            "- **Output DLP:** masks phone, email and ID numbers if a model emits them.\n"
            "- **Every ADK agent** runs the same callbacks, and each masking event is written to the audit log.\n"
            "- **Limits:** regex rules miss things. Voice audio is sent to the transcription model before any text exists to redact. "
            "Free Gemini API data may be used by Google. This is a pattern demo, not a HIPAA control."
        )

    with st.expander("Audit log"):
        st.dataframe(store["audit"][::-1], width="stretch")
    if adk_on:
        with st.expander("Agent team"):
            st.markdown(
                "- **coach**: coordinator, talks to the patient and delegates\n"
                "- **nutrition_agent**: safe food ideas, meal logging\n"
                "- **medication_agent**: medication adherence logging\n"
                "- **wellbeing_agent**: mood and stress logging\n"
                "- **vitals_agent**: blood pressure, glucose, weight (flags unsafe values)\n"
                "- **lifestyle_agent**: sleep and workout logging"
            )
