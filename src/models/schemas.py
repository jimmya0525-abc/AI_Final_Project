"""Pydantic v2 schemas for structured LLM outputs, interview records, and history."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


class RewriteSuggestion(BaseModel):
    """Concrete resume improvement recommendation."""

    original_issue: str = Field(description="履歷原句或段落的問題描述")
    suggestion: str = Field(description="具體改寫方向與建議範例")


class ResumeReport(BaseModel):
    """Stage 1 structured output: JD vs. Resume analysis."""

    target_role_summary: str = Field(
        default="目標職缺",
        description="精簡職稱摘要（例如：後端工程師 / AI 實習生）",
    )
    match_score: int = Field(ge=0, le=100, description="JD 與履歷整體契合度分數 (0-100)")
    strengths: list[str] = Field(default_factory=list, description="履歷符合 JD 的亮點")
    missing_keywords: list[str] = Field(
        default_factory=list, description="JD 要求但履歷缺失的關鍵字"
    )
    weaknesses_and_gaps: list[str] = Field(
        default_factory=list,
        description="履歷破綻、無數據支撐宣稱或邏輯斷層（用於階段二出題）",
    )
    rewrite_suggestions: list[RewriteSuggestion] = Field(
        default_factory=list, description="具體段落修改建議"
    )

    @field_validator("match_score", mode="before")
    @classmethod
    def _clamp_score(cls, v: object) -> int:
        try:
            score = int(round(float(v)))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            score = 0
        return max(0, min(100, score))


class InterviewQuestion(BaseModel):
    """A single tailored interview question."""

    id: int = Field(ge=1, le=20)
    category: str = Field(description="題目類型，如 履歷深挖 / 技術實作 / 行為面試")
    question_text: str = Field(description="面試官提問內容")
    target_weakness: str = Field(default="", description="此題鎖定的履歷弱點或 JD 要求")
    expected_points: list[str] = Field(
        default_factory=list, description="面試官期待聽到的關鍵回答要點"
    )


class QuestionBank(BaseModel):
    """Container for the 5 tailored interview questions."""

    questions: list[InterviewQuestion] = Field(default_factory=list)


class FollowUpDecision(BaseModel):
    """LLM decision on whether a single follow-up question is required."""

    needs_followup: bool = Field(description="是否需要針對回答漏洞進行追問")
    reason: str = Field(default="", description="判定原因（精簡）")
    followup_question: str = Field(
        default="", description="若 needs_followup 為 true，則提供 1 句具體追問"
    )


class TurnRecord(BaseModel):
    """Captured Q&A record for a single main question (plus optional 1 follow-up)."""

    question_id: int
    category: str = ""
    question_text: str
    target_weakness: str = ""
    expected_points: list[str] = Field(default_factory=list)
    main_answer: str = ""
    main_input_mode: Literal["audio", "text"] = "audio"
    main_audio_seconds: float = 0.0
    followup_question: Optional[str] = None
    followup_reason: Optional[str] = None
    followup_answer: Optional[str] = None
    followup_input_mode: Optional[Literal["audio", "text"]] = None
    followup_audio_seconds: float = 0.0
    followup_skipped: bool = False

    @property
    def combined_answer(self) -> str:
        """Combine main answer and follow-up answer for STAR evaluation."""
        parts = [self.main_answer.strip()]
        if self.followup_question and self.followup_answer and self.followup_answer.strip():
            parts.append(f"[追問: {self.followup_question.strip()}]\n{self.followup_answer.strip()}")
        return "\n\n".join(p for p in parts if p)

    @property
    def total_audio_seconds(self) -> float:
        """Total audio duration across audio-mode responses in this turn."""
        total = 0.0
        if self.main_input_mode == "audio" and self.main_audio_seconds > 0:
            total += self.main_audio_seconds
        if (
            self.followup_input_mode == "audio"
            and self.followup_audio_seconds > 0
            and self.followup_answer
        ):
            total += self.followup_audio_seconds
        return total

    @property
    def audio_transcript_text(self) -> str:
        """Only transcript text spoken via audio mode (used for accurate speech rate)."""
        parts: list[str] = []
        if self.main_input_mode == "audio" and self.main_answer.strip():
            parts.append(self.main_answer.strip())
        if (
            self.followup_input_mode == "audio"
            and self.followup_answer
            and self.followup_answer.strip()
        ):
            parts.append(self.followup_answer.strip())
        return " ".join(parts)


class SpeechMetrics(BaseModel):
    """Quantified speaking speed & basic verbal delivery metrics."""

    rate_value: Optional[float] = None
    rate_unit: str = "N/A"
    rate_status: str = "N/A（文字備援模式）"
    total_units: int = 0
    total_audio_seconds: float = 0.0
    filler_count: int = 0
    input_mode_summary: Literal["audio", "text", "mixed"] = "text"


class StarScore(BaseModel):
    """Unified 0-100 STAR rubric scores and concise breakdown comments."""

    situation: int = Field(ge=0, le=100)
    task: int = Field(ge=0, le=100)
    action: int = Field(ge=0, le=100)
    result: int = Field(ge=0, le=100)
    overall: int = Field(ge=0, le=100)
    situation_comment: str = ""
    task_comment: str = ""
    action_comment: str = ""
    result_comment: str = ""

    @field_validator("situation", "task", "action", "result", "overall", mode="before")
    @classmethod
    def _clamp_star_score(cls, v: object) -> int:
        try:
            score = int(round(float(v)))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            score = 0
        return max(0, min(100, score))


class QuestionReview(BaseModel):
    """Per-question STAR, tone/logic analysis, and improved answer example."""

    question_id: int
    question_text: str = ""
    star: StarScore
    tone_score: int = Field(ge=0, le=100)
    logic_score: int = Field(ge=0, le=100)
    tone_and_logic_feedback: str = ""
    blind_spots: list[str] = Field(default_factory=list)
    improved_star_example: str = ""
    speech_metrics: Optional[SpeechMetrics] = None

    @field_validator("tone_score", "logic_score", mode="before")
    @classmethod
    def _clamp_sub_score(cls, v: object) -> int:
        try:
            score = int(round(float(v)))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            score = 0
        return max(0, min(100, score))


class EvaluationPayload(BaseModel):
    """Raw JSON schema returned by the Stage 3 batched evaluation LLM call."""

    executive_summary: str
    top_strengths: list[str] = Field(default_factory=list)
    key_improvements: list[str] = Field(default_factory=list)
    question_reviews: list[QuestionReview] = Field(default_factory=list)


class InterviewResult(BaseModel):
    """Complete Stage 3 evaluation dashboard data."""

    overall_score: int = Field(ge=0, le=100)
    avg_star_s: float = 0.0
    avg_star_t: float = 0.0
    avg_star_a: float = 0.0
    avg_star_r: float = 0.0
    avg_tone_score: float = 0.0
    avg_logic_score: float = 0.0
    executive_summary: str = ""
    top_strengths: list[str] = Field(default_factory=list)
    key_improvements: list[str] = Field(default_factory=list)
    question_reviews: list[QuestionReview] = Field(default_factory=list)
    overall_speech_metrics: Optional[SpeechMetrics] = None


class TokenUsage(BaseModel):
    """Session-level LLM token counter for quota awareness."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    api_calls: int = 0

    def add(self, prompt: int, completion: int) -> None:
        self.prompt_tokens += max(0, prompt)
        self.completion_tokens += max(0, completion)
        self.total_tokens += max(0, prompt) + max(0, completion)
        self.api_calls += 1


class HistoryRecord(BaseModel):
    """Persisted local SQLite history record for resume check + mock interview."""

    id: Optional[int] = None
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc)
        .astimezone()
        .strftime("%Y-%m-%d %H:%M:%S")
    )
    language: str = "zh-TW"
    persona: str = "strict"
    target_role_summary: str = ""
    jd_text: str = ""
    resume_filename: str = ""
    match_score: int = 0
    overall_interview_score: Optional[int] = None
    resume_report: ResumeReport
    turns: list[TurnRecord] = Field(default_factory=list)
    interview_result: Optional[InterviewResult] = None
