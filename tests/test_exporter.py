"""Offline unit tests for Markdown & Traditional-Chinese PDF report export."""

from __future__ import annotations

import io

from pypdf import PdfReader

from src.models.schemas import (
    HistoryRecord,
    InterviewResult,
    QuestionReview,
    ResumeReport,
    RewriteSuggestion,
    SpeechMetrics,
    StarScore,
    TurnRecord,
)
from src.services.exporter import (
    export_full_report_markdown,
    export_full_report_pdf,
    export_resume_markdown,
)


def _build_full_record() -> HistoryRecord:
    report = ResumeReport(
        target_role_summary="AI 後端工程師",
        match_score=84,
        strengths=["具備 Python & FastAPI 實務經驗", "熟悉 R&D 跨部門協作"],
        missing_keywords=["Kubernetes", "Redis"],
        weaknesses_and_gaps=["專案描述提到效能提升 20%，但未交代策略"],
        rewrite_suggestions=[
            RewriteSuggestion(
                original_issue="使用 C++ / Python 開發系統 <高效能>",
                suggestion="補充實際 QPS、延遲降低百分比與架構設計細節",
            )
        ],
    )
    turn = TurnRecord(
        question_id=1,
        category="履歷深挖",
        question_text="你提到提升了 20% 效率，具體是用了什麼策略？",
        main_answer="我們分析瓶頸後導入非同步佇列並建立複合索引。",
        main_input_mode="audio",
        main_audio_seconds=22.5,
        followup_question="導入複合索引後對寫入效能有什麼權衡？",
        followup_answer="我們監控寫入延遲增加不到 3ms，整體利大於弊。",
        followup_input_mode="audio",
        followup_audio_seconds=14.0,
    )
    review = QuestionReview(
        question_id=1,
        question_text=turn.question_text,
        star=StarScore(
            situation=85,
            task=80,
            action=90,
            result=88,
            overall=86,
            situation_comment="背景明確",
            task_comment="目標具體",
            action_comment="技術手段清楚",
            result_comment="數據具說服力",
        ),
        tone_score=88,
        logic_score=90,
        tone_and_logic_feedback="回答條理分明，能正面回應系統權衡。",
        blind_spots=["可再說明監控指標工具"],
        improved_star_example="在高峰期 API 延遲達 500ms 的情境下，我負責將 P95 壓低 20% 以上...",
        speech_metrics=SpeechMetrics(
            rate_value=210.0,
            rate_unit="字/分鐘 (CPM)",
            rate_status="適中",
            total_units=128,
            total_audio_seconds=36.5,
            filler_count=1,
            input_mode_summary="audio",
        ),
    )
    result = InterviewResult(
        overall_score=87,
        avg_star_s=85.0,
        avg_star_t=80.0,
        avg_star_a=90.0,
        avg_star_r=88.0,
        avg_tone_score=88.0,
        avg_logic_score=90.0,
        executive_summary="候選人整體表達具結構性與量化思維。",
        top_strengths=["能主動交代技術取捨"],
        key_improvements=["可加強監控與復盤細節"],
        question_reviews=[review],
        overall_speech_metrics=review.speech_metrics,
    )
    return HistoryRecord(
        id=1,
        created_at="2026-12-10 22:50:00",
        language="zh-TW",
        persona="strict",
        target_role_summary="AI 後端工程師",
        jd_text="Python / FastAPI / Redis",
        resume_filename="my_resume.pdf",
        match_score=84,
        overall_interview_score=87,
        resume_report=report,
        turns=[turn],
        interview_result=result,
    )


def test_markdown_exports_complete_sections() -> None:
    record = _build_full_record()
    resume_md = export_resume_markdown(record.resume_report, record.resume_filename)
    assert "AI 後端工程師" in resume_md
    assert "84 / 100" in resume_md
    assert "`Kubernetes`" in resume_md

    full_md = export_full_report_markdown(record)
    assert "實戰模擬面試綜合檢討報告" in full_md
    assert "87 / 100" in full_md
    assert "210.0 字/分鐘 (CPM)" in full_md
    assert "STAR 優化參考範例" in full_md


def test_pdf_export_valid_with_traditional_chinese_and_special_xml_chars() -> None:
    record = _build_full_record()
    pdf_bytes = export_full_report_pdf(record)
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 5000  # Embedded CJK TrueType subset should be non-trivial

    # Verify PDF is readable by pypdf and retains Chinese characters
    reader = PdfReader(io.BytesIO(pdf_bytes))
    assert len(reader.pages) >= 1
    extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "AI" in extracted
    assert "履歷健檢" in extracted or "面試" in extracted
