"""PDF resume parser with clean abstraction layer (pypdf default, LlamaParse-ready)."""

from __future__ import annotations

import io
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from src.config import MAX_PDF_SIZE_MB, MAX_RESUME_CHARS, MIN_RESUME_CHARS


class PDFParseError(Exception):
    """Raised when a PDF resume cannot be parsed or contains insufficient text."""


@dataclass(frozen=True)
class ParsedResume:
    """Result of parsing a resume PDF."""

    text: str
    page_count: int
    char_count: int
    was_truncated: bool = False


class BaseResumeParser(ABC):
    """Abstract base class so pypdf can be swapped with LlamaParse in the future."""

    @abstractmethod
    def parse(self, file_bytes: bytes, max_chars: int = MAX_RESUME_CHARS) -> ParsedResume:
        """Extract clean text from PDF bytes."""


def _clean_extracted_text(raw_text: str) -> str:
    """Normalize whitespace while preserving logical line breaks."""
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


class PyPDFResumeParser(BaseResumeParser):
    """Local, zero-key PDF parser backed by pypdf."""

    def parse(self, file_bytes: bytes, max_chars: int = MAX_RESUME_CHARS) -> ParsedResume:
        if not file_bytes:
            raise PDFParseError("上傳的 PDF 檔案為空，請重新選擇有效的履歷檔案。")

        max_bytes = MAX_PDF_SIZE_MB * 1024 * 1024
        if len(file_bytes) > max_bytes:
            raise PDFParseError(
                f"PDF 檔案超過大小上限（{MAX_PDF_SIZE_MB} MB），請壓縮後再上傳。"
            )

        try:
            reader = PdfReader(io.BytesIO(file_bytes))
            if reader.is_encrypted:
                raise PDFParseError("此 PDF 受密碼保護，請移除密碼後再上傳。")

            page_texts: list[str] = []
            for page in reader.pages:
                extracted = page.extract_text() or ""
                if extracted.strip():
                    page_texts.append(extracted)
            page_count = len(reader.pages)
        except PDFParseError:
            raise
        except (PdfReadError, ValueError, KeyError, OSError) as exc:
            raise PDFParseError(
                "無法解析此 PDF 檔案，檔案可能已損毀或格式異常，請確認後重新上傳。"
            ) from exc

        cleaned = _clean_extracted_text("\n\n".join(page_texts))
        non_ws_len = len(re.sub(r"\s+", "", cleaned))
        if non_ws_len < MIN_RESUME_CHARS:
            raise PDFParseError(
                f"擷取到的有效文字過少（僅 {non_ws_len} 字）。此 PDF 可能是純圖片掃描檔，請改上傳可選取文字之 PDF 履歷。"
            )

        was_truncated = False
        if max_chars > 0 and len(cleaned) > max_chars:
            cleaned = cleaned[:max_chars].rstrip()
            was_truncated = True

        return ParsedResume(
            text=cleaned,
            page_count=page_count,
            char_count=len(cleaned),
            was_truncated=was_truncated,
        )


def parse_resume_pdf(
    file_bytes: bytes,
    max_chars: int = MAX_RESUME_CHARS,
    parser: BaseResumeParser | None = None,
) -> ParsedResume:
    """Convenience entry point to parse a PDF resume."""
    active_parser = parser or PyPDFResumeParser()
    return active_parser.parse(file_bytes=file_bytes, max_chars=max_chars)
