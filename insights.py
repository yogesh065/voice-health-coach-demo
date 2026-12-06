"""Deterministic insights and streak from saved records. General guidance, not diagnosis."""
import datetime as dt


def _vals(records, kind, field):
    return [r[field] for r in records if r.get("type") == kind and isinstance(r.get(field), (int, float))]


def bp_category(sys_avg: float, dia_avg: float) -> str:
    if sys_avg > 180 or dia_avg > 120:
        return "urgent"
    if sys_avg >= 140 or dia_avg >= 90:
        return "stage 2 high"
    if sys_avg >= 130 or dia_avg >= 80:
        return "stage 1 high"
    if sys_avg >= 120:
        return "elevated"
    return "normal"


def compute(records: list) -> list:
    """Return a list of (icon, text, level) where level is good, info or warn."""
    out = []
    today = dt.date.today()

    sy, di = _vals(records, "blood_pressure", "systolic"), _vals(records, "blood_pressure", "diastolic")
    if sy and di:
        s, d = sum(sy) / len(sy), sum(di) / len(di)
        cat = bp_category(s, d)
        lvl = "good" if cat == "normal" else ("warn" if cat in ("stage 2 high", "urgent") else "info")
        out.append(("💓", f"Average blood pressure {s:.0f}/{d:.0f} over {len(sy)} readings: {cat} range (general guidance).", lvl))

    fasting = [r["mg_dl"] for r in records if r.get("type") == "glucose" and r.get("context") == "fasting"]
    gl = fasting or _vals(records, "glucose", "mg_dl")
    if gl:
        g = sum(gl) / len(gl)
        if 80 <= g <= 130:
            out.append(("🩸", f"Average glucose {g:.0f} mg/dL is within the common fasting target of 80-130. Your care team sets your own target.", "good"))
        else:
            side = "above" if g > 130 else "below"
            out.append(("🩸", f"Average glucose {g:.0f} mg/dL is {side} the common 80-130 fasting target. Mention it to your care team.", "warn"))

    sl = _vals(records, "sleep", "hours")
    if sl:
        a = sum(sl) / len(sl)
        out.append(("😴", f"Average sleep {a:.1f} h over {len(sl)} nights" + (": meets the 7-hour guideline." if a >= 7 else ": below the 7-hour guideline."),
                    "good" if a >= 7 else "info"))

    week_start = (today - dt.timedelta(days=6)).isoformat()
    wk = sum(r.get("minutes", 0) for r in records
             if r.get("type") == "workout" and str(r.get("date") or today.isoformat()) >= week_start)
    if wk:
        out.append(("🚶", f"{int(wk)} active minutes in the last 7 days (guideline: about 150).", "good" if wk >= 150 else "info"))

    st_vals = _vals(records, "stress", "level")
    if len(st_vals) >= 2:
        diff = st_vals[-1] - st_vals[0]
        word = "down" if diff < 0 else ("up" if diff > 0 else "steady")
        out.append(("🧘", f"Stress is {word} ({st_vals[0]} to {st_vals[-1]} on the 1-10 scale).", "good" if diff <= 0 else "warn"))

    wt = _vals(records, "weight", "kg")
    if len(wt) >= 2:
        out.append(("⚖️", f"Weight changed {wt[-1] - wt[0]:+.1f} kg ({wt[0]:g} to {wt[-1]:g}).", "info"))

    flagged = [r for r in records if r.get("flag")]
    if flagged:
        out.append(("⚠️", f"{len(flagged)} reading(s) were flagged. Please review them with your care team.", "warn"))
    return out


def streak(records: list):
    """Return (consecutive days with at least one record, whether today has one)."""
    today = dt.date.today()
    days = {str(r.get("date") or today.isoformat()) for r in records}
    logged_today = today.isoformat() in days
    d = today if logged_today else today - dt.timedelta(days=1)
    n = 0
    while d.isoformat() in days:
        n += 1
        d -= dt.timedelta(days=1)
    return n, logged_today
