"""Offline unit tests for CPM/WPM speaking speed and verbal analytics."""

from __future__ import annotations

from src.models.schemas import TurnRecord
from src.services.analytics import (
    compute_overall_speech_metrics,
    compute_speech_metrics,
    compute_turn_speech_metrics,
    count_filler_words,
    count_speech_units,
)


def test_zh_cpm_optimal_range() -> None:
    # 110 Chinese chars in 30 seconds => 220 CPM (optimal 180-260)
    text = "測" * 110
    metrics = compute_speech_metrics(
        text=text, audio_seconds=30.0, input_mode="audio", language="zh-TW"
    )
    assert metrics.rate_value == 220.0
    assert metrics.rate_unit == "字/分鐘 (CPM)"
    assert metrics.rate_status == "適中"
    assert metrics.input_mode_summary == "audio"


def test_zh_mixed_with_english_terms() -> None:
    text = "我使用 Python 和 FastAPI 優化了 SQL 查詢"
    # 我 使 用 (3) + Python (1) + 和 (1) + FastAPI (1) + 優 化 了 (3) + SQL (1) + 查 詢 (2) = 12
    assert count_speech_units(text, language="zh-TW") == 12


def test_en_wpm_classification() -> None:
    words_70 = " ".join(["word"] * 70)
    # 70 words in 30 seconds => 140 WPM (optimal 120-160)
    optimal = compute_speech_metrics(
        text=words_70, audio_seconds=30.0, input_mode="audio", language="en"
    )
    assert optimal.rate_value == 140.0
    assert optimal.rate_unit == "words/min (WPM)"
    assert optimal.rate_status == "Optimal"

    # 100 words in 30 seconds => 200 WPM (Fast)
    fast = compute_speech_metrics(
        text=" ".join(["word"] * 100),
        audio_seconds=30.0,
        input_mode="audio",
        language="en",
    )
    assert fast.rate_status == "Fast"


def test_text_mode_and_zero_duration_guardrail() -> None:
    text_mode = compute_speech_metrics(
        text="這是文字備援回答內容",
        audio_seconds=25.0,
        input_mode="text",
        language="zh-TW",
    )
    assert text_mode.rate_value is None
    assert "文字備援" in text_mode.rate_status

    zero_sec = compute_speech_metrics(
        text="Zero duration test",
        audio_seconds=0.0,
        input_mode="audio",
        language="en",
    )
    assert zero_sec.rate_value is None
    assert "Text Fallback" in zero_sec.rate_status


def test_filler_word_detection() -> None:
    assert count_filler_words("嗯，然後我覺得就是說那個架構很好", language="zh-TW") == 4
    assert count_filler_words("Um, I basically think, like, you know it works", language="en") == 4


def test_turn_and_overall_mixed_metrics() -> None:
    turns = [
        TurnRecord(
            question_id=1,
            question_text="Q1",
            main_answer="測" * 100,
            main_input_mode="audio",
            main_audio_seconds=30.0,
            followup_question="FQ1",
            followup_answer="這是文字補充",
            followup_input_mode="text",
            followup_audio_seconds=0.0,
        ),
        TurnRecord(
            question_id=2,
            question_text="Q2",
            main_answer="全部用文字回答",
            main_input_mode="text",
            main_audio_seconds=0.0,
        ),
    ]
    t1_metrics = compute_turn_speech_metrics(turns[0], language="zh-TW")
    assert t1_metrics.rate_value == 200.0
    assert t1_metrics.input_mode_summary == "mixed"

    t2_metrics = compute_turn_speech_metrics(turns[1], language="zh-TW")
    assert t2_metrics.rate_value is None

    overall = compute_overall_speech_metrics(turns, language="zh-TW")
    assert overall.rate_value == 200.0
    assert overall.input_mode_summary == "mixed"
