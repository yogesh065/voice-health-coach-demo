"""Shared tools. Used by the Google ADK agents and by the single-agent fallback.
Tools only PROPOSE writes; the user approves in the UI (see guardrails.commit)."""
import guardrails as gr
from data import FOOD_DB


def make_tools(state: dict) -> dict:
    patient = state["patient"]

    def get_patient_summary() -> dict:
        """Get the patient's conditions, allergies, diet and medications."""
        return patient

    def get_saved_records() -> dict:
        """Get everything already saved in this session: meals, medications and mood entries."""
        return {"count": len(state["records"]), "records": state["records"]}

    def suggest_foods(meal_type: str) -> dict:
        """Suggest safe foods for a meal type (breakfast, lunch, dinner or snack).
        Foods that conflict with allergies or diet are filtered out."""
        safe, blocked = [], []
        for name, info in FOOD_DB.items():
            ok, why = gr.check_food(name, patient)
            if ok:
                safe.append({"food": name, "calories": info["cal"]})
            else:
                blocked.append({"food": name, "reason": why})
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

    fns = [
        get_patient_summary, get_saved_records, suggest_foods,
        propose_log_meal, propose_log_medication, propose_log_wellbeing,
    ]
    return {f.__name__: f for f in fns}
