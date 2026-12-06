"""Shared tools. Used by the Google ADK agents and by the single-agent fallback.
Tools only PROPOSE writes; the user approves in the UI (see guardrails.commit)."""
import guardrails as gr
from data import FOOD_DB


def make_tools(state: dict) -> dict:
    patient = state["patient"]

    def _reading(kind: str, payload: dict, summary: str) -> dict:
        ok, why = gr.validate_reading(kind, payload)
        if not ok:
            gr.audit(state, "blocked_at_propose", kind=kind, reason=why)
            return {"status": "blocked", "reason": why}
        alert = gr.reading_alert(kind, payload)
        if alert:
            payload = {**payload, "flag": alert}
            gr.audit(state, "safety_flag", kind=kind, flag=alert[:60])
        pid = gr.propose(state, kind, payload, summary + (" [FLAGGED]" if alert else ""))
        out = {"status": "awaiting_user_approval", "proposal_id": pid}
        if alert:
            out["safety_alert"] = alert
        return out

    def get_patient_summary() -> dict:
        """Get the patient's conditions, allergies, diet and medications."""
        return patient

    def get_saved_records(record_type: str = "") -> dict:
        """Get records already saved in this session. Optionally filter by record_type:
        meal, medication, wellbeing, sleep, weight, blood_pressure, glucose, workout or stress.
        Leave empty for everything."""
        recs = [r for r in state["records"] if not record_type or r.get("type") == record_type]
        return {"count": len(recs), "records": recs}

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
        """Prepare a mood entry. mood is 1 (low) to 5 (great). Not saved until approved."""
        mood = max(1, min(5, int(mood)))
        pid = gr.propose(state, "wellbeing", {"mood": mood, "note": note}, f"Log mood {mood}/5: {note}")
        return {"status": "awaiting_user_approval", "proposal_id": pid}

    def propose_log_sleep(hours: float, quality: int) -> dict:
        """Prepare a sleep entry: hours slept last night and quality from 1 (poor) to 5 (great).
        Not saved until approved."""
        q = max(1, min(5, int(quality)))
        return _reading("sleep", {"hours": float(hours), "quality": q}, f"Log sleep: {float(hours):g} h, quality {q}/5")

    def propose_log_weight(kg: float) -> dict:
        """Prepare a body weight entry in kilograms. Not saved until approved."""
        return _reading("weight", {"kg": float(kg)}, f"Log weight: {float(kg):g} kg")

    def propose_log_blood_pressure(systolic: int, diastolic: int) -> dict:
        """Prepare a blood pressure entry in mmHg (systolic over diastolic). Not saved until approved."""
        return _reading(
            "blood_pressure", {"systolic": int(systolic), "diastolic": int(diastolic)},
            f"Log blood pressure: {int(systolic)}/{int(diastolic)} mmHg",
        )

    def propose_log_glucose(mg_dl: int, context: str) -> dict:
        """Prepare a blood glucose entry in mg/dL. context is one of fasting, before meal, after meal or bedtime.
        Not saved until approved."""
        return _reading(
            "glucose", {"mg_dl": int(mg_dl), "context": context},
            f"Log glucose: {int(mg_dl)} mg/dL ({context})",
        )

    def propose_log_workout(activity: str, minutes: int) -> dict:
        """Prepare a workout entry: activity name and duration in minutes. Not saved until approved."""
        return _reading(
            "workout", {"activity": activity, "minutes": int(minutes)},
            f"Log workout: {activity} for {int(minutes)} min",
        )

    def propose_log_stress(level: int, note: str) -> dict:
        """Prepare a stress entry. level is 1 (calm) to 10 (extreme). Not saved until approved."""
        return _reading("stress", {"level": int(level), "note": note}, f"Log stress: {int(level)}/10 ({note})")

    fns = [
        get_patient_summary, get_saved_records, suggest_foods,
        propose_log_meal, propose_log_medication, propose_log_wellbeing,
        propose_log_sleep, propose_log_weight, propose_log_blood_pressure,
        propose_log_glucose, propose_log_workout, propose_log_stress,
    ]
    return {f.__name__: f for f in fns}
