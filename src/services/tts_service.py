"""Text-to-Speech service backed by gTTS with in-memory BytesIO output and caching."""

from __future__ import annotations

import hashlib
import io
from typing import Any, Callable, Optional

from gtts import gTTS

from src.config import LANGUAGE_OPTIONS


class TTSError(Exception):
    """Raised when speech synthesis fails."""


def _make_cache_key(text: str, language: str) -> str:
    digest = hashlib.sha256(f"{language}::{text}".encode("utf-8")).hexdigest()[:20]
    return f"tts_{language}_{digest}"


def synthesize_speech(
    text: str,
    language: str = "zh-TW",
    cache: Optional[dict[str, bytes]] = None,
    tts_factory: Optional[Callable[..., Any]] = None,
) -> bytes:
    """Synthesize text into MP3 bytes in memory, reusing cached bytes when available."""
    cleaned = text.strip()
    if not cleaned:
        raise TTSError("無可朗讀的題目文字。")

    cache_key = _make_cache_key(cleaned, language)
    if cache is not None and cache_key in cache:
        return cache[cache_key]

    lang_cfg = LANGUAGE_OPTIONS.get(language, LANGUAGE_OPTIONS["zh-TW"])  # type: ignore[arg-type]
    gtts_lang = lang_cfg["gtts_lang"]

    factory = tts_factory or gTTS
    buffer = io.BytesIO()
    try:
        tts = factory(text=cleaned, lang=gtts_lang, slow=False)
        tts.write_to_fp(buffer)
    except Exception as exc:
        raise TTSError(
            f"語音合成暫時無法連線（gTTS）：{exc}。您仍可直接閱讀題目文字作答。"
        ) from exc

    audio_bytes = buffer.getvalue()
    if not audio_bytes:
        raise TTSError("語音合成回傳空白音訊。")

    if cache is not None:
        cache[cache_key] = audio_bytes
    return audio_bytes
