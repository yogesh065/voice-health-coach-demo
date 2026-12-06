"""Printable HTML health report built from saved records (open it and print to PDF)."""
import datetime as dt
import html

MAIN = {
    "blood_pressure": ("Blood pressure", ["systolic", "diastolic"]),
    "glucose": ("Glucose (mg/dL)", ["mg_dl"]),
    "weight": ("Weight (kg)", ["kg"]),
    "sleep": ("Sleep (hours)", ["hours"]),
    "workout": ("Workout (minutes)", ["minutes"]),
    "stress": ("Stress (1-10)", ["level"]),
    "meal": ("Meals (kcal)", ["calories"]),
}


def _latest(kind: str, r: dict) -> str:
    if kind == "blood_pressure":
        return f"{r.get('systolic')}/{r.get('diastolic')}"
    for f in MAIN[kind][1]:
        if f in r:
            return str(r[f])
    return "-"


def build(patient: dict, records: list, insights: list) -> str:
    e = html.escape
    today = dt.date.today().isoformat()
    rows = []
    for kind, (label, fields) in MAIN.items():
        rs = [r for r in records if r.get("type") == kind]
        if not rs:
            continue
        avgs = []
        for f in fields:
            v = [r[f] for r in rs if isinstance(r.get(f), (int, float))]
            if v:
                avgs.append(f"{sum(v) / len(v):.1f}")
        rows.append(f"<tr><td>{e(label)}</td><td>{len(rs)}</td><td>{e(_latest(kind, rs[-1]))}</td><td>{e(' / '.join(avgs) or '-')}</td></tr>")
    flagged = [r for r in records if r.get("flag")]
    ins = "".join(f"<li>{e(icon)} {e(text)}</li>" for icon, text, _ in insights) or "<li>No insights yet.</li>"
    fl = "".join(f"<li>{e(str(r.get('date', '')))} {e(r['type'])}: {e(r['flag'])}</li>" for r in flagged) or "<li>None</li>"
    last = records[-40:]
    trs = "".join(
        f"<tr><td>{e(str(r.get('date', '')))}</td><td>{e(str(r.get('type', '')))}</td>"
        f"<td>{e(', '.join(f'{k}={v}' for k, v in r.items() if k not in ('date', 'time', 'type', 'flag')))}</td></tr>"
        for r in last)
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Health report</title>
<style>body{{font-family:system-ui,Segoe UI,Arial;max-width:820px;margin:30px auto;color:#1b1f33;line-height:1.5}}
h1{{margin-bottom:0}}table{{border-collapse:collapse;width:100%;margin:10px 0}}th,td{{border:1px solid #ccd;padding:6px 9px;text-align:left;font-size:.92rem}}
th{{background:#eef}}.note{{background:#fff4e5;border:1px solid #f0c27b;padding:10px 14px;border-radius:8px;font-size:.9rem}}</style></head><body>
<h1>Health summary</h1><p>Synthetic patient: {e(patient['name'])}, {e(str(patient['age']))} &middot; Generated {today} &middot; {len(records)} records</p>
<div class="note">Demo report built from dummy data. General guidance only. Not medical advice and not a clinical document.</div>
<h2>Overview</h2><table><tr><th>Measure</th><th>Entries</th><th>Latest</th><th>Average</th></tr>{''.join(rows) or '<tr><td colspan=4>No data</td></tr>'}</table>
<h2>Insights</h2><ul>{ins}</ul><h2>Flagged readings</h2><ul>{fl}</ul>
<h2>Recent records</h2><table><tr><th>Date</th><th>Type</th><th>Details</th></tr>{trs}</table></body></html>"""
