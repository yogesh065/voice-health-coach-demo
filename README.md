# Voice + Text Health Coach Demo

A Streamlit demo of a patient-facing health coach that works by **text or voice**. It mirrors patterns from my production work (Google ADK multi-agent tools, skills, propose-then-commit writes, guardrails, tracing, privacy controls, short-term memory) using **dummy data only** and **free tools**.

A static landing page is in `docs/` (enable GitHub Pages: Settings -> Pages -> `main` / `/docs`).

## Features
- **Google ADK multi-agent system (6 agents):** a `coach` coordinator plus `nutrition_agent`, `medication_agent`, `wellbeing_agent`, `vitals_agent` and `lifestyle_agent`, exposed to the coordinator as AgentTools (hub-and-spoke).
- **13 function-calling tools:** patient summary, saved records, 10-day history summary, safe food suggestions, and logging for meals, medication, mood, stress, sleep, weight, blood pressure, glucose and workouts.
- **6 Agent Skills** loaded on demand with ADK `SkillToolset` (progressive disclosure): `vitals-interpretation`, `diabetes-friendly-meals`, `sleep-and-activity-coaching`, `daily-checkin-summary`, `escalation-protocol`, `memory-recall`. The Skills tab explains how they work, shows each skill's instructions and references, and exports portable `SKILL.md` files. Replies show which skills were loaded.
- **10-day memory:** approved records are stored in SQLite under a private profile code, reloaded next session, and deleted after 10 days. A `Forget me` button deletes everything. Agents recall history with `get_history_summary` and the `memory-recall` skill.
- **Mic inside the chat bar**, quick-action chips, guided demo, live agent-flow diagram, daily check-in and a health dashboard with trends.
- **End-to-end tracing:** ADK callbacks on every agent record one trace per request (guardrail, privacy, agent, llm and tool spans) with timings and token counts. Waterfall view and JSON download.
- **Privacy shield (PHI/PII):** input masking, `[PATIENT]` pseudonymization inside tools and prompts, output DLP, audit entry for each event, and a playground tab.
- **Propose-then-commit write gate:** agents can only propose a write. Nothing is saved until the user presses Approve, and the gate re-validates at commit time. Any error means nothing is written (fail-closed).
- **Guardrails:** emergency phrase screen that bypasses the LLM, allergy and diet blocking, plausible-range checks, safety flags for very high or low BP and glucose, unsafe dose-advice filter.
- **Free-model resilience:** retries and falls back across free Gemini models; single-agent fallback if ADK fails.

## Tools vs skills
Tools act (log a reading, check an allergy). Skills teach (how to explain a reading, how to word a safety alert). Safety rules stay in code, so the approval gate, allergy blocks and range checks never depend on a skill.

## Architecture
```
mic / text -> Gemini STT -> privacy input shield -> emergency screen -> coach (ADK)
                                                     |-- nutrition_agent  -> suggest_foods, propose_log_meal      [skill: meals]
                                                     |-- medication_agent -> propose_log_medication
                                                     |-- wellbeing_agent  -> mood, stress                          [skill: escalation]
                                                     |-- vitals_agent     -> BP, glucose, weight                   [skills: vitals, escalation]
                                                     `-- lifestyle_agent  -> sleep, workout                        [skill: sleep-activity]
 coach also has: get_saved_records, get_history_summary (10 days)       [skills: summary, memory-recall, escalation]
 every agent: before/after agent, model and tool callbacks -> trace spans + PII masking
 propose_* -> range check + safety flag -> pending -> Approve -> commit() re-checks -> records -> 10-day memory (SQLite)
 reply -> output DLP -> restore patient name -> edge-tts -> audio
```

| File | Purpose |
|---|---|
| `app.py`, `ui.py` | Streamlit UI (Coach, Dashboard, Skills and memory, Records/privacy/audit) |
| `adk_engine.py` | Google ADK agents, skills wiring and runner |
| `skills_catalog.py` | The 6 skills (single source for ADK, UI and SKILL.md export) |
| `memory.py`, `memory_tools.py` | 10-day SQLite memory and the history tool |
| `callbacks.py`, `tracing.py` | ADK callbacks and trace model |
| `privacy.py` | PII masking, pseudonymization, output DLP |
| `agent.py` | Orchestrator, STT, single-agent fallback, model fallback |
| `tools.py`, `guardrails.py` | Tools (propose-only writes), screens, validation, write gate |
| `speech.py`, `data.py` | Text-to-speech, synthetic data |

## Privacy and PHI: what this is and is not
All data is synthetic. The privacy shield and memory demonstrate patterns, but this is **not HIPAA compliant**:
- Masking is regex based and will miss things.
- Voice audio goes to the transcription model before any text exists to redact.
- Free Gemini API data may be used by Google to improve its products. Never enter real health data.
- Memory is keyed only by a profile code. Anyone who knows the code can read that profile.
- Skill content is general demo guidance, not a clinical protocol.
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
4. Deploy. Reboot the app after each new push.

On Streamlit Cloud the disk is ephemeral, so 10-day memory resets when the app restarts. Run locally or self-host for durable memory.

## Try it
- Load the sample week (sidebar), then ask "How has my blood pressure been this week?" (memory-recall skill, history tool).
- "Is a blood pressure of 135 over 85 okay?" (vitals-interpretation skill).
- "What can I eat for lunch?" (diabetes-friendly-meals skill, safe food list).
- Turn on 10-day memory with a profile code, approve a log, reload the app, and enter the same code.
- "My BP is 190 over 125" (safety flag), "Log peanut chikki" (allergy block), "I have chest pain" (emergency screen).

## Notes
- ADK mode makes several model calls per turn, and skills add a call when loaded, so it is slower and uses more free quota than single-agent mode. Skills load only in ADK mode.
- Not medical advice.
