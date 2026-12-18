"""Offline unit tests for PDF resume parsing and guardrails."""

from __future__ import annotations

import io

import pytest
from reportlab.pdfgen import canvas

from src.services.pdf_parser import PDFParseError, parse_resume_pdf


def _make_sample_pdf(text_lines: list[str]) -> bytes:
    """Create a valid PDF in memory containing the given text lines."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 750
    for line in text_lines:
        c.drawString(50, y, line)
        y -= 20
    c.showPage()
    c.save()
    return buf.getvalue()


def test_parse_valid_text_pdf() -> None:
    pdf_bytes = _make_sample_pdf(
        [
            "Alex Chen - Backend Software Engineer",
            "Experience: Built Python FastAPI services and optimized SQL latency by 20 percent.",
            "Skills: Python, SQLite, Docker, Pytest, REST API, Git",
        ]
    )
    parsed = parse_resume_pdf(pdf_bytes)
    assert parsed.page_count == 1
    assert "Alex Chen" in parsed.text
    assert "FastAPI" in parsed.text
    assert parsed.was_truncated is False


def test_parse_truncates_overly_long_resume() -> None:
    long_line = "Python backend microservices optimization experience " * 10
    pdf_bytes = _make_sample_pdf([long_line])
    parsed = parse_resume_pdf(pdf_bytes, max_chars=80)
    assert parsed.was_truncated is True
    assert parsed.char_count <= 80


def test_parse_empty_or_scanned_pdf_raises() -> None:
    blank_pdf = _make_sample_pdf([])
    with pytest.raises(PDFParseError, match="純圖片掃描檔"):
        parse_resume_pdf(blank_pdf)


def test_parse_empty_bytes_raises() -> None:
    with pytest.raises(PDFParseError, match="為空"):
        parse_resume_pdf(b"")


def test_parse_corrupted_pdf_raises() -> None:
    with pytest.raises(PDFParseError, match="無法解析"):
        parse_resume_pdf(b"not-a-valid-pdf-stream-at-all")
