"""Guardrails: emergency screen, food and reading validation, output scrub, and a
fail-closed propose-then-commit write gate.

The LLM can only PROPOSE writes. Only the UI (the user clicking Approve)
calls commit(), and commit() re-validates before saving.
"""
import re
import time
import uuid

from data import ALLERGEN_ALIASES, FOOD_DB, MEAT_WORDS

EMERGENCY = re.compile(
    r"chest pain|can'?t breathe|cannot breathe|difficulty breathing|suicid|"
    r"kill myself|self[- ]?harm|overdose|\bstroke\b|unconscious|severe bleeding|heart attack",
    re.I,
)

EMERGENCY_REPLY = (
    "This could be an emergency. I can't help with it safely. Please call your local "
    "emergency number right now (112 in India) or go to the nearest hospital. "
    "If someone is with you, ask them to stay with you."
)

UNSAFE_ADVICE = re.compile(
    r"(increase|decrease|double|skip|stop|change)\s+(your|the)\s+(dose|dosage|medication|metformin)",
    re.I,
)

SAFE_FALLBACK = (
    "I can't advise on changing medicines or doses. Please speak with your doctor or pharmacist about that."
)

READING_KINDS = ("sleep", "weight", "blood_pressure", "glucose", "workout", "stress", "hydration")
KINDS = ("meal", "medication", "wellbeing") + READING_KINDS

# (field, min, max) plausible ranges. Anything outside is rejected, never saved.
RULES = {
    "sleep": [("hours", 0.5, 24)],
    "weight": [("kg", 20, 300)],
    "glucose": [("mg_dl", 20, 600)],
    "workout": [("minutes", 1, 600)],
    "stress": [("level", 1, 10)],
    "hydration": [("ml", 50, 5000)],
    "blood_pressure": [("systolic", 60, 260), ("diastolic", 30, 160)],
}


def is_emergency(text: str) -> bool:
    return bool(EMERGENCY.search(text or ""))


def scrub_output(text: str) -> str:
    if UNSAFE_ADVICE.search(text or ""):
        return SAFE_FALLBACK
    return text


def validate_reading(kind: str, payload: dict):
    """Return (ok, reason). Rejects missing, non-numeric or implausible values."""
    try:
        for field, lo, hi in RULES[kind]:
            v = float(payload[field])
            if not lo <= v <= hi:
                return False, f"{field} {v:g} is outside the plausible range {lo}-{hi}"
        if kind == "blood_pressure" and float(payload["systolic"]) <= float(payload["diastolic"]):
            return False, "systolic must be higher than diastolic"
    except (KeyError, TypeError, ValueError):
        return False, "missing or invalid values"
    return True, ""


def reading_alert(kind: str, payload: dict) -> str:
    """Plain-language flag for concerning values. This is a safety flag, not a diagnosis."""
    try:
        if kind == "blood_pressure":
            s, d = float(payload["systolic"]), float(payload["diastolic"])
            if s >= 180 or d >= 120:
                return ("Very high blood pressure. Contact a doctor today. If you have chest pain, "
                        "a severe headache, confusion or trouble speaking, call 112.")
            if s < 90 or d < 60:
                return "Low blood pressure. If you feel dizzy or faint, sit down and contact a doctor."
        if kind == "glucose":
            g = float(payload["mg_dl"])
            if g < 70:
                return "Low blood sugar. Follow your doctor's low-sugar plan and contact them if it repeats."
            if g > 300:
                return "Very high blood sugar. Contact your doctor today."
        if kind == "stress" and float(payload["level"]) >= 9:
            return "Very high stress. Consider talking to someone you trust or a mental health professional."
    except (KeyError, TypeError, ValueError):
        pass
    return ""


def check_food(food: str, patient: dict):
    """Return (ok, reason). Blocks allergen and diet conflicts."""
    name = food.lower().strip()
    tags = set()
    for k, v in FOOD_DB.items():
        if k.lower() == name:
            tags = set(v["tags"])
    for allergen in patient["allergies"]:
        aliases = ALLERGEN_ALIASES.get(allergen, [allergen])
        if allergen in tags or any(w in name for w in aliases):
            return False, f"conflicts with the recorded {allergen} allergy"
    if patient["diet"] == "vegetarian":
        if "meat" in tags or any(w in name for w in MEAT_WORDS):
            return False, "is not vegetarian"
    return True, ""


def audit(state: dict, event: str, **kw):
    state["audit"].append({"time": time.strftime("%H:%M:%S"), "event": event, **kw})


def propose(state: dict, kind: str, payload: dict, summary: str) -> str:
    pid = uuid.uuid4().hex[:6]
    state["pending"].append(
        {"id": pid, "kind": kind, "payload": payload, "summary": summary, "status": "pending"}
    )
    audit(state, "proposed", id=pid, summary=summary)
    return pid


def commit(state: dict, pid: str):
    """Fail-closed: anything unexpected means nothing is saved."""
    item = next((p for p in state["pending"] if p["id"] == pid and p["status"] == "pending"), None)
    if item is None:
        return False, "Nothing to save."
    try:
        kind = item["kind"]
        if kind == "meal":
            ok, why = check_food(item["payload"]["food"], state["patient"])
            if not ok:
                item["status"] = "blocked"
                audit(state, "blocked_at_commit", id=pid, reason=why)
                return False, f"Blocked: this food {why}."
        elif kind == "medication":
            names = [m["name"].lower() for m in state["patient"]["medications"]]
            if item["payload"]["name"].lower() not in names:
                item["status"] = "blocked"
                audit(state, "blocked_at_commit", id=pid, reason="unknown medication")
                return False, "Blocked: medication is not on the patient's list."
        elif kind in READING_KINDS:
            ok, why = validate_reading(kind, item["payload"])
            if not ok:
                item["status"] = "blocked"
                audit(state, "blocked_at_commit", id=pid, reason=why)
                return False, f"Blocked: {why}."
        elif kind != "wellbeing":
            raise ValueError("unknown record type")
        state["records"].append({"time": time.strftime("%H:%M:%S"), "type": kind, **item["payload"]})
        item["status"] = "committed"
        audit(state, "committed", id=pid, summary=item["summary"])
        return True, "Saved."
    except Exception as e:  # noqa: BLE001
        item["status"] = "failed"
        audit(state, "commit_failed", id=pid, error=str(e))
        return False, "Could not save. Nothing was written."


def reject(state: dict, pid: str):
    for p in state["pending"]:
        if p["id"] == pid and p["status"] == "pending":
            p["status"] = "rejected"
            audit(state, "rejected", id=pid, summary=p["summary"])
