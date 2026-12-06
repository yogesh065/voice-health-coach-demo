"""End-to-end request tracing. One Trace per user request, filled by ADK callbacks.

Spans: guardrail / privacy (pre-checks), agent, llm, tool. Nesting follows the call stack,
so coach -> nutrition_agent (as a tool) -> its llm and tool calls appear as a tree.
llm spans also carry agent, tokens_in and tokens_out for usage and cost reporting.
"""
import contextvars
import time
import uuid

_CURRENT = contextvars.ContextVar("health_coach_trace", default=None)


class Trace:
    def __init__(self):
        self.request_id = uuid.uuid4().hex[:8]
        self.t0 = time.perf_counter()
        self.spans = []
        self.stack = []

    def _now_ms(self) -> int:
        return int((time.perf_counter() - self.t0) * 1000)

    def add(self, kind: str, name: str, detail: str = "", dur_ms: int = 0):
        """Add an already-finished top-level span (pre-checks)."""
        self.spans.append({
            "id": len(self.spans) + 1, "parent": 0, "depth": 0, "kind": kind, "name": name,
            "detail": detail[:200], "start_ms": 0, "dur_ms": dur_ms, "_t": None,
        })

    def open(self, kind: str, name: str, detail: str = "", **extra):
        sp = {
            "id": len(self.spans) + 1,
            "parent": self.stack[-1]["id"] if self.stack else 0,
            "depth": len(self.stack),
            "kind": kind, "name": name, "detail": detail[:200],
            "start_ms": self._now_ms(), "dur_ms": None, "_t": time.perf_counter(),
        }
        sp.update(extra)
        self.spans.append(sp)
        self.stack.append(sp)
        return sp

    def close(self, kind: str, detail: str = "", **extra):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]["kind"] == kind:
                sp = self.stack.pop(i)
                sp["dur_ms"] = int((time.perf_counter() - sp["_t"]) * 1000)
                if detail:
                    sp["detail"] = detail[:200]
                sp.update(extra)
                return sp
        return None

    def to_dict(self) -> dict:
        now = time.perf_counter()
        for sp in self.spans:
            if sp["dur_ms"] is None:
                sp["dur_ms"] = int((now - sp["_t"]) * 1000)
        return {
            "request_id": self.request_id,
            "total_ms": self._now_ms(),
            "spans": [{k: v for k, v in sp.items() if not k.startswith("_")} for sp in self.spans],
        }


def start() -> Trace:
    t = Trace()
    _CURRENT.set(t)
    return t


def current():
    return _CURRENT.get()


def render_waterfall(trace: dict, width: int = 36) -> str:
    total = max(trace["total_ms"], 1)
    lines = [f"request {trace['request_id']}   total {trace['total_ms']} ms   spans {len(trace['spans'])}"]
    for s in trace["spans"]:
        d = s["dur_ms"] or 0
        off = min(int(s["start_ms"] / total * width), width - 1)
        length = max(1, int(d / total * width))
        bar = " " * off + "\u2588" * min(length, width - off)
        label = "  " * s["depth"] + f"{s['kind']}: {s['name']}"
        lines.append(f"{label:<46.46} |{bar:<{width}}| {d:>5} ms  {s['detail'][:80]}")
    return "\n".join(lines)
