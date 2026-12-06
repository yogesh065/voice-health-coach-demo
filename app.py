import copy
import hashlib
import json
import os
import time

import streamlit as st

import agent
import guardrails as gr
import speech
import tools as T
from data import PATIENT

st.set_page_config(page_title="Voice Health Coach Demo", page_icon="🩺", layout="wide")
ss = st.session_state

if "store" not in ss:
    ss.store = {"patient": copy.deepcopy(PATIENT), "pending": [], "records": [], "audit": []}
    ss.messages = [{"role": "assistant", "content": "Hi Asha, I'm your demo health coach. Type a message or tap the mic in the chat bar to talk to me."}]
    ss.last_audio = None
    ss.last_import = None
    ss.tts_bytes = None
    ss.tts_label = ""
    ss.autoplay = False
store = ss.store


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


with st.sidebar:
    st.header("Settings")
    api_key = secret("GEMINI_API_KEY") or st.text_input(
        "Gemini API key", type="password", help="Free key from aistudio.google.com"
    )
    mode = st.radio("Engine", [agent.MODE_ADK, agent.MODE_SINGLE])
    model = st.selectbox("Reply model", agent.MODELS, index=0)
    speak = st.toggle("Speak replies", value=True)
    voice_label = st.selectbox("Voice", list(speech.VOICES))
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
    st.subheader("Memory")
    st.caption("Saved records live for this browser session. Download them to keep them, upload to restore.")
    st.download_button(
        "Download memory (JSON)", json.dumps(store["records"], indent=2),
        file_name="health_coach_memory.json", mime="application/json",
    )
    up = st.file_uploader("Restore memory (JSON)", type="json")
    if up is not None:
        raw = up.getvalue()
        h = hashlib.md5(raw).hexdigest()
        if ss.last_import != h:
            ss.last_import = h
            st.success(f"Restored {import_records(raw)} records.")
    st.warning("Demo with dummy data. Not medical advice.")
    if st.button("Reset demo"):
        for k in list(ss.keys()):
            del ss[k]
        st.rerun()

st.title("🩺 Voice + Text Health Coach")
st.caption("Google ADK multi-agent system with tools, a propose-then-commit write gate, and safety guardrails.")

adk_on = mode == agent.MODE_ADK
c1, c2, c3, c4 = st.columns(4)
c1.metric("Agents", agent.N_AGENTS if adk_on else 1)
c2.metric("Tools", len(T.make_tools(store)))
c3.metric("Engine", "ADK" if adk_on else "Function calling")
c4.metric("Saved records", len(store["records"]))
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


def show_meta(m: dict):
    meta = m.get("meta")
    if not meta:
        return
    if m["role"] == "user":
        if meta.get("typed"):
            st.caption("⌨️ typed")
        else:
            st.caption(f"🎙️ Transcribed by `{meta['stt_model']}` in {meta['stt_s']}s")
        return
    st.caption(
        f"🧠 {meta['engine']} · model `{meta['model']}` · {meta['latency']}s · agents: {', '.join(meta['agents'])}"
    )
    if meta.get("steps"):
        with st.expander(f"Agent trace ({len(meta['steps'])} steps)"):
            st.dataframe(meta["steps"], use_container_width=True)


left, right = st.columns([3, 2])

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

user_text, user_meta = None, None
if not api_key:
    st.info("Add your free Gemini API key in the sidebar to start.")
elif typed or audio is not None:
    client = agent.get_client(api_key)
    if typed:
        user_text, user_meta = typed, {"typed": True}
    else:
        raw = audio.getvalue()
        digest = hashlib.md5(raw).hexdigest()
        if digest != ss.last_audio:
            ss.last_audio = digest
            with st.spinner("Transcribing..."):
                try:
                    t0 = time.time()
                    user_text, stt_model = agent.transcribe(client, raw)
                    user_meta = {"stt_model": stt_model, "stt_s": round(time.time() - t0, 1)}
                except Exception as e:  # noqa: BLE001
                    st.error(f"Transcription failed: {str(e)[:120]}")
    if user_text:
        with st.spinner("Thinking..."):
            reply, meta = agent.respond(client, api_key, ss.messages, user_text, store, model, mode, ss)
        ss.messages += [
            {"role": "user", "content": user_text, "meta": user_meta},
            {"role": "assistant", "content": reply, "meta": meta},
        ]
        ss.tts_bytes, ss.tts_label = (speech.synthesize(reply, speech.VOICES[voice_label]) if speak else (None, ""))
        ss.autoplay = True

with left:
    for m in ss.messages:
        with st.chat_message(m["role"]):
            st.write(m["content"])
            show_meta(m)
    if ss.tts_bytes and speak:
        st.audio(ss.tts_bytes, format="audio/mp3", autoplay=ss.autoplay)
        st.caption(f"🔊 Voice: {ss.tts_label}")
        ss.autoplay = False

with right:
    st.subheader("Pending approval")
    pending = [x for x in store["pending"] if x["status"] == "pending"]
    if not pending:
        st.caption("Nothing waiting. Try: 'My BP is 128 over 82', 'Slept 7 hours', 'Glucose 110 fasting'.")
    for item in pending:
        (st.warning if "[FLAGGED]" in item["summary"] else st.info)(item["summary"])
        b1, b2 = st.columns(2)
        if b1.button("Approve", key=f"ok_{item['id']}"):
            ok, msg = gr.commit(store, item["id"])
            (st.success if ok else st.error)(msg)
            st.rerun()
        if b2.button("Reject", key=f"no_{item['id']}"):
            gr.reject(store, item["id"])
            st.rerun()
    st.subheader("Saved records")
    if store["records"]:
        st.dataframe(store["records"], use_container_width=True)
    else:
        st.caption("No records yet.")
    with st.expander("Audit log"):
        st.dataframe(store["audit"], use_container_width=True)
