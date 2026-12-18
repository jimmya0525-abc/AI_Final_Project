"""Local SQLite persistence for resume checks and mock interview history."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Optional

from src.models.schemas import HistoryRecord, InterviewResult, ResumeReport, TurnRecord


class HistoryStorage:
    """SQLite CRUD wrapper for interview session history."""

    def __init__(self, db_path: str = "data/interview_history.db") -> None:
        self.db_path = db_path
        self._memory_conn: Optional[sqlite3.Connection] = None
        if db_path != ":memory:":
            parent = Path(db_path).parent
            if str(parent) not in ("", "."):
                parent.mkdir(parents=True, exist_ok=True)
        else:
            self._memory_conn = sqlite3.connect(":memory:", check_same_thread=False)
            self._memory_conn.row_factory = sqlite3.Row
        self.init_db()

    def _get_connection(self) -> sqlite3.Connection:
        if self._memory_conn is not None:
            return self._memory_conn
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _close_if_file(self, conn: sqlite3.Connection) -> None:
        if self._memory_conn is None:
            conn.close()

    def init_db(self) -> None:
        """Create tables if they do not already exist."""
        conn = self._get_connection()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS interview_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    language TEXT NOT NULL,
                    persona TEXT NOT NULL,
                    target_role_summary TEXT NOT NULL,
                    jd_text TEXT NOT NULL,
                    resume_filename TEXT NOT NULL,
                    match_score INTEGER NOT NULL,
                    overall_interview_score INTEGER,
                    resume_report_json TEXT NOT NULL,
                    turns_json TEXT NOT NULL,
                    interview_result_json TEXT
                )
                """
            )
            conn.commit()
        finally:
            self._close_if_file(conn)

    def save_record(self, record: HistoryRecord) -> int:
        """Insert a new record or update an existing one when record.id is set."""
        resume_json = record.resume_report.model_dump_json()
        turns_json = json.dumps(
            [t.model_dump() for t in record.turns], ensure_ascii=False
        )
        result_json = (
            record.interview_result.model_dump_json()
            if record.interview_result is not None
            else None
        )
        role_summary = (
            record.target_role_summary.strip()
            or record.resume_report.target_role_summary
            or "目標職缺"
        )
        interview_score = (
            record.interview_result.overall_score
            if record.interview_result is not None
            else record.overall_interview_score
        )

        conn = self._get_connection()
        try:
            if record.id is not None:
                cursor = conn.execute(
                    """
                    UPDATE interview_sessions
                    SET created_at = ?,
                        language = ?,
                        persona = ?,
                        target_role_summary = ?,
                        jd_text = ?,
                        resume_filename = ?,
                        match_score = ?,
                        overall_interview_score = ?,
                        resume_report_json = ?,
                        turns_json = ?,
                        interview_result_json = ?
                    WHERE id = ?
                    """,
                    (
                        record.created_at,
                        record.language,
                        record.persona,
                        role_summary,
                        record.jd_text,
                        record.resume_filename,
                        record.resume_report.match_score,
                        interview_score,
                        resume_json,
                        turns_json,
                        result_json,
                        record.id,
                    ),
                )
                conn.commit()
                if cursor.rowcount > 0:
                    return record.id

            cursor = conn.execute(
                """
                INSERT INTO interview_sessions (
                    created_at,
                    language,
                    persona,
                    target_role_summary,
                    jd_text,
                    resume_filename,
                    match_score,
                    overall_interview_score,
                    resume_report_json,
                    turns_json,
                    interview_result_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.created_at,
                    record.language,
                    record.persona,
                    role_summary,
                    record.jd_text,
                    record.resume_filename,
                    record.resume_report.match_score,
                    interview_score,
                    resume_json,
                    turns_json,
                    result_json,
                ),
            )
            conn.commit()
            return int(cursor.lastrowid)
        finally:
            self._close_if_file(conn)

    def list_records(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return lightweight summaries ordered newest first."""
        conn = self._get_connection()
        try:
            rows = conn.execute(
                """
                SELECT
                    id,
                    created_at,
                    language,
                    persona,
                    target_role_summary,
                    resume_filename,
                    match_score,
                    overall_interview_score
                FROM interview_sessions
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            self._close_if_file(conn)

    def get_record(self, record_id: int) -> Optional[HistoryRecord]:
        """Fetch a full HistoryRecord by ID."""
        conn = self._get_connection()
        try:
            row = conn.execute(
                "SELECT * FROM interview_sessions WHERE id = ?", (record_id,)
            ).fetchone()
            if row is None:
                return None

            resume_report = ResumeReport.model_validate_json(row["resume_report_json"])
            raw_turns = json.loads(row["turns_json"]) if row["turns_json"] else []
            turns = [TurnRecord.model_validate(item) for item in raw_turns]
            interview_result = (
                InterviewResult.model_validate_json(row["interview_result_json"])
                if row["interview_result_json"]
                else None
            )

            return HistoryRecord(
                id=row["id"],
                created_at=row["created_at"],
                language=row["language"],
                persona=row["persona"],
                target_role_summary=row["target_role_summary"],
                jd_text=row["jd_text"],
                resume_filename=row["resume_filename"],
                match_score=row["match_score"],
                overall_interview_score=row["overall_interview_score"],
                resume_report=resume_report,
                turns=turns,
                interview_result=interview_result,
            )
        finally:
            self._close_if_file(conn)

    def delete_record(self, record_id: int) -> bool:
        """Delete a history record by ID. Returns True if a row was deleted."""
        conn = self._get_connection()
        try:
            cursor = conn.execute(
                "DELETE FROM interview_sessions WHERE id = ?", (record_id,)
            )
            conn.commit()
            return cursor.rowcount > 0
        finally:
            self._close_if_file(conn)

    def close(self) -> None:
        """Close persistent in-memory connection if open."""
        if self._memory_conn is not None:
            self._memory_conn.close()
            self._memory_conn = None
