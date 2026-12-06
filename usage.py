"""Token usage and estimated cost. Counts come from the model's usage reports; cost is an estimate.

List prices in USD per 1M tokens (input, output) as published in Dec 2026. Entries marked approximate
reuse the price of the same-tier model. On the free tier the real bill is $0.
"""
PRICES = {
    "gemini-3.8-flash": (0.75, 3.75),
    "gemini-3.6-flash": (0.75, 3.75),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.1-flash-lite": (0.30, 2.50),
}
PRICES_2027 = {"gemini-3.8-flash": (1.50, 7.50)}
APPROX = {"gemini-3.6-flash", "gemini-3.1-flash-lite"}
DEFAULT = (0.75, 3.75)


def rate(model, future: bool = False):
    key = next((k for k in PRICES if k in (model or "")), None)
    if key is None:
        return DEFAULT
    if future and key in PRICES_2027:
        return PRICES_2027[key]
    return PRICES[key]


def cost(model, tokens_in: int, tokens_out: int, future: bool = False) -> float:
    r_in, r_out = rate(model, future)
    return (tokens_in * r_in + tokens_out * r_out) / 1_000_000


def rows(messages: list, future: bool = False) -> list:
    """One row per assistant reply, including the transcription call that fed it."""
    out, pend, n = [], None, 0
    for m in messages:
        meta = m.get("meta") or {}
        if m["role"] == "user":
            pend = meta
            continue
        if not meta:
            continue
        n += 1
        calls = (meta.get("usage") or {}).get("calls", [])
        tin = sum(c.get("tokens_in", 0) for c in calls)
        tout = sum(c.get("tokens_out", 0) for c in calls)
        c_cost = sum(cost(c.get("model"), c.get("tokens_in", 0), c.get("tokens_out", 0), future) for c in calls)
        p = pend or {}
        sin, sout = p.get("stt_in", 0), p.get("stt_out", 0)
        s_cost = cost(p.get("stt_model"), sin, sout, future) if (sin or sout) else 0.0
        out.append({
            "reply": n, "engine": meta.get("engine"), "model": meta.get("model"),
            "latency_s": meta.get("latency"), "llm_calls": len(calls),
            "reply_in": tin, "reply_out": tout, "stt_in": sin, "stt_out": sout,
            "tokens": tin + tout + sin + sout, "cost_usd": round(c_cost + s_cost, 6),
        })
        pend = None
    return out


def breakdown(messages: list, key: str, future: bool = False) -> list:
    """Aggregate model calls by 'agent' or 'model'."""
    agg = {}
    for m in messages:
        for c in ((m.get("meta") or {}).get("usage") or {}).get("calls", []):
            k = c.get(key) or "?"
            a = agg.setdefault(k, {key: k, "calls": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0})
            a["calls"] += 1
            a["tokens_in"] += c.get("tokens_in", 0)
            a["tokens_out"] += c.get("tokens_out", 0)
            a["cost_usd"] += cost(c.get("model"), c.get("tokens_in", 0), c.get("tokens_out", 0), future)
    for a in agg.values():
        a["cost_usd"] = round(a["cost_usd"], 6)
    return sorted(agg.values(), key=lambda a: -(a["tokens_in"] + a["tokens_out"]))
