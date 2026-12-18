"""Offline unit tests for InterviewEngine state machine and follow-up cap."""

from __future__ import annotations

from src.models.schemas import (
    EvaluationPayload,
    FollowUpDecision,
    InterviewQuestion,
    QuestionReview,
    StarScore,
)
from src.services.interview_engine import InterviewEngine, build_interview_result


def _make_five_questions() -> list[InterviewQuestion]:
    return [
        InterviewQuestion(
            id=i,
            category="履歷深挖",
            question_text=f"第 {i} 題：請說明你在專案中的具體貢獻？",
            target_weakness=f"弱點 {i}",
            expected_points=["方法論", "量化指標"],
        )
        for i in range(1, 6)
    ]


def test_five_questions_with_max_one_followup_per_question() -> None:
    engine = InterviewEngine(_make_five_questions())
    decider_calls = 0

    def always_followup(q: InterviewQuestion, ans: str) -> FollowUpDecision:
        nonlocal decider_calls
        decider_calls += 1
        return FollowUpDecision(
            needs_followup=True,
            reason="缺乏具體策略",
            followup_question=f"關於第 {q.id} 題，你具體採用了什麼策略？",
        )

    for expected_id in range(1, 6):
        assert engine.is_completed is False
        assert engine.current_question is not None
        assert engine.current_question.id == expected_id
        assert engine.phase == "awaiting_main"

        t1 = engine.submit_main_answer(
            answer="我提升了 20% 效率",
            input_mode="audio",
            audio_seconds=15.0,
            followup_decider=always_followup,
        )
        assert t1.triggered_followup is True
        assert engine.phase == "awaiting_followup"
        assert engine.followup_count_for_current == 1

        # Submitting follow-up answer MUST immediately advance (never triggers a 2nd follow-up)
        t2 = engine.submit_followup_answer(
            answer="透過建立 Redis 快取與索引優化，將查詢延遲由 400ms 降至 120ms。",
            input_mode="audio",
            audio_seconds=20.0,
        )
        if expected_id < 5:
            assert t2.completed_interview is False
            assert engine.phase == "awaiting_main"
        else:
            assert t2.completed_interview is True
            assert engine.is_completed is True

    assert decider_calls == 5
    assert len(engine.completed_turns) == 5
    assert all(t.followup_question and t.followup_answer for t in engine.completed_turns)


def test_no_followup_when_answer_is_sufficient() -> None:
    engine = InterviewEngine(_make_five_questions()[:2])

    def no_followup(_q: InterviewQuestion, _ans: str) -> FollowUpDecision:
        return FollowUpDecision(needs_followup=False, reason="回答已包含完整細節")

    t1 = engine.submit_main_answer("完整 STAR 回答", "text", 0.0, no_followup)
    assert t1.triggered_followup is False
    assert engine.phase == "awaiting_main"
    assert engine.current_question is not None
    assert engine.current_question.id == 2

    t2 = engine.submit_main_answer("完整第二題回答", "text", 0.0, no_followup)
    assert t2.completed_interview is True
    assert engine.is_completed is True


def test_skip_followup_and_skip_question_escape_hatches() -> None:
    engine = InterviewEngine(_make_five_questions()[:2])

    def ask_followup(_q: InterviewQuestion, _ans: str) -> FollowUpDecision:
        return FollowUpDecision(
            needs_followup=True, reason="缺數據", followup_question="請補充數據？"
        )

    engine.submit_main_answer("略簡短的回答", "text", 0.0, ask_followup)
    assert engine.phase == "awaiting_followup"

    # Skip follow-up on Q1
    t_skip = engine.skip_followup()
    assert t_skip.phase == "awaiting_main"
    assert engine.completed_turns[0].followup_skipped is True

    # Skip Q2 entirely
    t_end = engine.skip_current_question()
    assert t_end.completed_interview is True
    assert engine.is_completed is True
    assert engine.completed_turns[1].main_answer == ""


def test_build_interview_result_merges_star_and_speech_metrics() -> None:
    engine = InterviewEngine(_make_five_questions()[:1])
    engine.submit_main_answer("測" * 100, "audio", 30.0, None)

    payload = EvaluationPayload(
        executive_summary="整體表現穩健",
        top_strengths=["邏輯清楚"],
        key_improvements=["可補充更多量化數據"],
        question_reviews=[
            QuestionReview(
                question_id=1,
                star=StarScore(
                    situation=80,
                    task=80,
                    action=90,
                    result=70,
                    overall=80,
                    situation_comment="背景清楚",
                    task_comment="目標明確",
                    action_comment="步驟具體",
                    result_comment="缺少基線對比",
                ),
                tone_score=85,
                logic_score=80,
                tone_and_logic_feedback="語氣沉穩",
                blind_spots=["未交代失敗風險"],
                improved_star_example="範例回答...",
            )
        ],
    )
    result = build_interview_result(payload, engine.completed_turns, language="zh-TW")
    assert result.overall_score == int(round(80 * 0.65 + 80 * 0.20 + 85 * 0.15))
    assert result.overall_speech_metrics is not None
    assert result.overall_speech_metrics.rate_value == 200.0
    assert result.question_reviews[0].speech_metrics is not None
    assert result.question_reviews[0].speech_metrics.rate_status == "適中"
