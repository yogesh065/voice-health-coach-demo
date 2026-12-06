"""Orchestrator: emergency screen -> Google ADK multi-agent engine -> single-agent fallback."""
import time

from google import genai
from google.genai import types

import guardrails as gr
import tools as T

# gemini-2.5-* was shut down on 2026-12-01. These are free-tier models, tried in order.
MODELS = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
DEFAULT_MODEL = MODELS[0]
STT_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.6-flash", "gemini-3.8-flash"]
N_AGENTS = 6
MODE_ADK = f"Google ADK multi-agent ({N_AGENTS} agents)"
MODE_SINGLE = "Single agent + function calling (faster)"

RETRYABLE = (
    "404", "NOT_FOUND", "no longer available",
    "503", "UNAVAILABLE", "high demand", "overloaded",
    "429", "RESOURCE_EXHAUSTED",
)

SYSTEM = """You are a friendly demo health coach for a SYNTHETIC patient. Replies are spoken aloud,
so keep them to 1-3 short sentences, plain text, no markdown, no lists.
Rules:
- Use tools for patient facts, saved records, food suggestions and logging. Never invent data.
- To log a meal, medication, mood, stress, sleep, weight, blood pressure, glucose or workout, call the
  matching propose_* tool. Then say you prepared it and the user must press Approve. Never say it is
  already saved.
- If a tool returns a safety_alert, relay it clearly. If a value is blocked as implausible, ask the user to repeat it.
- Never diagnose, never change medicine doses. Send those questions to a doctor.
- If a tool says a food is blocked, explain why and offer a safe alternative."""


def get_client(api_key: str):
    return genai.Client(api_key=api_key)


def _retryable(err: Exception) -> bool:
    s = str(err)
    return any(k in s for k in RETRYABLE)


def _generate(client, candidates: list, **kwargs):
    """Try each model in order; retry once on overload. Returns (response, model_used)."""
    last = None
    for m in candidates:
        for attempt in range(2):
            try:
                return client.models.generate_content(model=m, **kwargs), m
            except Exception as e:  # noqa: BLE001
                last = e
                if not _retryable(e):
                    raise
                if attempt == 0 and ("503" in str(e) or "UNAVAILABLE" in str(e)):
                    time.sleep(1.5)
                    continue
                break
    raise last


def _chain(model: str) -> list:
    return [model] + [m for m in MODELS if m != model]


def transcribe(client, audio_bytes: bytes):
    """Return (transcript, model_used)."""
    resp, used = _generate(
        client,
        STT_MODELS,
        contents=[
            "Transcribe this audio verbatim. Output only the transcript, nothing else.",
            types.Part.from_bytes(data=audio_bytes, mime_type="audio/wav"),
        ],
    )
    return (resp.text or "").strip(), used


def _steps_from(resp) -> list:
    steps = []
    try:
        for c in resp.automatic_function_calling_history or []:
            for p in c.parts or []:
                if p.function_call:
                    steps.append({"agent": "single agent", "step": "tool call",
                                  "detail": f"{p.function_call.name}({dict(p.function_call.args or {})})"[:200]})
                if p.function_response:
                    steps.append({"agent": "single agent", "step": "tool result",
                                  "detail": f"{p.function_response.name}: {str(p.function_response.response)[:160]}"})
    except Exception:  # noqa: BLE001
        pass
    return steps


def _single_agent(client, messages, user_text, state, model):
    contents = []
    started = False
    for m in messages:
        if m["role"] == "user":
            started = True
        if started:
            role = "user" if m["role"] == "user" else "model"
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=m["content"])]))
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_text)]))
    resp, used = _generate(
        client,
        _chain(model),
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM, tools=list(T.make_tools(state).values()), temperature=0.4
        ),
    )
    text = (resp.text or "").strip() or "Sorry, I didn't catch that. Could you say it again?"
    return text, used, _steps_from(resp)


def respond(client, api_key, messages, user_text, state, model, mode, holder):
    """Return (reply_text, meta). meta describes engine, model, agents and tool trace."""
    t0 = time.time()
    if gr.is_emergency(user_text):
        gr.audit(state, "emergency_screen", text=user_text[:60])
        return gr.EMERGENCY_REPLY, {"engine": "Emergency screen (no LLM)", "model": "none",
                                    "agents": ["guardrail"], "steps": [], "latency": 0.0}
    note = ""
    if mode == MODE_ADK:
        try:
            import adk_engine

            eng = adk_engine.get_engine(holder, state, model, api_key)
            text, steps = eng.run(user_text)
            called = [s["detail"].split("(")[0] for s in steps if s["step"] == "tool call"]
            agents = ["coach"] + [n for n in adk_engine.AGENT_NAMES[1:] if n in called]
            meta = {"engine": "Google ADK multi-agent", "model": model, "agents": agents,
                    "steps": steps, "latency": round(time.time() - t0, 1)}
            return gr.scrub_output(text), meta
        except Exception as e:  # noqa: BLE001
            gr.audit(state, "adk_failed", error=str(e)[:200])
            note = " (ADK unavailable, fell back)"
    try:
        text, used, steps = _single_agent(client, messages, user_text, state, model)
    except Exception as e:  # noqa: BLE001
        gr.audit(state, "llm_error", error=str(e)[:200])
        return ("All free Gemini models are busy right now. Please try again in a minute.",
                {"engine": "error", "model": "none", "agents": [], "steps": [], "latency": round(time.time() - t0, 1)})
    meta = {"engine": "Single agent + function calling" + note, "model": used, "agents": ["single agent"],
            "steps": steps, "latency": round(time.time() - t0, 1)}
    return gr.scrub_output(text), meta
