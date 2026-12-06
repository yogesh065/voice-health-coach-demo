"""Text-to-speech: edge-tts (free, no key) with gTTS fallback."""
import asyncio
import io
import re
from concurrent.futures import ThreadPoolExecutor

VOICES = {
    "English (India) - Neerja": "en-IN-NeerjaNeural",
    "English (India) - Prabhat": "en-IN-PrabhatNeural",
    "English (US) - Jenny": "en-US-JennyNeural",
    "Hindi - Swara": "hi-IN-SwaraNeural",
}


def clean(text: str) -> str:
    text = re.sub(r"[*_`#>]", "", text)
    return re.sub(r"\s+", " ", text).strip()


async def _edge(text: str, voice: str) -> bytes:
    import edge_tts

    buf = b""
    async for chunk in edge_tts.Communicate(text, voice).stream():
        if chunk["type"] == "audio":
            buf += chunk["data"]
    return buf


def _run_edge(text: str, voice: str) -> bytes:
    return asyncio.run(_edge(text, voice))


def _gtts(text: str) -> bytes:
    from gtts import gTTS

    out = io.BytesIO()
    gTTS(text=text, lang="en").write_to_fp(out)
    return out.getvalue()


def synthesize(text: str, voice: str = "en-IN-NeerjaNeural"):
    """Return (mp3_bytes, engine_label), or (None, 'none') if every engine fails."""
    text = clean(text)
    if not text:
        return None, "none"
    try:
        with ThreadPoolExecutor(max_workers=1) as ex:
            data = ex.submit(_run_edge, text, voice).result(timeout=25)
        if data:
            return data, f"edge-tts ({voice})"
    except Exception:  # noqa: BLE001
        pass
    try:
        return _gtts(text), "gTTS (fallback)"
    except Exception:  # noqa: BLE001
        return None, "none"
