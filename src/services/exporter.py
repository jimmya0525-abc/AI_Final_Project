"""Markdown and Traditional-Chinese-safe PDF report exporter."""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Optional
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from src.models.schemas import HistoryRecord, ResumeReport


class ExportError(Exception):
    """Raised when report export fails (e.g., missing CJK font)."""


def sanitize_filename(name: str, fallback: str = "report") -> str:
    """Remove filesystem-unsafe characters from exported download filenames."""
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", (name or "").strip()).strip("_")
    return cleaned[:40] or fallback


# Candidate CJK font paths ordered by visual clarity on Windows / Linux (Streamlit Cloud) / macOS
_CJK_FONT_CANDIDATES: list[tuple[str, Optional[int]]] = [
    ("assets/fonts/NotoSansTC-Regular.ttf", None),
    (r"C:\Windows\Fonts\msjh.ttc", 0),
    (r"C:\Windows\Fonts\kaiu.ttf", None),
    (r"C:\Windows\Fonts\mingliu.ttc", 0),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 0),
    ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc", 0),
    ("/usr/share/fonts/truetype/noto/NotoSansTC-Regular.ttf", None),
    ("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc", 0),
    ("/System/Library/Fonts/PingFang.ttc", 0),
]

_REGISTERED_FONT_NAME = "CJKReportFont"
_FONT_REGISTERED = False


def _register_cjk_font() -> str:
    """Register a Traditional Chinese TrueType font for ReportLab PDF output."""
    global _FONT_REGISTERED
    if _FONT_REGISTERED:
        return _REGISTERED_FONT_NAME

    project_root = Path(__file__).resolve().parents[2]
    for raw_path, subfont_idx in _CJK_FONT_CANDIDATES:
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            candidate = project_root / candidate
        if not candidate.exists():
            continue
        try:
            if subfont_idx is not None:
                font = TTFont(_REGISTERED_FONT_NAME, str(candidate), subfontIndex=subfont_idx)
            else:
                font = TTFont(_REGISTERED_FONT_NAME, str(candidate))
            pdfmetrics.registerFont(font)
            _FONT_REGISTERED = True
            return _REGISTERED_FONT_NAME
        except Exception:
            continue

    raise ExportError(
        "找不到支援繁體中文的 TrueType 字型（如 Windows 內建 msjh.ttc / kaiu.ttf），無法匯出無亂碼 PDF。"
    )


def _safe_xml(text: str) -> str:
    """Escape XML special characters and preserve line breaks for ReportLab Paragraph."""
    return escape(text or "").replace("\n", "<br/>")


def export_resume_markdown(
    report: ResumeReport,
    resume_filename: str = "",
    created_at: str = "",
    language: str = "zh-TW",
) -> str:
    """Export Stage 1 Resume Health Check report to Markdown."""
    lines: list[str] = [
        f"# 履歷健檢報告 — {report.target_role_summary}",
        "",
        f"- **目標職缺摘要**：{report.target_role_summary}",
        f"- **履歷檔案**：{resume_filename or '未命名履歷.pdf'}",
        f"- **JD 匹配度評分**：**{report.match_score} / 100**",
    ]
    if created_at:
        lines.append(f"- **建立時間**：{created_at}")
    lines.append(f"- **語言模式**：{language}")
    lines.append("")

    lines.append("## 1. 履歷亮點")
    for item in report.strengths or ["（無）"]:
        lines.append(f"- {item}")
    lines.append("")

    lines.append("## 2. 缺失關鍵字 (Missing Keywords)")
    if report.missing_keywords:
        lines.append(", ".join(f"`{kw}`" for kw in report.missing_keywords))
    else:
        lines.append("- 無明顯缺失關鍵字")
    lines.append("")

    lines.append("## 3. 履歷盲點與破綻")
    for item in report.weaknesses_and_gaps or ["（無）"]:
        lines.append(f"- {item}")
    lines.append("")

    lines.append("## 4. 具體修改建議")
    if report.rewrite_suggestions:
        for idx, sug in enumerate(report.rewrite_suggestions, start=1):
            lines.append(f"### 建議 {idx}")
            lines.append(f"- **原句／問題**：{sug.original_issue}")
            lines.append(f"- **建議改寫方向**：{sug.suggestion}")
            lines.append("")
    else:
        lines.append("- （無）")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def export_full_report_markdown(record: HistoryRecord) -> str:
    """Export combined Stage 1 (Resume Check) + Stage 2/3 (Mock Interview & STAR Review) to Markdown."""
    sections: list[str] = [
        export_resume_markdown(
            report=record.resume_report,
            resume_filename=record.resume_filename,
            created_at=record.created_at,
            language=record.language,
        )
    ]

    result = record.interview_result
    if result is None:
        return sections[0]

    lines: list[str] = [
        "---",
        "",
        "# 實戰模擬面試綜合檢討報告 (STAR Review)",
        "",
        f"- **面試官風格**：`{record.persona}`",
        f"- **綜合面試總分**：**{result.overall_score} / 100**",
        f"- **STAR 平均分**：S `{result.avg_star_s}` / T `{result.avg_star_t}` / A `{result.avg_star_a}` / R `{result.avg_star_r}`",
        f"- **語氣平均分**：`{result.avg_tone_score}` ｜ **邏輯平均分**：`{result.avg_logic_score}`",
    ]
    if result.overall_speech_metrics is not None:
        sm = result.overall_speech_metrics
        if sm.rate_value is not None:
            lines.append(
                f"- **整體語速**：{sm.rate_value} {sm.rate_unit}（{sm.rate_status}，有效語音 {sm.total_audio_seconds} 秒，偵測贅詞 {sm.filler_count} 次）"
            )
        else:
            lines.append(f"- **整體語速**：{sm.rate_status}")

    lines.extend(["", "## 整體總評", result.executive_summary or "（無）", ""])

    lines.append("### 核心優勢")
    for item in result.top_strengths or ["（無）"]:
        lines.append(f"- {item}")
    lines.append("")

    lines.append("### 優先改善方向")
    for item in result.key_improvements or ["（無）"]:
        lines.append(f"- {item}")
    lines.append("")

    turns_by_id = {t.question_id: t for t in record.turns}
    lines.append("## 逐題 STAR 拆解與優化範例")
    lines.append("")

    for rev in result.question_reviews:
        turn = turns_by_id.get(rev.question_id)
        lines.append(f"### Q{rev.question_id}. {rev.question_text}")
        lines.append(
            f"- **STAR 評分**：S `{rev.star.situation}` / T `{rev.star.task}` / A `{rev.star.action}` / R `{rev.star.result}`（總評 `{rev.star.overall}`）"
        )
        lines.append(
            f"- **語氣評分**：`{rev.tone_score}` ｜ **邏輯評分**：`{rev.logic_score}`"
        )
        if rev.speech_metrics is not None:
            if rev.speech_metrics.rate_value is not None:
                lines.append(
                    f"- **本題語速**：{rev.speech_metrics.rate_value} {rev.speech_metrics.rate_unit}（{rev.speech_metrics.rate_status}）"
                )
            else:
                lines.append(f"- **本題語速**：{rev.speech_metrics.rate_status}")

        if turn is not None:
            lines.append(f"- **主回答（{turn.main_input_mode}）**：{turn.main_answer or '（未作答）'}")
            if turn.followup_question:
                lines.append(f"- **動態追問**：{turn.followup_question}")
                fu_text = (
                    "（已跳過追問）"
                    if turn.followup_skipped
                    else (turn.followup_answer or "（未作答）")
                )
                lines.append(f"- **追問回答**：{fu_text}")

        lines.append(
            f"- **STAR 評析**：S: {rev.star.situation_comment} ｜ T: {rev.star.task_comment} ｜ A: {rev.star.action_comment} ｜ R: {rev.star.result_comment}"
        )
        lines.append(f"- **語氣與邏輯點評**：{rev.tone_and_logic_feedback}")
        if rev.blind_spots:
            lines.append(f"- **邏輯盲點**：{'；'.join(rev.blind_spots)}")
        if rev.improved_star_example:
            lines.append(f"- **STAR 優化參考範例**：\n  > {rev.improved_star_example}")
        lines.append("")

    sections.append("\n".join(lines).strip() + "\n")
    return "\n".join(sections)


def export_full_report_pdf(record: HistoryRecord) -> bytes:
    """Render combined Stage 1 + Stage 2/3 report into Traditional-Chinese-safe PDF bytes."""
    font_name = _register_cjk_font()
    buffer = io.BytesIO()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"AI Mock Interview Report - {record.target_role_summary}",
    )

    base_styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "CJKTitle",
        parent=base_styles["Heading1"],
        fontName=font_name,
        fontSize=16,
        leading=22,
        textColor=colors.HexColor("#1E293B"),
        spaceAfter=8,
        wordWrap="CJK",
    )
    h2_style = ParagraphStyle(
        "CJKH2",
        parent=base_styles["Heading2"],
        fontName=font_name,
        fontSize=12.5,
        leading=18,
        textColor=colors.HexColor("#0F4C81"),
        spaceBefore=10,
        spaceAfter=4,
        wordWrap="CJK",
    )
    h3_style = ParagraphStyle(
        "CJKH3",
        parent=base_styles["Heading3"],
        fontName=font_name,
        fontSize=10.5,
        leading=15,
        textColor=colors.HexColor("#334155"),
        spaceBefore=6,
        spaceAfter=3,
        wordWrap="CJK",
    )
    body_style = ParagraphStyle(
        "CJKBody",
        parent=base_styles["BodyText"],
        fontName=font_name,
        fontSize=9.5,
        leading=14.5,
        textColor=colors.HexColor("#1F2937"),
        spaceAfter=3,
        wordWrap="CJK",
    )
    quote_style = ParagraphStyle(
        "CJKQuote",
        parent=body_style,
        leftIndent=10,
        backColor=colors.HexColor("#F8FAFC"),
        borderPadding=5,
        textColor=colors.HexColor("#0F172A"),
    )

    story: list[object] = []
    report = record.resume_report

    # Header
    story.append(
        Paragraph(
            _safe_xml(f"沉浸式 AI 模擬面試與履歷健檢報告 — {report.target_role_summary}"),
            title_style,
        )
    )
    meta_rows = [
        ["建立時間", record.created_at, "語言 / 風格", f"{record.language} / {record.persona}"],
        ["履歷檔案", record.resume_filename or "未命名履歷.pdf", "JD 匹配度", f"{report.match_score} / 100"],
    ]
    if record.interview_result is not None:
        sm = record.interview_result.overall_speech_metrics
        speed_str = (
            f"{sm.rate_value} {sm.rate_unit} ({sm.rate_status})"
            if sm and sm.rate_value is not None
            else (sm.rate_status if sm else "N/A")
        )
        meta_rows.append(
            [
                "面試綜合總分",
                f"{record.interview_result.overall_score} / 100",
                "整體語速",
                speed_str,
            ]
        )

    table_data = [
        [Paragraph(_safe_xml(str(cell)), body_style) for cell in row] for row in meta_rows
    ]
    meta_table = Table(table_data, colWidths=[28 * mm, 60 * mm, 28 * mm, 60 * mm])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EEF2FF")),
                ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#EEF2FF")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 6 * mm))

    # Stage 1
    story.append(Paragraph(_safe_xml("階段一：履歷健檢摘要"), h2_style))
    story.append(
        Paragraph(
            _safe_xml(
                "缺失關鍵字：" + ("、".join(report.missing_keywords) if report.missing_keywords else "無")
            ),
            body_style,
        )
    )
    story.append(Paragraph(_safe_xml("履歷亮點："), h3_style))
    for item in report.strengths or ["無"]:
        story.append(Paragraph(_safe_xml(f"• {item}"), body_style))

    story.append(Paragraph(_safe_xml("履歷盲點與破綻："), h3_style))
    for item in report.weaknesses_and_gaps or ["無"]:
        story.append(Paragraph(_safe_xml(f"• {item}"), body_style))

    if report.rewrite_suggestions:
        story.append(Paragraph(_safe_xml("具體修改建議："), h3_style))
        for idx, sug in enumerate(report.rewrite_suggestions, start=1):
            story.append(
                Paragraph(
                    _safe_xml(f"{idx}. 問題：{sug.original_issue}\n   建議：{sug.suggestion}"),
                    body_style,
                )
            )

    # Stage 2 & 3
    result = record.interview_result
    if result is not None:
        story.append(Spacer(1, 5 * mm))
        story.append(Paragraph(_safe_xml("階段二：實戰模擬面試與 STAR 綜合檢討"), h2_style))
        story.append(
            Paragraph(
                _safe_xml(
                    f"STAR 平均：S {result.avg_star_s} / T {result.avg_star_t} / A {result.avg_star_a} / R {result.avg_star_r} ｜ 語氣 {result.avg_tone_score} ｜ 邏輯 {result.avg_logic_score}"
                ),
                body_style,
            )
        )
        story.append(Paragraph(_safe_xml(f"總評：{result.executive_summary}"), body_style))

        turns_by_id = {t.question_id: t for t in record.turns}
        for rev in result.question_reviews:
            story.append(Spacer(1, 3 * mm))
            story.append(
                Paragraph(_safe_xml(f"Q{rev.question_id}. {rev.question_text}"), h3_style)
            )
            speed_line = (
                f"{rev.speech_metrics.rate_value} {rev.speech_metrics.rate_unit} ({rev.speech_metrics.rate_status})"
                if rev.speech_metrics and rev.speech_metrics.rate_value is not None
                else (rev.speech_metrics.rate_status if rev.speech_metrics else "N/A")
            )
            story.append(
                Paragraph(
                    _safe_xml(
                        f"STAR：{rev.star.situation}/{rev.star.task}/{rev.star.action}/{rev.star.result}（總評 {rev.star.overall}）｜ 語氣：{rev.tone_score} ｜ 邏輯：{rev.logic_score} ｜ 語速：{speed_line}"
                    ),
                    body_style,
                )
            )
            turn = turns_by_id.get(rev.question_id)
            if turn is not None:
                story.append(
                    Paragraph(
                        _safe_xml(f"您的回答：{turn.main_answer or '（未作答）'}"),
                        body_style,
                    )
                )
                if turn.followup_question:
                    fu_ans = (
                        "（已跳過）" if turn.followup_skipped else (turn.followup_answer or "（未作答）")
                    )
                    story.append(
                        Paragraph(
                            _safe_xml(f"追問：{turn.followup_question}\n追問回答：{fu_ans}"),
                            body_style,
                        )
                    )
            story.append(
                Paragraph(
                    _safe_xml(f"語氣與邏輯點評：{rev.tone_and_logic_feedback}"),
                    body_style,
                )
            )
            if rev.blind_spots:
                story.append(
                    Paragraph(
                        _safe_xml("邏輯盲點：" + "；".join(rev.blind_spots)),
                        body_style,
                    )
                )
            if rev.improved_star_example:
                story.append(
                    Paragraph(
                        _safe_xml(f"STAR 建議範例：{rev.improved_star_example}"),
                        quote_style,
                    )
                )

    doc.build(story)
    return buffer.getvalue()
