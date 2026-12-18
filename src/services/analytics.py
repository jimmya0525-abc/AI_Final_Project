"""Speaking rate (CPM / WPM) and verbal delivery analytics."""

from __future__ import annotations

import re
from typing import Iterable

from src.models.schemas import SpeechMetrics, TurnRecord

# Chinese filler words / phrases
_ZH_FILLERS: tuple[str, ...] = (
    "就是說",
    "其實就是",
    "應該說",
    "然後",
    "那個",
    "嗯",
    "呃",
    "啊",
)

# English filler words / phrases
_EN_FILLERS: tuple[str, ...] = (
    "you know",
    "sort of",
    "kind of",
    "basically",
    "actually",
    "like",
    "um",
    "uh",
)

# Comfort ranges specified in AGENTS.md
ZH_CPM_MIN = 180.0
ZH_CPM_MAX = 260.0
EN_WPM_MIN = 120.0
EN_WPM_MAX = 160.0


def count_speech_units(text: str, language: str = "zh-TW") -> int:
    """Count spoken units: CJK chars + alnum tokens for zh-TW; words for English."""
    cleaned = text.strip()
    if not cleaned:
        return 0

    if language == "en":
        return len(re.findall(r"[A-Za-z0-9]+(?:'[A-Za-z]+)?", cleaned))

    # Traditional Chinese mode naturally allows embedded English technical terms
    tokens = re.findall(r"[\u4e00-\u9fff]|[A-Za-z0-9]+", cleaned)
    return len(tokens)


def count_filler_words(text: str, language: str = "zh-TW") -> int:
    """Estimate filler word occurrences in the transcript."""
    cleaned = text.strip()
    if not cleaned:
        return 0

    if language == "en":
        lowered = cleaned.lower()
        total = 0
        for filler in _EN_FILLERS:
            total += len(re.findall(rf"\b{re.escape(filler)}\b", lowered))
        return total

    total = 0
    remaining = cleaned
    for filler in _ZH_FILLERS:
        matches = re.findall(re.escape(filler), remaining)
        total += len(matches)
        # Mask matched longer fillers so substrings are not double-counted
        remaining = remaining.replace(filler, " ")
    return total


def _classify_rate(rate: float, language: str) -> str:
    if language == "en":
        if rate < EN_WPM_MIN:
            return "Slow"
        if rate > EN_WPM_MAX:
            return "Fast"
        return "Optimal"

    if rate < ZH_CPM_MIN:
        return "偏慢"
    if rate > ZH_CPM_MAX:
        return "偏快"
    return "適中"


def compute_speech_metrics(
    text: str,
    audio_seconds: float,
    input_mode: str = "audio",
    language: str = "zh-TW",
) -> SpeechMetrics:
    """Calculate speaking rate (CPM/WPM) with strict guardrails for text mode or zero duration."""
    units = count_speech_units(text, language=language)
    fillers = count_filler_words(text, language=language)

    if input_mode == "text" or audio_seconds <= 0.0:
        status = "N/A (Text Fallback)" if language == "en" else "N/A（文字備援模式）"
        return SpeechMetrics(
            rate_value=None,
            rate_unit="N/A",
            rate_status=status,
            total_units=units,
            total_audio_seconds=0.0,
            filler_count=fillers,
            input_mode_summary="text",
        )

    rate = round(units / (audio_seconds / 60.0), 1)
    unit_label = "words/min (WPM)" if language == "en" else "字/分鐘 (CPM)"
    status = _classify_rate(rate, language=language)

    return SpeechMetrics(
        rate_value=rate,
        rate_unit=unit_label,
        rate_status=status,
        total_units=units,
        total_audio_seconds=round(audio_seconds, 2),
        filler_count=fillers,
        input_mode_summary="audio",
    )


def compute_turn_speech_metrics(
    turn: TurnRecord, language: str = "zh-TW"
) -> SpeechMetrics:
    """Compute speech metrics for a single TurnRecord (excluding text-fallback segments)."""
    audio_seconds = turn.total_audio_seconds
    audio_text = turn.audio_transcript_text

    has_text = turn.main_input_mode == "text" or (
        turn.followup_input_mode == "text" and bool(turn.followup_answer)
    )
    has_audio = audio_seconds > 0.0 and bool(audio_text.strip())

    if not has_audio:
        return compute_speech_metrics(
            text=turn.combined_answer,
            audio_seconds=0.0,
            input_mode="text",
            language=language,
        )

    metrics = compute_speech_metrics(
        text=audio_text,
        audio_seconds=audio_seconds,
        input_mode="audio",
        language=language,
    )
    if has_text:
        metrics.input_mode_summary = "mixed"
    return metrics


def compute_overall_speech_metrics(
    turns: Iterable[TurnRecord], language: str = "zh-TW"
) -> SpeechMetrics:
    """Aggregate speaking metrics across all audio-mode turns in an interview."""
    turn_list = list(turns)
    total_audio_seconds = sum(t.total_audio_seconds for t in turn_list)
    audio_texts = [t.audio_transcript_text for t in turn_list if t.audio_transcript_text]
    combined_audio_text = " ".join(audio_texts)

    has_any_text = any(
        t.main_input_mode == "text"
        or (t.followup_input_mode == "text" and bool(t.followup_answer))
        for t in turn_list
    )

    if total_audio_seconds <= 0.0 or not combined_audio_text.strip():
        all_text = " ".join(t.combined_answer for t in turn_list)
        return compute_speech_metrics(
            text=all_text,
            audio_seconds=0.0,
            input_mode="text",
            language=language,
        )

    metrics = compute_speech_metrics(
        text=combined_audio_text,
        audio_seconds=total_audio_seconds,
        input_mode="audio",
        language=language,
    )
    if has_any_text:
        metrics.input_mode_summary = "mixed"
    return metrics
