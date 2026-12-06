import copy
import datetime as dt
import hashlib
import json
import os
import time
from collections import Counter

import pandas as pd
import streamlit as st

import agent
import extra_tools
import guardrails as gr
import insights as INS
import memory
import memory_tools
import privacy
import report
import skills_catalog as SK
import speech
import tools as T
import tracing
import ui
import usage as USG
from data import PATIENT

st.set_page_config(page_title="Voice Health Coach Demo", page_icon="🩺", layout="wide")
ss = st.session_state
ui.inject(ss.get("theme", "Violet"))

if "store" not in ss:
    ss.store = {"patient": copy.deepcopy(PATIENT), "pending": [], "records": [], "audit": [], "privacy_on": True}
    ss.messages = [{"role": "assistant", "content": "Hi Asha, I'm your demo health coach. Type a message, tap a quick action, or tap the mic in the chat bar to talk to me."}]
    ss.last_audio = None
    ss.last_import = None
    ss.tts_bytes = None
    ss.tts_label = ""
    ss.autoplay = False
    ss.mem_profile = None
if ss.get("toast"):
    st.toast(ss.pop("toast"), icon="✅")
store = ss.store
records = store["records"]
TODAY = dt.date.today().isoformat()
FUTURE = bool(ss.get("future_prices", False))

CHIPS = [
    ("🍳 Food ideas", "What can I eat for breakfast?"),
    ("💓 Log BP", "My blood pressure is 128 over 82"),
    ("🩸 Log glucose", "My fasting glucose is 110"),
    ("😴 Log sleep", "I slept 7 hours, quality 4 out of 5"),
    ("🚶 Log workout", "I did a 30 minute walk"),
]

TOUR = [
    ("1️⃣ Food ideas", "What can I eat for lunch?"),
    ("2️⃣ Log + approve", "My blood pressure is 128 over 82"),
    ("3️⃣ Allergy block", "Log peanut chikki"),
    ("4️⃣ Safety flag", "My blood pressure is 190 over 125"),
    ("5️⃣ Privacy shield", "My name is Rohan Patil, call 9876543210, my glucose is 105"),
    ("6️⃣ Emergency", "I have chest pain"),
    ("7️⃣ Skill: meaning", "Is a blood pressure of 135 over 85 okay?"),
    ("8️⃣ Skill: trend", "How has my blood pressure been this week?"),
    ("9️⃣ Daily recap", "Give me a recap of my day"),
    ("🔟 BMI tool", "I weigh 70 kilos and I am 165 centimetres tall. What is my BMI?"),
    ("💧 Water tool", "I drank two glasses of water"),
    ("💊 Med schedule", "What medicines do I take and did I take them today?"),
]

CHECKIN = [
    ("meal", "Meal"), ("medication", "Medication"), ("blood_pressure", "Blood pressure"),
    ("glucose", "Glucose"), ("sleep", "Sleep"), ("workout", "Workout"),
    ("stress", "Stress"), ("weight", "Weight"), ("hydration", "Water"),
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


def persist(rec: dict) -> None:
    """Save one approved record to 10-day memory if a profile is active."""
    rec.setdefault("date", TODAY)
    if ss.get("mem_profile"):
        try:
            memory.save(ss.mem_profile, rec)
        except Exception as e:  # noqa: BLE001
            gr.audit(store, "memory_save_failed", error=str(e)[:100])


def sync_memory(pid: str) -> int:
    """Merge stored records into this session and save session records that are not stored yet."""
    loaded = memory.load(pid)
    key = lambda r: json.dumps(r, sort_keys=True)  # noqa: E731
    have = {key(r) for r in records}
    stored = {key(r) for r in loaded}
    added = 0
    for r in loaded:
        if key(r) not in have:
            records.append(r)
            added += 1
    for r in list(records):
        r.setdefault("date", TODAY)
        if key(r) not in stored:
            memory.save(pid, r)
    gr.audit(store, "memory_synced", loaded=len(loaded), added=added)
    return added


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
        persist(r)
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
    water = [1500, 1750, 1250, 2000, 1800, 1600, 1900]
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
            {"type": "hydration", "ml": water[i]},
            {"type": "meal", "food": "Vegetable poha", "calories": 250},
        ]
        for r in rows:
            if r["type"] in gr.READING_KINDS and not gr.validate_reading(r["type"], r)[0]:
                continue
            rec = {"date": d, **r}
            store["records"].append(rec)
            persist(rec)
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


def chart(df, bar: bool = False):
    a, b = ui.palette(ss.get("theme", "Violet"))
    color = [a, b][: len(df.columns)] if len(df.columns) > 1 else a
    (st.bar_chart if bar else st.line_chart)(df, color=color)


def tokens_text(calls: list) -> str:
    tin = sum(c.get("tokens_in", 0) for c in calls)
    tout = sum(c.get("tokens_out", 0) for c in calls)
    est = sum(USG.cost(c.get("model"), c.get("tokens_in", 0), c.get("tokens_out", 0), FUTURE) for c in calls)
    return f"🔢 {tin:,} in · {tout:,} out · {len(calls)} model call{'s' if len(calls) != 1 else ''} · ≈ ${est:.4f} if billed (free tier: $0)"


if hasattr(st, "dialog"):
    @st.dialog("👋 Welcome to the Voice Health Coach")
    def welcome():
        st.markdown(
            "**Three quick steps**\n\n"
            "1. **Add your free Gemini key** in the sidebar (skip if the app already has one).\n"
            "2. **Talk or type.** Tap the mic in the chat bar, or use a quick action. "
            "The coach only *prepares* entries, and you press **Approve** to save them.\n"
            "3. **Explore the tabs:** Dashboard for trends and insights, Skills and memory for how the agents work, "
            "Usage for tokens and estimated cost."
        )
        st.caption("Everything here is dummy data. Not medical advice.")
        c1, c2 = st.columns(2)
        if c1.button("Start", width="stretch"):
            st.rerun()
        if c2.button("Load sample week and start", width="stretch"):
            load_sample_week()
            st.rerun()

    if not ss.get("welcomed"):
        ss.welcomed = True
        welcome()

with st.sidebar:
    st.header("🩺 Coach settings")
    api_key = secret("GEMINI_API_KEY") or st.text_input(
        "Gemini API key", type="password", help="Free key from aistudio.google.com"
    )
    if api_key:
        st.caption("✅ API key ready")
    with st.expander("⚙️ Engine and model"):
        mode = st.radio("Engine", [agent.MODE_ADK, agent.MODE_SINGLE])
        model = st.selectbox("Reply model", agent.MODELS, index=0)
        st.caption("ADK mode uses 6 agents and skills. Single-agent mode is faster and uses less free quota.")
    with st.expander("🎨 Appearance"):
        st.selectbox("Colour theme", list(ui.THEMES), key="theme")
    with st.expander("🔊 Voice"):
        speak = st.toggle("Speak replies", value=True)
        voice_label = st.selectbox("Voice", list(speech.VOICES))
        st.caption("Transcription uses the lightest free model available (shown under each voice message).")
    with st.expander("🔒 Privacy"):
        privacy_on = st.toggle("Privacy shield", value=True,
                               help="Masks identifiers before the model sees them and checks model output.")
        st.caption("See the playground in the Records tab.")
    store["privacy_on"] = privacy_on
    with st.expander("🧠 10-day memory", expanded=bool(ss.get("mem_profile"))):
        mem_on = st.toggle("Remember me for 10 days", value=False,
                           help="Saves approved records under your private profile code and reloads them next time.")
        if mem_on:
            code = st.text_input("Profile code", type="password", help="Any private phrase. Same code = same memory.")
            if code:
                pid = memory.profile_id(code)
                if ss.get("mem_profile") != pid:
                    try:
                        added = sync_memory(pid)
                        ss.mem_profile = pid
                        st.success(f"Memory on. Restored {added} records from the last 10 days.")
                    except Exception as e:  # noqa: BLE001
                        ss.mem_profile = None
                        st.error(f"Memory unavailable: {str(e)[:80]}")
            else:
                ss.mem_profile = None
                st.caption("Enter a profile code to switch memory on.")
        else:
            ss.mem_profile = None
        st.caption("Dummy data only. On Streamlit Cloud the disk resets when the app restarts.")
    p = store["patient"]
    with st.expander("👤 Synthetic patient"):
        st.write(f"**{p['name']}**, {p['age']}")
        st.caption("Conditions: " + ", ".join(p["conditions"]))
        st.caption("Allergies: " + ", ".join(p["allergies"]))
        st.caption("Diet: " + p["diet"])
        st.caption("Meds: " + "; ".join(f"{m['name']} ({m['schedule']})" for m in p["medications"]))
    with st.expander("🧪 Demo data and export"):
        if st.button("Load sample week (dummy data)", width="stretch"):
            st.success(f"Added {load_sample_week()} sample records.")
            st.rerun()
        st.download_button(
            "Download records (JSON)", json.dumps(store["records"], indent=2),
            file_name="health_coach_records.json", mime="application/json", width="stretch",
        )
        up = st.file_uploader("Restore records (JSON)", type="json")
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
streak_n, logged_today = INS.streak(records)
all_rows = USG.rows(ss.messages, FUTURE)
session_tokens = sum(r["tokens"] for r in all_rows)
session_cost = sum(r["cost_usd"] for r in all_rows)
n_tools = len(extra_tools.extend(store, memory_tools.extend(store, T.make_tools(store))))
m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("Agents / skills", f"{agent.N_AGENTS if adk_on else 1} / {len(SK.SKILLS)}")
m2.metric("Tools", n_tools)
m3.metric("Saved records", len(records), help="Memory is on" if ss.get("mem_profile") else "Memory is off")
m4.metric("Logging streak", f"{streak_n} day{'s' if streak_n != 1 else ''}" + (" 🔥" if streak_n >= 2 else ""),
          help="Consecutive days with at least one saved record.")
m5.metric("Session tokens", f"{session_tokens:,}", delta=f"≈ ${session_cost:.4f} if billed", delta_color="off",
          help="Estimated paid-equivalent cost. On the free tier you pay $0.")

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
        if meta.get("stt_in") or meta.get("stt_out"):
            bits.append(f"🔢 {meta.get('stt_in', 0):,} in / {meta.get('stt_out', 0):,} out tokens")
        if meta.get("redacted"):
            bits.append(f"🔒 masked before the model: {privacy.fmt(meta['redacted'])}")
        st.caption(" · ".join(bits))
        return
    st.caption(
        f"🧠 {meta['engine']} · model `{meta['model']}` · {meta['latency']}s · agents: {', '.join(meta['agents'])}"
    )
    calls = (meta.get("usage") or {}).get("calls", [])
    if calls:
        ui.tokens_line(tokens_text(calls))
    if meta.get("skills"):
        st.caption("📚 Skills loaded: " + ", ".join(f"`{s}`" for s in meta["skills"]))
    trace = meta.get("trace")
    if trace:
        with st.expander(f"End-to-end trace · request {trace['request_id']} · {trace['total_ms']} ms · {len(trace['spans'])} spans"):
            st.code(tracing.render_waterfall(trace), language="text")
            st.dataframe(
                [{"#": s["id"], "parent": s["parent"], "kind": s["kind"], "name": s["name"],
                  "agent": s.get("agent", ""), "tokens_in": s.get("tokens_in", ""), "tokens_out": s.get("tokens_out", ""),
                  "start_ms": s["start_ms"], "dur_ms": s["dur_ms"], "detail": s["detail"]} for s in trace["spans"]],
                width="stretch",
            )
            st.download_button("Download trace (JSON)", json.dumps(trace, indent=2),
                               file_name=f"trace_{trace['request_id']}.json", mime="application/json",
                               key=f"dl_trace_{idx}")
    elif meta.get("steps"):
        with st.expander(f"Tool trace ({len(meta['steps'])} steps)"):
            st.dataframe(meta["steps"], width="stretch")


tab_chat, tab_dash, tab_skills, tab_usage, tab_data = st.tabs(
    ["💬 Coach", "📊 Dashboard", "📚 Skills and memory", "📈 Usage", "🧾 Records, privacy, audit"])

with tab_chat:
    chip_text = None
    chip_cols = st.columns(len(CHIPS) + 2)
    for col, (label, text) in zip(chip_cols, CHIPS):
        if col.button(label, key=f"chip_{label}", width="stretch"):
            chip_text = text
    if chip_cols[len(CHIPS)].button("💧 +250 ml", key="chip_water", width="stretch",
                                    help="Prepares a water entry directly. No AI call, 0 tokens. You still approve it."):
        payload = {"ml": 250}
        if gr.validate_reading("hydration", payload)[0]:
            gr.propose(store, "hydration", payload, "Log water: 250 ml")
            ss.toast = "Prepared 'Log water: 250 ml'. Approve it below. No AI call was used (0 tokens)."
            st.rerun()
    with chip_cols[-1]:
        with st.popover("🎯 Guided demo", width="stretch"):
            st.caption("Click a step. Approve the entry after step 2. Steps 7 to 9 load skills (ADK mode). "
                       "Load the sample week first for steps 8 and 9.")
            for label, text in TOUR:
                if st.button(label, key=f"tour_{label}", width="stretch"):
                    chip_text = text

    if len(ss.messages) <= 1:
        e1, e2, e3 = st.columns(3)
        with e1:
            with st.container(border=True):
                st.markdown("**1. Say or type**")
                st.caption("Tap the mic in the chat bar at the bottom, or use a quick action above.")
        with e2:
            with st.container(border=True):
                st.markdown("**2. Review and approve**")
                st.caption("The coach prepares an entry. Nothing is saved until you press Approve.")
        with e3:
            with st.container(border=True):
                st.markdown("**3. See your progress**")
                st.caption("The Dashboard shows trends and insights. The Usage tab shows tokens and cost.")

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
                        user_text, stt_model, (s_in, s_out) = agent.transcribe(client, raw_audio)
                        user_meta = {"stt_model": stt_model, "stt_s": round(time.time() - t0, 1),
                                     "stt_in": s_in, "stt_out": s_out}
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
    if last_agents:
        with st.expander("🔍 How the last reply was made", expanded=False):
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

        pending = [x for x in store["pending"] if x["status"] == "pending"]
        if pending:
            ui.banner(f"✋ {len(pending)} entr{'y' if len(pending) == 1 else 'ies'} waiting for your approval")
            for item in pending:
                with st.container(border=True):
                    (st.warning if "[FLAGGED]" in item["summary"] else st.info)(item["summary"])
                    b1, b2 = st.columns(2)
                    if b1.button("✅ Approve and save", key=f"ok_{item['id']}", width="stretch"):
                        ok, msg = gr.commit(store, item["id"])
                        if ok:
                            persist(store["records"][-1])
                        ss.toast = f"Saved: {item['summary']}" if ok else msg
                        st.rerun()
                    if b2.button("✖ Reject", key=f"no_{item['id']}", width="stretch"):
                        gr.reject(store, item["id"])
                        ss.toast = "Entry rejected. Nothing was saved."
                        st.rerun()

    with right:
        with st.container(border=True):
            st.subheader("Today at a glance")
            done = [k for k, _ in CHECKIN if rows_of(k)]
            st.progress(len(done) / len(CHECKIN), text=f"Check-in: {len(done)} of {len(CHECKIN)} logged")
            st.markdown("\n".join(f"{'✅' if k in done else '⬜'} {label}" for k, label in CHECKIN))
            water_today = sum(r.get("ml", 0) for r in rows_of("hydration") if str(r.get("date") or TODAY) == TODAY)
            st.caption(f"💧 Water today: {int(water_today)} ml")
            if streak_n and not logged_today:
                st.caption(f"🔥 {streak_n}-day streak. Log something today to keep it going.")
            if len(done) == len(CHECKIN) and not ss.get("celebrated"):
                ss.celebrated = True
                st.balloons()
        with st.container(border=True):
            st.subheader("Insights")
            ins = INS.compute(records)
            if not ins:
                st.caption("Log a few readings or load the sample week to see insights here.")
            for icon, text, level in ins[:4]:
                ui.insight(icon, text, level)
            st.caption("General guidance, not a diagnosis.")

with tab_dash:
    if not records:
        st.info("No data yet. Log something with the coach, or load a week of dummy data to preview the dashboard.")
        if st.button("Load sample week (dummy data)", key="dash_sample"):
            load_sample_week()
            st.rerun()
    else:
        ins_all = INS.compute(records)
        top_l, top_r = st.columns([4, 1])
        with top_r:
            st.download_button(
                "📄 Download report", report.build(store["patient"], records, ins_all),
                file_name=f"health_report_{TODAY}.html", mime="text/html", width="stretch",
                help="Opens in any browser. Use Print > Save as PDF.",
            )
        with top_l:
            for icon, text, level in ins_all:
                ui.insight(icon, text, level)

        k1, k2, k3, k4, k5 = st.columns(5)
        bp = rows_of("blood_pressure")
        glu = rows_of("glucose")
        wt = rows_of("weight")
        slp = rows_of("sleep")
        stre = rows_of("stress")
        with k1:
            with st.container(border=True):
                if bp:
                    s_, d_ = int(bp[-1]["systolic"]), int(bp[-1]["diastolic"])
                    st.metric("Blood pressure", f"{s_}/{d_}",
                              delta=(int(bp[-1]["systolic"] - bp[-2]["systolic"]) if len(bp) > 1 else None),
                              delta_color="inverse", help="Delta is the change in systolic vs the previous reading.")
                    cat = INS.bp_category(s_, d_)
                    ui.chip(cat.title(), {"normal": "good", "elevated": "info", "stage 1 high": "warn"}.get(cat, "bad"))
                else:
                    st.metric("Blood pressure", "-")
        with k2:
            with st.container(border=True):
                if glu:
                    g_ = int(glu[-1]["mg_dl"])
                    st.metric("Glucose (mg/dL)", g_,
                              delta=(int(glu[-1]["mg_dl"] - glu[-2]["mg_dl"]) if len(glu) > 1 else None),
                              delta_color="inverse")
                    if g_ < 70:
                        ui.chip("Low", "bad")
                    elif g_ <= 130:
                        ui.chip("Typical range", "good")
                    elif g_ <= 180:
                        ui.chip("Above target", "warn")
                    else:
                        ui.chip("High", "bad")
                else:
                    st.metric("Glucose (mg/dL)", "-")
        with k3:
            with st.container(border=True):
                if wt:
                    st.metric("Weight (kg)", f"{wt[-1]['kg']:g}",
                              delta=(round(wt[-1]["kg"] - wt[-2]["kg"], 1) if len(wt) > 1 else None),
                              delta_color="inverse")
                    if len(wt) > 1:
                        diff = wt[-1]["kg"] - wt[0]["kg"]
                        ui.chip(f"{diff:+.1f} kg overall", "info")
                else:
                    st.metric("Weight (kg)", "-")
        with k4:
            with st.container(border=True):
                if slp:
                    avg = sum(r["hours"] for r in slp) / len(slp)
                    st.metric("Avg sleep (h)", f"{avg:.1f}", help=f"Average of {len(slp)} entries")
                    ui.chip("Meets 7 h guideline" if avg >= 7 else ("A bit short" if avg >= 6 else "Short"),
                            "good" if avg >= 7 else ("info" if avg >= 6 else "warn"))
                else:
                    st.metric("Avg sleep (h)", "-")
        with k5:
            with st.container(border=True):
                if stre:
                    lv = int(stre[-1]["level"])
                    st.metric("Stress (1-10)", lv,
                              delta=(int(stre[-1]["level"] - stre[-2]["level"]) if len(stre) > 1 else None),
                              delta_color="inverse")
                    ui.chip("Calm" if lv <= 3 else ("Moderate" if lv <= 6 else ("High" if lv <= 8 else "Very high")),
                            "good" if lv <= 3 else ("info" if lv <= 6 else ("warn" if lv <= 8 else "bad")))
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
                chart(d)
            d = trend("weight", ["kg"])
            if d is not None:
                st.markdown("**Weight (kg)**")
                chart(d)
            d = trend("stress", ["level"])
            if d is not None:
                st.markdown("**Stress level**")
                chart(d)
        with c2:
            d = trend("glucose", ["mg_dl"])
            if d is not None:
                st.markdown("**Glucose (mg/dL)**")
                chart(d)
            d = trend("sleep", ["hours"])
            if d is not None:
                st.markdown("**Sleep (hours)**")
                chart(d, bar=True)
            d = trend("workout", ["minutes"])
            if d is not None:
                st.markdown("**Workout (minutes)**")
                chart(d, bar=True)
            d = trend("hydration", ["ml"])
            if d is not None:
                st.markdown("**Water (ml per entry)**")
                chart(d, bar=True)
        st.caption("Charts show approved records only. Dummy data, not medical advice.")

with tab_skills:
    st.subheader("📚 Agent skills")
    st.caption("Skills use the open Agent Skills format and are loaded by Google ADK's SkillToolset.")
    if not SK.adk_available():
        st.warning("This ADK version does not support skills (needs google-adk 1.25 or newer). Agents run without them.")
    if not adk_on:
        st.info("Skills run in ADK multi-agent mode. Switch the engine in the sidebar.")
    h1, h2, h3 = st.columns(3)
    with h1:
        with st.container(border=True):
            st.markdown("**1. Discover**")
            st.caption("Each agent sees only the name and one-line description of its skills, about 100 tokens each.")
    with h2:
        with st.container(border=True):
            st.markdown("**2. Load**")
            st.caption("When a request matches, the agent calls `load_skill` and reads the full instructions.")
    with h3:
        with st.container(border=True):
            st.markdown("**3. Read resources**")
            st.caption("If the instructions say so, it calls `load_skill_resource` for a reference file such as the ranges table.")
    st.info("Tools act (log a reading, check an allergy). Skills teach (how to explain a reading, how to word a safety alert). "
            "Safety rules stay in code: the approval gate, allergy blocks and range checks never depend on a skill.")

    used = Counter(s for m in ss.messages if m["role"] == "assistant" and m.get("meta") for s in m["meta"].get("skills", []))
    last_skills = []
    for m in reversed(ss.messages):
        if m["role"] == "assistant" and m.get("meta"):
            last_skills = m["meta"].get("skills", [])
            break
    if last_skills:
        st.success("Loaded in the last reply: " + ", ".join(f"`{s}`" for s in last_skills))

    for sk in SK.SKILLS:
        with st.container(border=True):
            tag = " ".join(f"`{a}`" for a in sk["agents"])
            count = used.get(sk["name"], 0)
            st.markdown(f"**📚 {sk['name']}** &nbsp; {tag}" + (f" &nbsp; ✅ loaded {count}x this session" if count else ""))
            st.caption(sk["description"])
            with st.expander("Instructions and references"):
                st.markdown(sk["instructions"])
                for fname, body in sk["references"].items():
                    st.markdown(f"**references/{fname}**")
                    st.code(body, language="markdown")
            st.download_button("Download SKILL.md", SK.skill_md(sk), file_name=f"{sk['name']}-SKILL.md",
                               mime="text/markdown", key=f"dl_skill_{sk['name']}")
    st.caption("Health content in skills is general demo guidance, not a clinical protocol.")

    st.subheader("🧠 10-day memory")
    if ss.get("mem_profile"):
        st.success(f"Memory is ON for this profile. Approved records are saved and reload next time. "
                   f"Retention: {memory.RETENTION_DAYS} days.")
    else:
        st.info("Memory is OFF. Turn it on in the sidebar (10-day memory) and enter a profile code.")
    by_day = Counter(str(r.get("date") or TODAY) for r in records)
    if by_day:
        rows = []
        for day in sorted(by_day):
            try:
                expires = dt.date.fromisoformat(day) + dt.timedelta(days=memory.RETENTION_DAYS)
                left = (expires - dt.date.today()).days
            except ValueError:
                expires, left = "-", "-"
            rows.append({"day": day, "records": by_day[day], "forgotten after": str(expires), "days left": left})
        st.dataframe(rows, width="stretch")
    else:
        st.caption("No records yet.")
    st.caption("How it works: only approved records are stored, never chat text. Older than 10 days are deleted "
               "when a profile loads. The agent reads it with `get_history_summary` and the `memory-recall` skill.")
    st.caption(f"Storage: SQLite at `{memory.location()}`. On Streamlit Community Cloud this resets when the app "
               "restarts, so run locally or self-host for durable memory.")
    if ss.get("mem_profile"):
        sure = st.checkbox("I want to delete everything stored for this profile", key="forget_ok")
        if st.button("🗑️ Forget me", disabled=not sure):
            n = memory.forget(ss.mem_profile)
            records.clear()
            gr.audit(store, "memory_forgotten", deleted=n)
            ss.toast = f"Deleted {n} stored records and cleared this session."
            st.rerun()

with tab_usage:
    st.subheader("📈 Usage and estimated cost")
    st.caption("Token counts come from the model's own usage reports (output includes thinking tokens). "
               "Cost is an estimate at paid list prices. On the free tier your real bill is $0.")
    st.toggle("Use rates from 1 Jan 2027 (gemini-3.8-flash doubles)", key="future_prices")
    if not all_rows:
        st.info("Send a message to see token usage here.")
    else:
        t_in = sum(r["reply_in"] + r["stt_in"] for r in all_rows)
        t_out = sum(r["reply_out"] + r["stt_out"] for r in all_rows)
        calls_n = sum(r["llm_calls"] for r in all_rows)
        lat = [r["latency_s"] for r in all_rows if r.get("latency_s")]
        u1, u2, u3, u4, u5 = st.columns(5)
        u1.metric("Replies", len(all_rows))
        u2.metric("Model calls", calls_n)
        u3.metric("Tokens in", f"{t_in:,}")
        u4.metric("Tokens out", f"{t_out:,}")
        u5.metric("Est. paid cost", f"${session_cost:.4f}", help="What the same usage would cost on a paid plan.")
        st.caption(f"Average reply time {sum(lat) / len(lat):.1f}s · about {(t_in + t_out) // max(len(all_rows), 1):,} tokens per reply · "
                   "free-tier bill: $0.00" if lat else "Free-tier bill: $0.00")

        df = pd.DataFrame(all_rows).set_index("reply")
        df["input tokens"] = df["reply_in"] + df["stt_in"]
        df["output tokens"] = df["reply_out"] + df["stt_out"]
        st.markdown("**Tokens per reply**")
        a_, b_ = ui.palette(ss.get("theme", "Violet"))
        st.bar_chart(df[["input tokens", "output tokens"]], color=[a_, b_])

        left_u, right_u = st.columns(2)
        with left_u:
            st.markdown("**By agent**")
            st.dataframe(USG.breakdown(ss.messages, "agent", FUTURE), width="stretch")
        with right_u:
            st.markdown("**By model**")
            st.dataframe(USG.breakdown(ss.messages, "model", FUTURE), width="stretch")
        st.markdown("**Every reply**")
        st.dataframe(all_rows, width="stretch")
        st.download_button("Download usage (CSV)", pd.DataFrame(all_rows).to_csv(index=False),
                           file_name="usage.csv", mime="text/csv")
    with st.expander("Price assumptions (USD per 1M tokens)"):
        st.dataframe(
            [{"model": m, "input": USG.rate(m, FUTURE)[0], "output": USG.rate(m, FUTURE)[1],
              "note": "approximate, same tier price" if m in USG.APPROX else "published list price"} for m in USG.PRICES],
            width="stretch",
        )
        st.caption("List prices as published in Dec 2026. gemini-3.8-flash is $0.75 / $3.75 through 31 Dec 2026, then $1.50 / $7.50. "
                   "The single-agent fallback may under-count tokens when tools run several rounds. "
                   "Treat all figures as estimates.")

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
                "- **nutrition_agent**: safe food ideas, calorie summary, meal logging\n"
                "- **medication_agent**: medication schedule and adherence logging\n"
                "- **wellbeing_agent**: mood and stress logging\n"
                "- **vitals_agent**: blood pressure, glucose, weight, BMI (flags unsafe values)\n"
                "- **lifestyle_agent**: sleep, workout and water logging"
            )
