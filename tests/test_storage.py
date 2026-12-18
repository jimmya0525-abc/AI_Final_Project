"""Offline unit tests for SQLite HistoryStorage CRUD operations."""

from __future__ import annotations

from pathlib import Path

from src.models.schemas import (
    HistoryRecord,
    InterviewResult,
    ResumeReport,
    RewriteSuggestion,
    TurnRecord,
)
from src.services.storage import HistoryStorage


def _sample_record(role: str = "Python 後端工程師", score: int = 82) -> HistoryRecord:
    return HistoryRecord(
        language="zh-TW",
        persona="strict",
        target_role_summary=role,
        jd_text="熟悉 Python 與 SQL",
        resume_filename="resume.pdf",
        match_score=score,
        resume_report=ResumeReport(
            target_role_summary=role,
            match_score=score,
            strengths=["具後端專案經驗"],
            missing_keywords=["Docker", "CI/CD"],
            weaknesses_and_gaps=["成果缺少量化數字"],
            rewrite_suggestions=[
                RewriteSuggestion(
                    original_issue="負責開發後端 API",
                    suggestion="說明併發量、延遲優化幅度與使用的框架",
                )
            ],
        ),
        turns=[
            TurnRecord(
                question_id=1,
                category="履歷深挖",
                question_text="請說明你如何優化 API？",
                main_answer="我加了快取並優化索引",
                main_input_mode="text",
            )
        ],
        interview_result=InterviewResult(
            overall_score=85,
            avg_star_s=80.0,
            avg_star_t=82.0,
            avg_star_a=88.0,
            avg_star_r=84.0,
            avg_tone_score=86.0,
            avg_logic_score=85.0,
            executive_summary="回答具結構性",
        ),
    )


def test_storage_crud_in_memory() -> None:
    storage = HistoryStorage(":memory:")
    try:
        id1 = storage.save_record(_sample_record("後端工程師", 78))
        id2 = storage.save_record(_sample_record("AI 應用工程師", 90))

        listed = storage.list_records()
        assert len(listed) == 2
        assert listed[0]["id"] == id2  # newest first
        assert listed[0]["overall_interview_score"] == 85

        fetched = storage.get_record(id1)
        assert fetched is not None
        assert fetched.target_role_summary == "後端工程師"
        assert fetched.resume_report.missing_keywords == ["Docker", "CI/CD"]
        assert len(fetched.turns) == 1
        assert fetched.interview_result is not None
        assert fetched.interview_result.overall_score == 85

        # Update existing record
        fetched.target_role_summary = "資深後端工程師"
        updated_id = storage.save_record(fetched)
        assert updated_id == id1
        refetched = storage.get_record(id1)
        assert refetched is not None
        assert refetched.target_role_summary == "資深後端工程師"

        # Delete
        assert storage.delete_record(id1) is True
        assert storage.get_record(id1) is None
        assert storage.delete_record(999999) is False
    finally:
        storage.close()


def test_storage_file_path_creation(tmp_path: Path) -> None:
    db_file = tmp_path / "nested" / "history.db"
    storage = HistoryStorage(str(db_file))
    saved_id = storage.save_record(_sample_record("資料工程師", 88))
    assert db_file.exists()
    loaded = storage.get_record(saved_id)
    assert loaded is not None
    assert loaded.match_score == 88
