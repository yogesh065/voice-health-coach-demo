# Voice + Text Health Coach Demo

A Streamlit demo of a patient-facing health coach that works by **text or voice**. It mirrors patterns from my production work (Google ADK multi-agent tools, propose-then-commit writes, guardrails) using **dummy data only** and **free tools**.

## Features
- **Google ADK multi-agent system (6 agents):** a `coach` coordinator plus `nutrition_agent`, `medication_agent`, `wellbeing_agent`, `vitals_agent` and `lifestyle_agent`, exposed to the coordinator as AgentTools.
- **12 function-calling tools:** patient summary, saved records (filterable by type), safe food suggestions, and logging for meals, medication, mood, stress, sleep, weight, blood pressure, glucose and workouts.
- **Engine switch:** ADK multi-agent, or a faster single agent with function calling (also the automatic fallback if ADK fails).
- **Voice in:** `st.audio_input`, transcribed by Gemini. **Voice out:** `edge-tts` (free) with a `gTTS` fallback.
- **Transparency UI:** every message shows the model used, engine, latency, agents involved and a step-by-step tool trace. Voice messages show the transcription model.
- **Memory:** the ADK session remembers the conversation, and `get_saved_records` lets the agent recall what you saved. Records can be downloaded and restored as JSON (re-validated on import).
- **Propose-then-commit write gate:** agents can only propose a write. Nothing is saved until the user presses Approve, and the gate re-validates at commit time. Any error means nothing is written (fail-closed).
- **Guardrails:** emergency phrase screen that bypasses the LLM, allergy and diet conflict blocking, plausible-range checks on vitals, safety flags for very high or low blood pressure and glucose and very high stress, unsafe dose-advice filter, audit log.

## Architecture
```
mic / text -> Gemini STT -> emergency screen -> coach (ADK)
                                                 |-- nutrition_agent  -> suggest_foods, propose_log_meal
                                                 |-- medication_agent -> propose_log_medication
                                                 |-- wellbeing_agent  -> propose_log_wellbeing, propose_log_stress
                                                 |-- vitals_agent     -> blood pressure, glucose, weight
                                                 `-- lifestyle_agent  -> sleep, workout
 propose_* -> range check + safety flag -> pending list -> user clicks Approve -> commit() re-checks -> records
 reply text -> edge-tts -> audio
```

| File | Purpose |
|---|---|
| `app.py` | Streamlit UI |
| `adk_engine.py` | Google ADK agents and runner |
| `agent.py` | Orchestrator, STT, single-agent fallback, model fallback |
| `tools.py` | Shared tools (propose-only writes) |
| `guardrails.py` | Screens, validation, write gate |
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
- "My blood pressure is 128 over 82" then Approve, then "Show my blood pressure readings".
- "Glucose 110 fasting", "I weigh 68.5 kilos", "Slept 7 hours, quality 4".
- "I did a 30 minute walk", "Stress level 6 today".
- "My BP is 190 over 125" (safety flag), "Weight 5 kilos" (rejected as implausible).
- "Log peanut chikki" (blocked by the peanut allergy).
- "I have chest pain" (emergency screen).

## Notes
- ADK mode makes several model calls per turn (coordinator + specialist), so it is slower and uses more of the free quota than single-agent mode.
- Free Gemini models can be overloaded; the app retries and falls back across free models.
- Streamlit Cloud storage is ephemeral and sessions are per visitor, so saved records are kept in the session. Use Download / Restore to carry them over.
- Not medical advice. All patient data is synthetic.
