"""Multi-agent engine built on Google ADK.

  coach (coordinator)            skills: daily-checkin-summary, memory-recall, escalation-protocol
   |-- nutrition_agent           tools: suggest_foods, propose_log_meal, get_calorie_summary; skill: diabetes-friendly-meals
   |-- medication_agent          tools: get_patient_summary, get_medication_schedule, propose_log_medication
   |-- wellbeing_agent           skills: escalation-protocol
   |-- vitals_agent              tools: BP, glucose, weight, calculate_bmi; skills: vitals-interpretation, escalation-protocol
   `-- lifestyle_agent           tools: sleep, workout, hydration; skill: sleep-and-activity-coaching

Specialists are exposed to the coordinator as AgentTools. Skills are loaded on demand through
ADK's SkillToolset (progressive disclosure). Every agent carries the same ADK callbacks
(callbacks.py) for end-to-end tracing, token usage and the privacy shield.
"""
import asyncio
import inspect
import os
import threading
import uuid

from google.adk.agents import Agent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.tools.agent_tool import AgentTool
from google.genai import types

import callbacks as CB
import extra_tools
import memory_tools
import privacy
import skills_catalog as SK
import tools as T
import tracing

APP = "voice_health_coach"
AGENTS = [
    ("coach", "Coordinator: talks to the patient, delegates to specialists"),
    ("nutrition_agent", "Safe food ideas, calorie summary and meal logging"),
    ("medication_agent", "Medication schedule and adherence logging"),
    ("wellbeing_agent", "Mood and stress logging"),
    ("vitals_agent", "Blood pressure, glucose, weight and BMI"),
    ("lifestyle_agent", "Sleep, workout and water logging"),
]
AGENT_NAMES = [a for a, _ in AGENTS]

COACH_INSTRUCTION = """You are the coordinator of a demo health coach for a SYNTHETIC patient.
Your reply is spoken aloud: 1-3 short sentences, plain text, no markdown, no lists.
The patient's name appears as [PATIENT] for privacy. Keep that token exactly as written.
Delegate: nutrition_agent for food ideas, calorie totals and meal logging; medication_agent for the
medication schedule and logging; wellbeing_agent for mood and stress; vitals_agent for blood pressure,
glucose, weight and BMI; lifestyle_agent for sleep, workouts and water intake.
Use get_saved_records for what was saved in this session, get_history_summary for the last 10 days,
and get_patient_summary for patient facts. Never invent data.
Never say something is saved: logs are only prepared and the user must press Approve.
Skills: load a skill only when the user asks for a summary, history, guidance or a safety question.
For plain logging, do not load any skill.
If a specialist reports a safety alert, relay it clearly. Never diagnose and never change doses;
refer those to a doctor.
If a specialist reports a block (allergy, diet or implausible value), explain why and offer a fix."""

SPECIALIST_SUFFIX = """
Call your tools, then answer in one or two short factual sentences. State the tool status
(awaiting_user_approval or blocked and the reason) and repeat any safety_alert exactly.
Never claim anything is saved."""

SKILL_HINT = """
Skills: load a relevant skill only when asked for guidance, interpretation or tips.
For plain logging, do not load any skill."""

_loop = asyncio.new_event_loop()
threading.Thread(target=_loop.run_forever, daemon=True).start()


def _run_sync(coro, timeout=90):
    return asyncio.run_coroutine_threadsafe(coro, _loop).result(timeout)


def _skill_tools(agent_name: str) -> list:
    """SkillToolset for this agent, or nothing if the installed ADK has no skills support."""
    try:
        found = SK.adk_skills_for(agent_name)
        if not found:
            return []
        from google.adk.tools import skill_toolset

        return [skill_toolset.SkillToolset(skills=found)]
    except Exception:  # noqa: BLE001
        return []


def all_tools(state: dict) -> dict:
    return extra_tools.extend(state, memory_tools.extend(state, privacy.with_privacy(state, T.make_tools(state))))


def build_agents(state: dict, model: str):
    f = all_tools(state)
    cb = CB.make_callbacks(state)

    def specialist(name, description, role, tool_list):
        skill_tools = _skill_tools(name)
        return Agent(
            name=name, model=model, description=description,
            instruction=(f"You are the {role} specialist for a synthetic patient." + SPECIALIST_SUFFIX
                         + (SKILL_HINT if skill_tools else "")),
            tools=tool_list + skill_tools, **cb,
        )

    nutrition = specialist(
        "nutrition_agent", "Suggests safe foods, summarizes calories and prepares meal log entries.", "nutrition",
        [f["suggest_foods"], f["propose_log_meal"], f["get_calorie_summary"]])
    medication = specialist(
        "medication_agent", "Shows the medication schedule and prepares adherence log entries.", "medication",
        [f["get_patient_summary"], f["get_medication_schedule"], f["propose_log_medication"]])
    wellbeing = specialist(
        "wellbeing_agent", "Prepares mood and stress log entries.", "mood and stress",
        [f["propose_log_wellbeing"], f["propose_log_stress"]])
    vitals = specialist(
        "vitals_agent", "Prepares blood pressure, glucose and weight entries, flags unsafe values and calculates BMI.", "vitals",
        [f["propose_log_blood_pressure"], f["propose_log_glucose"], f["propose_log_weight"], f["calculate_bmi"]])
    lifestyle = specialist(
        "lifestyle_agent", "Prepares sleep, workout and water intake entries.", "sleep, exercise and hydration",
        [f["propose_log_sleep"], f["propose_log_workout"], f["propose_log_hydration"]])
    return Agent(
        name="coach", model=model,
        description="Health coach coordinator.",
        instruction=COACH_INSTRUCTION,
        tools=[
            f["get_patient_summary"], f["get_saved_records"], f["get_history_summary"],
            AgentTool(agent=nutrition), AgentTool(agent=medication), AgentTool(agent=wellbeing),
            AgentTool(agent=vitals), AgentTool(agent=lifestyle),
        ] + _skill_tools("coach"),
        **cb,
    )


class AdkEngine:
    def __init__(self, state: dict, model: str):
        self.model = model
        self.root = build_agents(state, model)
        self.service = InMemorySessionService()
        self.runner = Runner(agent=self.root, app_name=APP, session_service=self.service)
        self.user_id = "demo-user"
        self.session_id = uuid.uuid4().hex
        self._ready = False

    async def _run(self, text: str, pre: list):
        trace = tracing.start()
        for kind, name, detail, dur in pre:
            trace.add(kind, name, detail, dur)
        if not self._ready:
            res = self.service.create_session(
                app_name=APP, user_id=self.user_id, session_id=self.session_id
            )
            if inspect.isawaitable(res):
                await res
            self._ready = True
        msg = types.Content(role="user", parts=[types.Part(text=text)])
        final = ""
        async for ev in self.runner.run_async(
            user_id=self.user_id, session_id=self.session_id, new_message=msg
        ):
            if ev.is_final_response() and ev.content and ev.content.parts:
                t = "".join(p.text or "" for p in ev.content.parts if getattr(p, "text", None))
                if t.strip():
                    final = t.strip()
        if not final:
            raise ValueError("ADK returned no final text")
        return final, trace.to_dict()

    def run(self, text: str, pre: list = ()):
        return _run_sync(self._run(text, list(pre)))


def get_engine(holder, state: dict, model: str, api_key: str) -> AdkEngine:
    """One engine (and ADK session) per model, so a fallback model does not wipe the main one."""
    os.environ["GOOGLE_API_KEY"] = api_key
    os.environ.pop("GOOGLE_GENAI_USE_VERTEXAI", None)
    if not isinstance(holder.get("_adk"), dict):
        holder["_adk"] = {}
    engines = holder["_adk"]
    if model not in engines:
        engines[model] = AdkEngine(state, model)
    return engines[model]
