"""Offline mocked unit tests for LLMService, STTService, and TTS caching."""

from __future__ import annotations

import io
import wave
from types import SimpleNamespace

import pytest

from src.models.schemas import FollowUpDecision, TokenUsage
from src.services.llm_service import LLMService
from src.services.stt_service import STTError, STTService, get_audio_duration_seconds
from src.services.tts_service import synthesize_speech


def _make_wav_bytes(seconds: float = 2.0, sample_rate: int = 8000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * int(seconds * sample_rate))
    return buf.getvalue()


def test_tts_caching_avoids_duplicate_synthesis() -> None:
    calls = 0

    class FakeTTS:
        def __init__(self, text: str, lang: str, slow: bool = False) -> None:
            nonlocal calls
            calls += 1
            self.payload = f"{lang}:{text}".encode("utf-8")

        def write_to_fp(self, fp: io.BytesIO) -> None:
            fp.write(self.payload)

    cache: dict[str, bytes] = {}
    first = synthesize_speech("你好，請自我介紹", language="zh-TW", cache=cache, tts_factory=FakeTTS)
    second = synthesize_speech("你好，請自我介紹", language="zh-TW", cache=cache, tts_factory=FakeTTS)
    assert first == second
    assert calls == 1


def test_stt_duration_short_guard_and_caching() -> None:
    short_wav = _make_wav_bytes(seconds=0.4)
    assert get_audio_duration_seconds(short_wav) == 0.4

    stt = STTService(api_key="test-key", client=SimpleNamespace())
    with pytest.raises(STTError, match="過短"):
        stt.transcribe(short_wav, language="zh-TW")

    # Valid audio + cache hit test
    valid_wav = _make_wav_bytes(seconds=2.5)
    api_calls = 0

    class FakeTranscriptions:
        def create(self, **_kwargs):
            nonlocal api_calls
            api_calls += 1
            return SimpleNamespace(text="我使用快取降低延遲", duration=2.5)

    fake_client = SimpleNamespace(audio=SimpleNamespace(transcriptions=FakeTranscriptions()))
    stt_ok = STTService(api_key="test-key", client=fake_client)
    cache = {}
    r1 = stt_ok.transcribe(valid_wav, language="zh-TW", cache=cache)
    r2 = stt_ok.transcribe(valid_wav, language="zh-TW", cache=cache)
    assert r1.text == "我使用快取降低延遲"
    assert r1.duration_seconds == 2.5
    assert r2 == r1
    assert api_calls == 1


def test_llm_structured_auto_repair_and_token_tracking() -> None:
    responses = [
        # First response intentionally malformed JSON
        SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="{bad json"))],
            usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20),
        ),
        # Second response is repaired valid JSON wrapped in markdown fences
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content='```json\n{"needs_followup": true, "reason": "缺細節", "followup_question": "具體策略為何？"}\n```'
                    )
                )
            ],
            usage=SimpleNamespace(prompt_tokens=80, completion_tokens=30),
        ),
    ]
    call_idx = 0

    class FakeCompletions:
        def create(self, **_kwargs):
            nonlocal call_idx
            res = responses[call_idx]
            call_idx += 1
            return res

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    tracker = TokenUsage()
    llm = LLMService(api_key="test-key", model="test-model", client=fake_client, usage_tracker=tracker)

    decision = llm.generate_structured("sys", "usr", FollowUpDecision)
    assert decision.needs_followup is True
    assert decision.followup_question == "具體策略為何？"
    assert tracker.api_calls == 2
    assert tracker.prompt_tokens == 180
    assert tracker.completion_tokens == 50
    assert tracker.total_tokens == 230
