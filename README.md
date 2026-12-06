# Voice + Text Health Coach Demo

A Streamlit demo of a patient-facing health coach that works by **text or voice**. It mirrors patterns from my production work (Google ADK multi-agent tools, propose-then-commit writes, guardrails, tracing, privacy controls) using **dummy data only** and **free tools**.

## Features
- **Google ADK multi-agent system (6 agents):** a `coach` coordinator plus `nutrition_agent`, `medication_agent`, `wellbeing_agent`, `vitals_agent` and `lifestyle_agent`, exposed to the coordinator as AgentTools (hub-and-spoke).
- **12 function-calling tools:** patient summary, saved records (filterable), safe food suggestions, and logging for meals, medication, mood, stress, sleep, weight, blood pressure, glucose and workouts.
- **Mic inside the chat bar** (`st.chat_input(accept_audio=True)`), quick-action chips, daily check-in, and a health dashboard with trends.
- **End-to-end tracing:** ADK callbacks on every agent record one trace per request (guardrail, privacy, agent, llm and tool spans, nested coach -> specialist -> tool) with timings and token counts. The UI shows a waterfall and lets you download the trace as JSON.
- **Privacy shield (PHI/PII):** input masking before any model call, `[PATIENT]` pseudonymization inside tools and prompts, output DLP, and an audit entry for every masking event. A playground tab lets you test it.
- **Propose-then-commit write gate:** agents can only propose a write. Nothing is saved until the user presses Approve, and the gate re-validates at commit time. Any error means nothing is written (fail-closed).
- **Guardrails:** emergency phrase screen that bypasses the LLM, allergy and diet conflict blocking, plausible-range checks, safety flags for very high or low BP and glucose, unsafe dose-advice filter.
- **Free-model resilience:** retries and falls back across free Gemini models; single-agent fallback if ADK fails.

## Architecture
```
mic / text -> Gemini STT -> privacy input shield -> emergency screen -> coach (ADK)
                                                     |-- nutrition_agent  -> suggest_foods, propose_log_meal
                                                     |-- medication_agent -> propose_log_medication
                                                     |-- wellbeing_agent  -> propose_log_wellbeing, propose_log_stress
                                                     |-- vitals_agent     -> blood pressure, glucose, weight
                                                     `-- lifestyle_agent  -> sleep, workout
 every agent: before/after agent, model and tool callbacks -> trace spans + PII masking
 propose_* -> range check + safety flag -> pending -> user clicks Approve -> commit() re-checks -> records
 reply -> output DLP -> restore patient name -> edge-tts -> audio
```

| File | Purpose |
|---|---|
| `app.py` | Streamlit UI (Coach, Dashboard, Records/privacy/audit) |
| `adk_engine.py` | Google ADK agents and runner |
| `callbacks.py` | ADK callbacks: tracing and privacy on every agent |
| `tracing.py` | Trace and span model, waterfall renderer |
| `privacy.py` | PII masking, pseudonymization, output DLP |
| `agent.py` | Orchestrator, STT, single-agent fallback, model fallback |
| `tools.py` | Shared tools (propose-only writes) |
| `guardrails.py` | Screens, validation, write gate |
| `speech.py` | Text-to-speech |
| `data.py` | Synthetic patient and food data |

## Privacy and PHI: what this is and is not
All data is synthetic. The privacy shield demonstrates the pattern (mask before the model, pseudonymize, check output, audit), but it is **not HIPAA compliant**:
- Masking is regex based and will miss things.
- Voice audio goes to the transcription model before any text exists to redact.
- Free Gemini API data may be used by Google to improve its products. Never enter real health data.
- Real PHI handling needs a signed BAA, an enterprise platform such as Vertex AI, access control, encrypted storage and durable audit logs.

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
- "What can I eat for breakfast?" then open the trace under the reply.
- "My blood pressure is 128 over 82" then Approve, then "Show my blood pressure readings".
- "My name is Rohan Patil, call 9876543210, BP 128 over 82" (see the masking badge, then the audit log).
- "My BP is 190 over 125" (safety flag), "Weight 5 kilos" (rejected).
- "Log peanut chikki" (blocked by the peanut allergy), "I have chest pain" (emergency screen).

## Notes
- ADK mode makes several model calls per turn, so it is slower and uses more free quota than single-agent mode.
- Streamlit Cloud sessions are per visitor; saved records live in the session. Use Download / Restore to carry them over.
- Not medical advice.
