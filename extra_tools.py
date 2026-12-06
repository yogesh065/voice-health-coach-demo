"""Extra capabilities: BMI, calorie summary, medication schedule, hydration logging.
Writes are still propose-only; the user approves in the UI."""
import datetime as dt

import guardrails as gr

CALORIE_TARGET = 1800


def extend(state: dict, tool_map: dict) -> dict:
    patient = state["patient"]

    def _today() -> str:
        return dt.date.today().isoformat()

    def calculate_bmi(weight_kg: float, height_cm: float) -> dict:
        """Calculate body mass index from weight in kg and height in cm and name the general adult category."""
        w, h = float(weight_kg), float(height_cm)
        if not (20 <= w <= 300 and 100 <= h <= 230):
            return {"status": "blocked", "reason": "weight or height is outside the plausible range"}
        bmi = w / ((h / 100) ** 2)
        if bmi < 18.5:
            cat = "underweight range"
        elif bmi < 25:
            cat = "healthy range"
        elif bmi < 30:
            cat = "overweight range"
        else:
            cat = "obesity range"
        return {"bmi": round(bmi, 1), "category": cat,
                "note": "General adult WHO categories. Some guidelines use lower cut-offs for South Asian adults. "
                        "BMI is a screening number, not a diagnosis."}

    def get_calorie_summary(date: str = "") -> dict:
        """Add up meal calories saved for a date (YYYY-MM-DD, default today) against a general 1800 kcal demo target."""
        day = date or _today()
        meals = [r for r in state["records"] if r.get("type") == "meal" and str(r.get("date") or _today()) == day]
        total = int(sum(r.get("calories", 0) for r in meals))
        return {"date": day, "meals_logged": len(meals), "total_kcal": total, "demo_target_kcal": CALORIE_TARGET,
                "remaining_kcal": CALORIE_TARGET - total, "note": "General demo target, not personalised."}

    def get_medication_schedule() -> dict:
        """List the patient's medications with their schedule and whether today's dose was logged as taken."""
        taken = {str(r.get("name")).lower() for r in state["records"]
                 if r.get("type") == "medication" and r.get("taken") is True and str(r.get("date") or _today()) == _today()}
        items = [{"name": m["name"], "schedule": m["schedule"], "logged_taken_today": m["name"].lower() in taken}
                 for m in patient["medications"]]
        return {"date": _today(), "medications": items}

    def propose_log_hydration(ml: int) -> dict:
        """Prepare a water intake entry in millilitres (one glass is about 250 ml). Not saved until approved."""
        payload = {"ml": int(ml)}
        ok, why = gr.validate_reading("hydration", payload)
        if not ok:
            gr.audit(state, "blocked_at_propose", kind="hydration", reason=why)
            return {"status": "blocked", "reason": why}
        pid = gr.propose(state, "hydration", payload, f"Log water: {int(ml)} ml")
        return {"status": "awaiting_user_approval", "proposal_id": pid}

    out = dict(tool_map)
    for fn in (calculate_bmi, get_calorie_summary, get_medication_schedule, propose_log_hydration):
        out[fn.__name__] = fn
    return out
