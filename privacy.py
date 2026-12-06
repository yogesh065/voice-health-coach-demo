"""Privacy shield for PHI/PII. Demo-grade, regex based.

Patterns of data flow:
  1. Input shield: mask identifiers in user text BEFORE any model sees it.
  2. Pseudonymization: the patient's name is replaced by [PATIENT] in tool results and prompts,
     and restored only in the final text shown to the user.
  3. Output DLP: mask phone, email and ID numbers if a model ever emits them.

This is a teaching demo. It is NOT a HIPAA control: regexes miss things, and the audio you
speak is sent to the transcription model before any text can be redacted.
"""
import re
from collections import Counter

PATTERNS = [
    ("MRN", re.compile(r"\b(?:mrn|medical record(?: number)?|patient id)\s*[:#]?\s*[A-Za-z]*\d{4,}\b", re.I)),
    ("AADHAAR", re.compile(r"(?<!\d)\d{4}\s\d{4}\s\d{4}(?!\d)")),
    ("SSN", re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("PHONE", re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)|(?<!\d)\d{3}[-.\s]\d{3}[-.\s]\d{4}(?!\d)")),
    ("DATE", re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b")),
]
OUTPUT_LABELS = {"AADHAAR", "SSN", "PAN", "EMAIL", "PHONE"}
DOCTOR = re.compile(r"\bDr\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?")
NAME_INTRO = re.compile(r"(?i:my name is|this is|call me)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)")


def name_tokens(full_name: str) -> list:
    parts = full_name.split()
    return [full_name] + parts[:1] if len(parts) > 1 else [full_name]


def redact(text: str, names=()):
    """Return (masked_text, findings). findings maps label -> count."""
    found = Counter()
    for n in sorted((n for n in names if n), key=len, reverse=True):
        text, k = re.subn(rf"\b{re.escape(n)}\b", "[PATIENT]", text, flags=re.I)
        found["PATIENT_NAME"] += k
    text, k = DOCTOR.subn("[DOCTOR]", text)
    found["DOCTOR"] += k
    text, k = NAME_INTRO.subn(lambda m: m.group(0)[: m.start(1) - m.start(0)] + "[NAME]", text)
    found["NAME"] += k
    for label, pat in PATTERNS:
        text, k = pat.subn(f"[{label}]", text)
        found[label] += k
    return text, {k: v for k, v in found.items() if v}


def scan_output(text: str):
    """Output DLP: mask identifiers a model should never emit."""
    found = Counter()
    for label, pat in PATTERNS:
        if label in OUTPUT_LABELS:
            text, k = pat.subn(f"[{label}]", text)
            found[label] += k
    return text, {k: v for k, v in found.items() if v}


def restore(text: str, full_name: str) -> str:
    """Put the patient's first name back for display only."""
    return text.replace("[PATIENT]", full_name.split()[0])


def fmt(findings: dict) -> str:
    return ", ".join(f"{k} x{v}" for k, v in findings.items())


def with_privacy(state: dict, tool_map: dict) -> dict:
    """Wrap get_patient_summary so the model sees [PATIENT] instead of the real name."""
    inner = tool_map["get_patient_summary"]

    def get_patient_summary() -> dict:
        """Get the patient's conditions, allergies, diet and medications."""
        data = dict(inner())
        if state.get("privacy_on", True):
            data["name"] = "[PATIENT]"
        return data

    out = dict(tool_map)
    out["get_patient_summary"] = get_patient_summary
    return out
