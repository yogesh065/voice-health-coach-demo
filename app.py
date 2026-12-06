import copy
import hashlib
import os

import streamlit as st

import agent
import guardrails as gr
import speech
from data import PATIENT

st.set_page_config(page_title="Voice Health Coach Demo", page_icon="🩺", layout="wide")
ss = st.session_state

if "store" not in ss:
    ss.store = {"patient": copy.deepcopy(PATIENT), "pending": [], "records": [], "audit": []}
    ss.messages = [{"role": "assistant", "content": "Hi Asha, I'm your demo health coach. Type or tap the mic and talk to me."}]
    ss.last_audio = None
    ss.tts_bytes = None
    ss.autoplay = False
store = ss.store


def secret(name: str, default: str = "") -> str:
    try:
        return st.secrets[name]
    except Exception:  # noqa: BLE001
        return os.environ.get(name, default)


with st.sidebar:
    st.header("Settings")
    api_key = secret("GEMINI_API_KEY") or st.text_input(
        "Gemini API key", type="password", help="Free key from aistudio.google.com"
    )
    model = secret("GEMINI_MODEL", agent.DEFAULT_MODEL)
    speak = st.toggle("Speak replies", value=True)
    voice_label = st.selectbox("Voice", list(speech.VOICES))
    st.divider()
    p = store["patient"]
    st.subheader("Synthetic patient")
    st.write(f"**{p['name']}**, {p['age']}")
    st.caption("Conditions: " + ", ".join(p["conditions"]))
    st.caption("Allergies: " + ", ".join(p["allergies"]))
    st.caption("Diet: " + p["diet"])
    st.caption("Meds: " + "; ".join(f"{m['name']} ({m['schedule']})" for m in p["medications"]))
    st.warning("Demo with dummy data. Not medical advice.")
    if st.button("Reset demo"):
        for k in list(ss.keys()):
            del ss[k]
        st.rerun()

st.title("🩺 Voice + Text Health Coach")
st.caption("Gemini agent with tools, a propose-then-commit write gate, and safety guardrails.")

user_text = None
audio = st.audio_input("🎙️ Speak to the coach")
typed = st.chat_input("...or type a message")

if not api_key:
    st.info("Add your free Gemini API key in the sidebar to start.")
elif audio is not None or typed:
    client = agent.get_client(api_key)
    if typed:
        user_text = typed
    elif audio is not None:
        raw = audio.getvalue()
        digest = hashlib.md5(raw).hexdigest()
        if digest != ss.last_audio:
            ss.last_audio = digest
            with st.spinner("Transcribing..."):
                try:
                    user_text = agent.transcribe(client, raw, model)
                except Exception as e:  # noqa: BLE001
                    st.error(f"Transcription failed: {str(e)[:120]}")
    if user_text:
        with st.spinner("Thinking..."):
            reply = agent.respond(client, ss.messages, user_text, store, model)
        ss.messages += [{"role": "user", "content": user_text}, {"role": "assistant", "content": reply}]
        ss.tts_bytes = speech.synthesize(reply, speech.VOICES[voice_label]) if speak else None
        ss.autoplay = True

left, right = st.columns([3, 2])

with left:
    for m in ss.messages:
        with st.chat_message(m["role"]):
            st.write(m["content"])
    if ss.tts_bytes and speak:
        st.audio(ss.tts_bytes, format="audio/mp3", autoplay=ss.autoplay)
        ss.autoplay = False

with right:
    st.subheader("Pending approval")
    pending = [x for x in store["pending"] if x["status"] == "pending"]
    if not pending:
        st.caption("Nothing waiting. Try: 'I had Vegetable poha, 250 calories' or 'Log peanut chikki'.")
    for item in pending:
        st.info(item["summary"])
        c1, c2 = st.columns(2)
        if c1.button("Approve", key=f"ok_{item['id']}"):
            ok, msg = gr.commit(store, item["id"])
            (st.success if ok else st.error)(msg)
            st.rerun()
        if c2.button("Reject", key=f"no_{item['id']}"):
            gr.reject(store, item["id"])
            st.rerun()
    st.subheader("Saved records")
    if store["records"]:
        st.dataframe(store["records"], use_container_width=True)
    else:
        st.caption("No records yet.")
    with st.expander("Audit log"):
        st.dataframe(store["audit"], use_container_width=True)
