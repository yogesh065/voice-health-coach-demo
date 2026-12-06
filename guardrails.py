"""Guardrails: emergency screen, food safety check, output scrub, and a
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


def is_emergency(text: str) -> bool:
    return bool(EMERGENCY.search(text or ""))


def scrub_output(text: str) -> str:
    if UNSAFE_ADVICE.search(text or ""):
        return SAFE_FALLBACK
    return text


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
        if item["kind"] == "meal":
            ok, why = check_food(item["payload"]["food"], state["patient"])
            if not ok:
                item["status"] = "blocked"
                audit(state, "blocked_at_commit", id=pid, reason=why)
                return False, f"Blocked: this food {why}."
        elif item["kind"] == "medication":
            names = [m["name"].lower() for m in state["patient"]["medications"]]
            if item["payload"]["name"].lower() not in names:
                item["status"] = "blocked"
                audit(state, "blocked_at_commit", id=pid, reason="unknown medication")
                return False, "Blocked: medication is not on the patient's list."
        elif item["kind"] != "wellbeing":
            raise ValueError("unknown record type")
        state["records"].append({"time": time.strftime("%H:%M:%S"), "type": item["kind"], **item["payload"]})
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
