"""Speech-to-Text service backed by Groq Whisper API with WAV duration extraction and caching."""

from __future__ import annotations

import hashlib
import io
import time
import wave
from dataclasses import dataclass
from typing import Any, Optional

from groq import APIConnectionError, APIStatusError, Groq, RateLimitError

from src.config import DEFAULT_STT_MODEL, LANGUAGE_OPTIONS, MIN_AUDIO_SECONDS


class STTError(Exception):
    """Raised when audio transcription fails or audio input is invalid."""


@dataclass(frozen=True)
class TranscriptResult:
    """Transcription output with measured audio duration."""

    text: str
    duration_seconds: float


def get_audio_duration_seconds(audio_bytes: bytes) -> float:
    """Read exact duration in seconds from WAV bytes using stdlib wave (returns 0.0 if non-WAV)."""
    if not audio_bytes:
        return 0.0
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wav_file:
            frame_rate = wav_file.getframerate()
            frame_count = wav_file.getnframes()
            if frame_rate <= 0:
                return 0.0
            return round(frame_count / float(frame_rate), 2)
    except (wave.Error, EOFError, OSError):
        return 0.0


class STTService:
    """Groq Whisper transcription client with rate-limit backoff and hash caching."""

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_STT_MODEL,
        client: Optional[Any] = None,
        max_retries: int = 3,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.max_retries = max_retries
        self._client = client

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self.api_key:
            raise STTError("尚未設定 GROQ_API_KEY，無法使用語音轉文字功能。")
        self._client = Groq(api_key=self.api_key)
        return self._client

    def transcribe(
        self,
        audio_bytes: bytes,
        language: str = "zh-TW",
        filename: str = "answer.wav",
        cache: Optional[dict[str, TranscriptResult]] = None,
    ) -> TranscriptResult:
        """Transcribe audio bytes via Groq Whisper API."""
        if not audio_bytes:
            raise STTError("未偵測到錄音內容，請重新錄音或改用文字備援輸入。")

        audio_hash = hashlib.sha256(audio_bytes).hexdigest()[:24]
        cache_key = f"stt_{language}_{audio_hash}"
        if cache is not None and cache_key in cache:
            return cache[cache_key]

        wav_duration = get_audio_duration_seconds(audio_bytes)
        if 0.0 < wav_duration < MIN_AUDIO_SECONDS:
            raise STTError(
                f"錄音長度過短（僅 {wav_duration:.1f} 秒，需至少 {MIN_AUDIO_SECONDS:.0f} 秒），請重新錄音或改用文字輸入。"
            )

        lang_cfg = LANGUAGE_OPTIONS.get(language, LANGUAGE_OPTIONS["zh-TW"])  # type: ignore[arg-type]
        whisper_lang = lang_cfg["whisper_lang"]

        client = self._get_client()
        last_exc: Optional[Exception] = None
        response: Any = None

        for attempt in range(self.max_retries):
            try:
                response = client.audio.transcriptions.create(
                    file=(filename, audio_bytes),
                    model=self.model,
                    language=whisper_lang,
                    response_format="verbose_json",
                    temperature=0.0,
                )
                break
            except RateLimitError as exc:
                last_exc = exc
                if attempt < self.max_retries - 1:
                    time.sleep(1.5 * (2**attempt))
                else:
                    raise STTError(
                        "Groq Whisper 目前觸發速率限制（HTTP 429），請稍候數秒再重試，或先使用文字備援模式。"
                    ) from exc
            except (APIConnectionError, APIStatusError) as exc:
                last_exc = exc
                if attempt < self.max_retries - 1:
                    time.sleep(1.0 * (2**attempt))
                else:
                    raise STTError(
                        f"語音轉錄服務連線失敗：{exc}。請重試或切換為文字輸入模式。"
                    ) from exc
            except Exception as exc:
                raise STTError(f"語音轉錄發生錯誤：{exc}") from exc

        if response is None:
            raise STTError(f"語音轉錄失敗：{last_exc}")

        text = (getattr(response, "text", None) or "").strip()
        if isinstance(response, dict):
            text = str(response.get("text", "")).strip()
            api_duration = float(response.get("duration") or 0.0)
        else:
            api_duration = float(getattr(response, "duration", 0.0) or 0.0)

        duration = wav_duration if wav_duration > 0.0 else round(api_duration, 2)
        if 0.0 < duration < MIN_AUDIO_SECONDS:
            raise STTError(
                f"錄音長度過短（僅 {duration:.1f} 秒），請重新錄音或切換至文字備援模式。"
            )
        if not text:
            raise STTError("未能辨識出有效語音內容，請確認麥克風音量後重錄，或改用文字輸入。")

        result = TranscriptResult(text=text, duration_seconds=duration)
        if cache is not None:
            cache[cache_key] = result
        return result
