"""Interview flow state machine enforcing 5 main questions + max 1 follow-up per question."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Literal, Optional

from src.config import MAX_FOLLOWUPS_PER_QUESTION
from src.models.schemas import (
    EvaluationPayload,
    FollowUpDecision,
    InterviewQuestion,
    InterviewResult,
    QuestionReview,
    StarScore,
    TurnRecord,
)
from src.services.analytics import (
    compute_overall_speech_metrics,
    compute_turn_speech_metrics,
)

PhaseType = Literal["awaiting_main", "awaiting_followup", "completed"]
FollowUpDecider = Callable[[InterviewQuestion, str], FollowUpDecision]


@dataclass(frozen=True)
class TurnTransition:
    """Outcome after a candidate action inside the interview engine."""

    phase: PhaseType
    triggered_followup: bool = False
    followup_question: str = ""
    followup_reason: str = ""
    completed_interview: bool = False


class InterviewEngine:
    """Deterministic state machine for Stage 2 live mock interview."""

    def __init__(
        self,
        questions: list[InterviewQuestion],
        max_followups_per_question: int = MAX_FOLLOWUPS_PER_QUESTION,
    ) -> None:
        if not questions:
            raise ValueError("InterviewEngine requires at least one question.")
        self.questions: list[InterviewQuestion] = list(questions)
        self.max_followups_per_question: int = max(0, max_followups_per_question)
        self.current_index: int = 0
        self.phase: PhaseType = "awaiting_main"
        self.followup_count_for_current: int = 0
        self._active_turn: Optional[TurnRecord] = None
        self.completed_turns: list[TurnRecord] = []

    @property
    def total_questions(self) -> int:
        return len(self.questions)

    @property
    def is_completed(self) -> bool:
        return self.phase == "completed"

    @property
    def current_question(self) -> Optional[InterviewQuestion]:
        if self.is_completed or self.current_index >= len(self.questions):
            return None
        return self.questions[self.current_index]

    @property
    def active_followup_question(self) -> Optional[str]:
        if self.phase != "awaiting_followup" or self._active_turn is None:
            return None
        return self._active_turn.followup_question

    @property
    def active_followup_reason(self) -> Optional[str]:
        if self.phase != "awaiting_followup" or self._active_turn is None:
            return None
        return self._active_turn.followup_reason

    @property
    def current_prompt_text(self) -> str:
        """Return the exact prompt the interviewer should currently speak."""
        if self.phase == "awaiting_followup" and self.active_followup_question:
            return self.active_followup_question
        question = self.current_question
        return question.question_text if question is not None else ""

    def _finalize_turn_and_advance(self, turn: TurnRecord) -> TurnTransition:
        self.completed_turns.append(turn)
        self._active_turn = None
        self.followup_count_for_current = 0
        self.current_index += 1

        if self.current_index >= len(self.questions):
            self.phase = "completed"
            return TurnTransition(phase="completed", completed_interview=True)

        self.phase = "awaiting_main"
        return TurnTransition(phase="awaiting_main", completed_interview=False)

    def submit_main_answer(
        self,
        answer: str,
        input_mode: Literal["audio", "text"] = "audio",
        audio_seconds: float = 0.0,
        followup_decider: Optional[FollowUpDecider] = None,
    ) -> TurnTransition:
        """Record the candidate's main answer and decide whether to ask 1 follow-up."""
        if self.phase != "awaiting_main":
            raise RuntimeError(
                f"Cannot submit main answer while in phase '{self.phase}'."
            )
        question = self.current_question
        if question is None:
            raise RuntimeError("No active question remaining.")

        cleaned_answer = answer.strip()
        turn = TurnRecord(
            question_id=question.id,
            category=question.category,
            question_text=question.question_text,
            target_weakness=question.target_weakness,
            expected_points=list(question.expected_points),
            main_answer=cleaned_answer,
            main_input_mode=input_mode,
            main_audio_seconds=max(0.0, float(audio_seconds))
            if input_mode == "audio"
            else 0.0,
        )

        # Enforce strict maximum follow-up cap (default = 1)
        can_followup = (
            self.followup_count_for_current < self.max_followups_per_question
            and followup_decider is not None
            and bool(cleaned_answer)
        )
        if can_followup:
            decision = followup_decider(question, cleaned_answer)
            followup_q = (decision.followup_question or "").strip()
            if decision.needs_followup and followup_q:
                turn.followup_question = followup_q
                turn.followup_reason = (decision.reason or "").strip()
                self._active_turn = turn
                self.followup_count_for_current += 1
                self.phase = "awaiting_followup"
                return TurnTransition(
                    phase="awaiting_followup",
                    triggered_followup=True,
                    followup_question=followup_q,
                    followup_reason=turn.followup_reason,
                    completed_interview=False,
                )

        return self._finalize_turn_and_advance(turn)

    def submit_followup_answer(
        self,
        answer: str,
        input_mode: Literal["audio", "text"] = "audio",
        audio_seconds: float = 0.0,
    ) -> TurnTransition:
        """Record the candidate's follow-up answer and immediately advance (never asks a 2nd follow-up)."""
        if self.phase != "awaiting_followup" or self._active_turn is None:
            raise RuntimeError(
                f"Cannot submit follow-up answer while in phase '{self.phase}'."
            )

        turn = self._active_turn
        turn.followup_answer = answer.strip()
        turn.followup_input_mode = input_mode
        turn.followup_audio_seconds = (
            max(0.0, float(audio_seconds)) if input_mode == "audio" else 0.0
        )
        turn.followup_skipped = False
        return self._finalize_turn_and_advance(turn)

    def skip_followup(self) -> TurnTransition:
        """Escape hatch: skip pending follow-up and advance to next main question."""
        if self.phase != "awaiting_followup" or self._active_turn is None:
            raise RuntimeError(
                f"Cannot skip follow-up while in phase '{self.phase}'."
            )

        turn = self._active_turn
        turn.followup_skipped = True
        return self._finalize_turn_and_advance(turn)

    def skip_current_question(self) -> TurnTransition:
        """Escape hatch: skip current question (or pending follow-up) immediately."""
        if self.is_completed:
            return TurnTransition(phase="completed", completed_interview=True)
        if self.phase == "awaiting_followup":
            return self.skip_followup()

        question = self.current_question
        assert question is not None
        skipped_turn = TurnRecord(
            question_id=question.id,
            category=question.category,
            question_text=question.question_text,
            target_weakness=question.target_weakness,
            expected_points=list(question.expected_points),
            main_answer="",
            main_input_mode="text",
            main_audio_seconds=0.0,
        )
        return self._finalize_turn_and_advance(skipped_turn)


def build_interview_result(
    payload: EvaluationPayload,
    turns: list[TurnRecord],
    language: str = "zh-TW",
) -> InterviewResult:
    """Combine LLM STAR evaluation with deterministic speech metrics and aggregate averages."""
    reviews_by_id = {r.question_id: r for r in payload.question_reviews}
    aligned_reviews: list[QuestionReview] = []

    for turn in turns:
        speech = compute_turn_speech_metrics(turn, language=language)
        review = reviews_by_id.get(turn.question_id)
        if review is None:
            review = QuestionReview(
                question_id=turn.question_id,
                question_text=turn.question_text,
                star=StarScore(situation=0, task=0, action=0, result=0, overall=0),
                tone_score=0,
                logic_score=0,
                tone_and_logic_feedback="此題未作答或未產生評分。",
                blind_spots=["未提供回答內容"],
                improved_star_example="",
                speech_metrics=speech,
            )
        else:
            review = review.model_copy(
                update={
                    "question_text": turn.question_text,
                    "speech_metrics": speech,
                }
            )
        aligned_reviews.append(review)

    count = max(1, len(aligned_reviews))
    avg_s = round(sum(r.star.situation for r in aligned_reviews) / count, 1)
    avg_t = round(sum(r.star.task for r in aligned_reviews) / count, 1)
    avg_a = round(sum(r.star.action for r in aligned_reviews) / count, 1)
    avg_r = round(sum(r.star.result for r in aligned_reviews) / count, 1)
    avg_tone = round(sum(r.tone_score for r in aligned_reviews) / count, 1)
    avg_logic = round(sum(r.logic_score for r in aligned_reviews) / count, 1)

    # Weighted overall score: 65% STAR + 20% Logic + 15% Tone
    star_avg = sum(r.star.overall for r in aligned_reviews) / count
    overall_score = int(round(star_avg * 0.65 + avg_logic * 0.20 + avg_tone * 0.15))
    overall_score = max(0, min(100, overall_score))

    overall_speech = compute_overall_speech_metrics(turns, language=language)

    return InterviewResult(
        overall_score=overall_score,
        avg_star_s=avg_s,
        avg_star_t=avg_t,
        avg_star_a=avg_a,
        avg_star_r=avg_r,
        avg_tone_score=avg_tone,
        avg_logic_score=avg_logic,
        executive_summary=payload.executive_summary,
        top_strengths=payload.top_strengths,
        key_improvements=payload.key_improvements,
        question_reviews=aligned_reviews,
        overall_speech_metrics=overall_speech,
    )
