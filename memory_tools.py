"""History tool: lets agents answer questions about the last 10 days."""
import datetime as dt

FIELDS = {
    "blood_pressure": ["systolic", "diastolic"],
    "glucose": ["mg_dl"],
    "weight": ["kg"],
    "sleep": ["hours"],
    "workout": ["minutes"],
    "stress": ["level"],
    "meal": ["calories"],
    "hydration": ["ml"],
}
MAX_DAYS = 10


def extend(state: dict, tool_map: dict) -> dict:
    def get_history_summary(days: int = 10, record_type: str = "") -> dict:
        """Summarize the patient's saved records from the last N days (maximum 10).
        Optionally filter by record_type: meal, medication, wellbeing, sleep, weight, blood_pressure,
        glucose, workout, stress or hydration. Returns counts plus first, last, average, min and max per field."""
        days = max(1, min(int(days), MAX_DAYS))
        today = dt.date.today()
        cutoff = (today - dt.timedelta(days=days - 1)).isoformat()
        recs = []
        for r in state["records"]:
            if record_type and r.get("type") != record_type:
                continue
            if str(r.get("date") or today.isoformat()) >= cutoff:
                recs.append(r)
        out = {"window_days": days, "from": cutoff, "count": len(recs), "by_type": {}}
        for kind in sorted({r.get("type") for r in recs}):
            rows = [r for r in recs if r.get("type") == kind]
            info = {"entries": len(rows)}
            for f in FIELDS.get(kind, []):
                vals = [r[f] for r in rows if isinstance(r.get(f), (int, float))]
                if vals:
                    info[f] = {"first": vals[0], "last": vals[-1], "avg": round(sum(vals) / len(vals), 1),
                               "min": min(vals), "max": max(vals)}
            out["by_type"][kind] = info
        return out

    result = dict(tool_map)
    result["get_history_summary"] = get_history_summary
    return result
