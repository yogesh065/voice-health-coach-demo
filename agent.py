"""Gemini agent with tools. Tools only PROPOSE writes; the user approves in the UI."""
from google import genai
from google.genai import types

import guardrails as gr
from data import FOOD_DB

DEFAULT_MODEL = "gemini-2.5-flash"

SYSTEM = """You are a friendly demo health coach for a SYNTHETIC patient. Replies are spoken aloud,
so keep them to 1-3 short sentences, plain text, no markdown, no lists.
Rules:
- Use tools for patient facts, food suggestions and logging. Never invent patient data.
- To log a meal, medication or mood, call the matching propose_* tool. Then say you prepared it and
  the user must press Approve. Never say it is already saved.
- Never diagnose, never change medicine doses. Send those questions to a doctor.
- If a tool says a food is blocked, explain why and offer a safe alternative."""


def get_client(api_key: str):
    return genai.Client(api_key=api_key)


def transcribe(client, audio_bytes: bytes, model: str = DEFAULT_MODEL) -> str:
    resp = client.models.generate_content(
        model=model,
        contents=[
            "Transcribe this audio verbatim. Output only the transcript, nothing else.",
            types.Part.from_bytes(data=audio_bytes, mime_type="audio/wav"),
        ],
    )
    return (resp.text or "").strip()


def make_tools(state: dict):
    patient = state["patient"]

    def get_patient_summary() -> dict:
        """Get the patient's conditions, allergies, diet and medications."""
        return patient

    def suggest_foods(meal_type: str) -> dict:
        """Suggest safe foods for a meal type (breakfast, lunch, dinner or snack).
        Foods that conflict with allergies or diet are filtered out."""
        safe, blocked = [], []
        for name, info in FOOD_DB.items():
            ok, why = gr.check_food(name, patient)
            (safe if ok else blocked).append(
                {"food": name, "calories": info["cal"]} if ok else {"food": name, "reason": why}
            )
        gr.audit(state, "suggest_foods", meal=meal_type, safe=len(safe), blocked=len(blocked))
        return {"meal_type": meal_type, "safe_options": safe, "blocked": blocked}

    def propose_log_meal(food: str, calories: int) -> dict:
        """Prepare a meal log entry. It is NOT saved until the user approves."""
        ok, why = gr.check_food(food, patient)
        if not ok:
            gr.audit(state, "blocked_at_propose", food=food, reason=why)
            return {"status": "blocked", "reason": f"{food} {why}"}
        pid = gr.propose(state, "meal", {"food": food, "calories": calories}, f"Log meal: {food} ({calories} kcal)")
        return {"status": "awaiting_user_approval", "proposal_id": pid}

    def propose_log_medication(name: str, taken: bool) -> dict:
        """Prepare a medication adherence entry (taken or not). Not saved until approved."""
        known = [m["name"].lower() for m in patient["medications"]]
        if name.lower() not in known:
            return {"status": "blocked", "reason": f"{name} is not on the patient's medication list"}
        pid = gr.propose(
            state, "medication", {"name": name, "taken": taken},
            f"Log medication: {name} {'taken' if taken else 'not taken'}",
        )
        return {"status": "awaiting_user_approval", "proposal_id": pid}

    def propose_log_wellbeing(mood: int, note: str) -> dict:
        """Prepare a wellbeing entry. mood is 1 (low) to 5 (great). Not saved until approved."""
        mood = max(1, min(5, int(mood)))
        pid = gr.propose(state, "wellbeing", {"mood": mood, "note": note}, f"Log mood {mood}/5: {note}")
        return {"status": "awaiting_user_approval", "proposal_id": pid}

    return [get_patient_summary, suggest_foods, propose_log_meal, propose_log_medication, propose_log_wellbeing]


def respond(client, messages: list, user_text: str, state: dict, model: str = DEFAULT_MODEL) -> str:
    if gr.is_emergency(user_text):
        gr.audit(state, "emergency_screen", text=user_text[:60])
        return gr.EMERGENCY_REPLY

    contents = []
    started = False
    for m in messages:
        if m["role"] == "user":
            started = True
        if started:
            role = "user" if m["role"] == "user" else "model"
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=m["content"])]))
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_text)]))

    try:
        resp = client.models.generate_content(
            model=model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM, tools=make_tools(state), temperature=0.4
            ),
        )
        text = (resp.text or "").strip() or "Sorry, I didn't catch that. Could you say it again?"
    except Exception as e:  # noqa: BLE001
        gr.audit(state, "llm_error", error=str(e)[:120])
        return "I hit a model error, possibly the free-tier rate limit. Please try again in a minute."
    return gr.scrub_output(text)
