"""Google ADK callbacks: tracing, token usage and privacy shield on every agent.

Parameter names must match ADK's documented names exactly.
"""
import guardrails as gr
import privacy
import tracing


def make_callbacks(state: dict) -> dict:
    def _on() -> bool:
        return state.get("privacy_on", True)

    def before_agent_callback(callback_context):
        t = tracing.current()
        if t:
            t.open("agent", callback_context.agent_name)
        return None

    def after_agent_callback(callback_context):
        t = tracing.current()
        if t:
            t.close("agent")
        return None

    def before_model_callback(callback_context, llm_request):
        found = {}
        if _on():
            names = privacy.name_tokens(state["patient"]["name"])
            for content in (llm_request.contents or []):
                for part in (content.parts or []):
                    if getattr(part, "text", None):
                        new, f = privacy.redact(part.text, names)
                        if f:
                            part.text = new
                            for k, v in f.items():
                                found[k] = found.get(k, 0) + v
        if found:
            gr.audit(state, "phi_masked_before_model", agent=callback_context.agent_name, found=privacy.fmt(found))
        t = tracing.current()
        if t:
            t.open("llm", str(getattr(llm_request, "model", None) or "model"),
                   "PII masked: " + privacy.fmt(found) if found else "", agent=callback_context.agent_name)
        return None

    def after_model_callback(callback_context, llm_response):
        detail, tin, tout = "", 0, 0
        try:
            um = llm_response.usage_metadata
            if um:
                tin = int(getattr(um, "prompt_token_count", 0) or 0)
                tout = int((getattr(um, "candidates_token_count", 0) or 0) + (getattr(um, "thoughts_token_count", 0) or 0))
                detail = f"tokens in={tin} out={tout}"
            parts = (llm_response.content.parts if llm_response.content else None) or []
            for part in parts:
                if getattr(part, "text", None) and _on():
                    new, f = privacy.scan_output(part.text)
                    if f:
                        part.text = new
                        detail += " | output masked: " + privacy.fmt(f)
                        gr.audit(state, "phi_masked_in_output", agent=callback_context.agent_name, found=privacy.fmt(f))
                if getattr(part, "function_call", None):
                    detail += f" | calls {part.function_call.name}"
        except Exception:  # noqa: BLE001
            pass
        t = tracing.current()
        if t:
            t.close("llm", detail.strip(" |"), tokens_in=tin, tokens_out=tout)
        return None

    def before_tool_callback(tool, args, tool_context):
        t = tracing.current()
        if t:
            t.open("tool", tool.name, str(dict(args or {})))
        return None

    def after_tool_callback(tool, args, tool_context, tool_response):
        t = tracing.current()
        if t:
            t.close("tool", "-> " + str(tool_response)[:160])
        return None

    return {
        "before_agent_callback": before_agent_callback,
        "after_agent_callback": after_agent_callback,
        "before_model_callback": before_model_callback,
        "after_model_callback": after_model_callback,
        "before_tool_callback": before_tool_callback,
        "after_tool_callback": after_tool_callback,
    }
