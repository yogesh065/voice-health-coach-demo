"""Orchestrator: emergency screen -> Google ADK multi-agent engine -> single-agent fallback."""
import re
import time

from google import genai
from google.genai import types

import extra_tools
import guardrails as gr
import memory_tools
import privacy
import tools as T

# gemini-2.5-* was shut down on 2026-12-01. These are free-tier models, tried in order.
MODELS = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
DEFAULT_MODEL = MODELS[0]
STT_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.6-flash", "gemini-3.8-flash"]
N_AGENTS = 6
MODE_ADK = f"Google ADK multi-agent ({N_AGENTS} agents)"
MODE_SINGLE = "Single agent + function calling (faster)"
ADK_MODEL_ATTEMPTS = 3

RETRYABLE = (
    "404", "NOT_FOUND", "no longer available",
    "503", "UNAVAILABLE", "high demand", "overloaded",
    "429", "RESOURCE_EXHAUSTED",
)

SYSTEM = """You are a friendly demo health coach for a SYNTHETIC patient. Replies are spoken aloud,
so keep them to 1-3 short sentences, plain text, no markdown, no lists.
The patient's name appears as [PATIENT] for privacy. Keep that token exactly as written.
Rules:
- Use tools for patient facts, saved records, history, food suggestions, calories, BMI, the medication schedule and logging. Never invent data.
- For questions about the last days or trends, call get_history_summary (maximum 10 days).
- To log a meal, medication, mood, stress, sleep, weight, blood pressure, glucose, workout or water, call the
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


def _usage(resp) -> tuple:
    """(tokens_in, tokens_out) from a response. Output includes thinking tokens, which are billed as output."""
    um = getattr(resp, "usage_metadata", None)
    if not um:
        return 0, 0
    tin = int(getattr(um, "prompt_token_count", 0) or 0)
    tout = int((getattr(um, "candidates_token_count", 0) or 0) + (getattr(um, "thoughts_token_count", 0) or 0))
    return tin, tout


def transcribe(client, audio_bytes: bytes):
    """Return (transcript, model_used, (tokens_in, tokens_out)). Raw audio goes to the model before any redaction."""
    resp, used = _generate(
        client,
        STT_MODELS,
        contents=[
            "Transcribe this audio verbatim. Output only the transcript, nothing else.",
            types.Part.from_bytes(data=audio_bytes, mime_type="audio/wav"),
        ],
    )
    return (resp.text or "").strip(), used, _usage(resp)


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
    tool_map = extra_tools.extend(state, memory_tools.extend(state, privacy.with_privacy(state, T.make_tools(state))))
    resp, used = _generate(
        client,
        _chain(model),
        contents=contents,
        config=types.GenerateContentConfig(system_instruction=SYSTEM, tools=list(tool_map.values()), temperature=0.4),
    )
    text = (resp.text or "").strip() or "Sorry, I didn't catch that. Could you say it again?"
    return text, used, _steps_from(resp), _usage(resp)


def _finalize(text: str, state: dict) -> str:
    """Output guardrails: unsafe dose advice filter, PII output DLP, then restore the patient's name."""
    text = gr.scrub_output(text)
    if state.get("privacy_on", True):
        text, found = privacy.scan_output(text)
        if found:
            gr.audit(state, "phi_masked_in_output", found=privacy.fmt(found))
    return privacy.restore(text, state["patient"]["name"])


def _skills_used(trace: dict) -> list:
    """Skill names loaded during this request (from load_skill tool spans)."""
    names = []
    for s in trace["spans"]:
        if s["kind"] == "tool" and s["name"] == "load_skill":
            m = re.search(r"['\"](?:skill_)?name['\"]:\s*['\"]([^'\"]+)['\"]", s["detail"])
            names.append(m.group(1) if m else "unknown-skill")
    return names


def _usage_calls(trace: dict, fallback_model: str) -> dict:
    calls = [{"agent": s.get("agent", "?"), "model": s.get("name") or fallback_model,
              "tokens_in": s.get("tokens_in", 0), "tokens_out": s.get("tokens_out", 0)}
             for s in trace["spans"] if s["kind"] == "llm"]
    return {"calls": calls}


def _run_adk(api_key, user_text, state, model, holder, input_findings, t0):
    """Try ADK on up to ADK_MODEL_ATTEMPTS free models. Returns (text, meta) or raises the last error."""
    import adk_engine

    pre = []
    if input_findings:
        pre.append(("privacy", "input shield", "masked before model: " + privacy.fmt(input_findings), 0))
    pre.append(("guardrail", "emergency screen", "no emergency phrase", 0))
    last = None
    for m in _chain(model)[:ADK_MODEL_ATTEMPTS]:
        try:
            eng = adk_engine.get_engine(holder, state, m, api_key)
            text, trace = eng.run(user_text, pre)
        except Exception as e:  # noqa: BLE001
            last = e
            gr.audit(state, "adk_model_failed", model=m, error=str(e)[:120])
            if not _retryable(e):
                raise
            continue
        called = [s["name"] for s in trace["spans"] if s["kind"] == "tool"]
        agents = ["coach"] + [n for n in adk_engine.AGENT_NAMES[1:] if n in called]
        label = "Google ADK multi-agent" + (f" (fell back from {model})" if m != model else "")
        meta = {"engine": label, "model": m, "agents": agents, "steps": [], "trace": trace,
                "skills": _skills_used(trace), "usage": _usage_calls(trace, m),
                "latency": round(time.time() - t0, 1)}
        return text, meta
    raise last


def respond(client, api_key, messages, user_text, state, model, mode, holder, input_findings=None):
    """Return (reply_text, meta). meta describes engine, model, agents, skills, usage and the trace."""
    t0 = time.time()
    if gr.is_emergency(user_text):
        gr.audit(state, "emergency_screen", text=user_text[:60])
        return gr.EMERGENCY_REPLY, {"engine": "Emergency screen (no LLM)", "model": "none",
                                    "agents": ["guardrail"], "steps": [], "skills": [],
                                    "usage": {"calls": []}, "latency": 0.0}
    note = ""
    if mode == MODE_ADK:
        try:
            text, meta = _run_adk(api_key, user_text, state, model, holder, input_findings, t0)
            return _finalize(text, state), meta
        except Exception as e:  # noqa: BLE001
            gr.audit(state, "adk_failed", error=str(e)[:200])
            note = " (ADK models busy or unavailable, used single agent)"
    try:
        text, used, steps, (tin, tout) = _single_agent(client, messages, user_text, state, model)
    except Exception as e:  # noqa: BLE001
        gr.audit(state, "llm_error", error=str(e)[:200])
        return ("All free Gemini models are busy right now. Please try again in a minute.",
                {"engine": "error", "model": "none", "agents": [], "steps": [], "skills": [],
                 "usage": {"calls": []}, "latency": round(time.time() - t0, 1)})
    meta = {"engine": "Single agent + function calling" + note, "model": used, "agents": ["single agent"],
            "steps": steps, "skills": [],
            "usage": {"calls": [{"agent": "single agent", "model": used, "tokens_in": tin, "tokens_out": tout}]},
            "latency": round(time.time() - t0, 1)}
    return _finalize(text, state), meta
