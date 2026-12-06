# Voice + Text Health Coach Demo

A Streamlit demo of a patient-facing health coach agent that works by **text or voice**. It mirrors patterns from my production work (Google ADK multi-agent tools, propose-then-commit writes, guardrails) using **dummy data only** and **free tools**.

## Features
- Voice in: `st.audio_input`, transcribed by Gemini. Text in: chat box.
- Voice out: `edge-tts` (free, no key), with a `gTTS` fallback.
- Gemini function calling with tools: patient summary, safe food suggestions, meal / medication / mood logging.
- **Propose-then-commit write gate:** the LLM can only propose a write. Nothing is saved until the user presses Approve, and the gate re-validates at commit time. Any error means nothing is written (fail-closed).
- **Guardrails:** emergency phrase screen that bypasses the LLM, allergy and diet conflict blocking, unsafe dose-advice filter, audit log.

## Architecture
```
mic / text -> (Gemini STT) -> emergency screen -> Gemini + tools -> propose_* -> pending list
                                                                       |
                                              user clicks Approve -> commit() re-checks -> records
reply text -> edge-tts -> audio
```

| File | Purpose |
|---|---|
| `app.py` | Streamlit UI |
| `agent.py` | Gemini client, tools, chat loop |
| `guardrails.py` | Screens, food checks, write gate |
| `speech.py` | Text-to-speech |
| `data.py` | Synthetic patient and food data |

## Run locally
```bash
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # add your key
streamlit run app.py
```
Get a free key at https://aistudio.google.com/apikey

## Deploy free on Streamlit Community Cloud
1. Go to https://share.streamlit.io and sign in with GitHub.
2. New app -> pick this repo, branch `main`, file `app.py`.
3. Advanced settings -> Secrets -> add `GEMINI_API_KEY = "..."`.
4. Deploy.

## Try it
- "What can I eat for breakfast?"
- "Log Vegetable poha, 250 calories" then press Approve.
- "Log peanut chikki" (blocked by the peanut allergy).
- "I took my Metformin".
- "I have chest pain" (emergency screen).

## Notes
- Free Gemini tier has rate limits. If you see an error, wait a minute.
- Not medical advice. All patient data is synthetic.
