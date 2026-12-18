"""Stage 1 UI: JD input, PDF resume upload, LLM cross-check report, and export."""

from __future__ import annotations

import hashlib

import streamlit as st

from src.config import MAX_JD_CHARS, MAX_RESUME_CHARS
from src.models.schemas import HistoryRecord, ResumeReport
from src.prompts.resume_check import build_resume_check_prompts
from src.services.exporter import (
    export_full_report_pdf,
    export_resume_markdown,
    sanitize_filename,
)
from src.services.llm_service import LLMService, LLMServiceError
from src.services.pdf_parser import PDFParseError, parse_resume_pdf
from src.services.storage import HistoryStorage

_SAMPLE_JD_ZH = """職位名稱：後端軟體工程師（Python / AI 應用方向）
工作內容：
1. 使用 Python（FastAPI / Flask）開發高併發 RESTful API 與微服務。
2. 整合 LLM API、設計 Prompt Engineering 與結構化輸出驗證，打造企業級 AI 工具。
3. 設計關聯式資料庫（PostgreSQL / SQLite）Schema 並進行 SQL 查詢效能優化。
4. 撰寫 Pytest 單元測試、維護 CI/CD 流程並協助團隊 Code Review。

必備條件：
- 熟悉 Python 3.10+、Git、Docker 與 Linux 基本操作。
- 具備實際專案效能優化經驗，能以量化指標說明成果。
- 具備良好跨團隊溝通與問題拆解能力。"""

_SAMPLE_JD_EN = """Role: Backend Software Engineer (Python / AI Applications)
Responsibilities:
1. Build scalable RESTful APIs using Python (FastAPI / Flask).
2. Integrate LLM APIs with structured JSON outputs and robust error handling.
3. Design relational database schemas (PostgreSQL / SQLite) and optimize query latency.
4. Maintain unit test coverage with pytest and collaborate through code reviews.

Requirements:
- Strong proficiency in Python 3.10+, Git, Docker, and SQL.
- Proven track record of measurable performance or reliability improvements."""


def render_resume_report_view(
    report: ResumeReport,
    resume_filename: str = "",
    jd_text: str = "",
    language: str = "zh-TW",
    persona: str = "strict",
    show_stage2_cta: bool = True,
) -> None:
    """Reusable renderer for Stage 1 Resume Health Check report."""
    st.subheader(f"📊 履歷健檢報告 — {report.target_role_summary}")

    m1, m2, m3 = st.columns(3)
    m1.metric("JD 匹配度評分", f"{report.match_score} / 100")
    m2.metric("缺失關鍵字數", f"{len(report.missing_keywords)} 項")
    m3.metric("偵測履歷盲點", f"{len(report.weaknesses_and_gaps)} 項")

    st.progress(report.match_score / 100.0)

    # Missing keywords pills
    st.markdown("#### 🏷️ 缺失關鍵字 (Missing Keywords)")
    if report.missing_keywords:
        pills_html = " ".join(
            f'<span class="kw-pill">{kw}</span>' for kw in report.missing_keywords
        )
        st.markdown(pills_html, unsafe_allow_html=True)
    else:
        st.success("履歷已涵蓋 JD 大多數核心關鍵字！")

    st.markdown("")
    col_s, col_w = st.columns(2)
    with col_s:
        st.markdown("#### ✅ 履歷亮點")
        if report.strengths:
            for item in report.strengths:
                st.markdown(f"- {item}")
        else:
            st.caption("暫無項目")

    with col_w:
        st.markdown("#### ⚠️ 履歷盲點與破綻（將用於階段二出題）")
        if report.weaknesses_and_gaps:
            for item in report.weaknesses_and_gaps:
                st.markdown(f"- {item}")
        else:
            st.caption("暫無明顯破綻")

    st.markdown("#### ✍️ 具體修改建議")
    if report.rewrite_suggestions:
        for idx, sug in enumerate(report.rewrite_suggestions, start=1):
            with st.container(border=True):
                st.markdown(f"**建議 {idx}｜原句／問題**：{sug.original_issue}")
                st.markdown(f"**改寫方向**：{sug.suggestion}")
    else:
        st.caption("無額外修改建議。")

    # Export & Stage 2 bridge
    st.divider()
    temp_record = HistoryRecord(
        language=language,
        persona=persona,
        target_role_summary=report.target_role_summary,
        jd_text=jd_text,
        resume_filename=resume_filename,
        match_score=report.match_score,
        resume_report=report,
    )
    md_content = export_resume_markdown(
        report=report, resume_filename=resume_filename, language=language
    )

    c1, c2, c3 = st.columns([1.4, 1, 1])
    if show_stage2_cta:
        with c1:
            if st.button(
                "🎤 進入階段二：開始實戰模擬面試",
                type="primary",
                width="stretch",
            ):
                # Reset any prior interview run so Stage 2 generates fresh questions for this resume
                st.session_state["interview_engine"] = None
                st.session_state["interview_result"] = None
                st.session_state["active_page"] = "stage2"
                st.rerun()

    safe_role = sanitize_filename(report.target_role_summary, fallback="resume")
    with c2:
        st.download_button(
            "⬇️ 匯出健檢報告 (.md)",
            data=md_content.encode("utf-8"),
            file_name=f"resume_report_{safe_role}.md",
            mime="text/markdown",
            width="stretch",
        )
    with c3:
        try:
            pdf_bytes = export_full_report_pdf(temp_record)
            st.download_button(
                "⬇️ 匯出健檢報告 (.pdf)",
                data=pdf_bytes,
                file_name=f"resume_report_{safe_role}.pdf",
                mime="application/pdf",
                width="stretch",
            )
        except Exception as exc:
            st.caption(f"PDF 匯出暫不可用：{exc}")


def render_stage1_page(storage: HistoryStorage) -> None:
    """Render Stage 1: JD Input + PDF Resume Upload + Health Check Execution."""
    st.header("1️⃣ 階段一：履歷健檢 (Resume Health Check)")
    st.caption(
        "上傳個人 PDF 履歷並貼上目標職缺描述（JD），AI 面試官將交叉比對缺失關鍵字、履歷破綻並提供改寫方向。"
    )

    language = st.session_state.get("language", "zh-TW")
    persona = st.session_state.get("persona", "strict")

    col_jd, col_pdf = st.columns([1.15, 1])

    with col_jd:
        hdr_c1, hdr_c2 = st.columns([2, 1])
        hdr_c1.markdown("**🎯 目標職缺描述 (Job Description)**")
        if hdr_c2.button("填入範例 JD", width="stretch"):
            st.session_state["jd_input_text"] = (
                _SAMPLE_JD_EN if language == "en" else _SAMPLE_JD_ZH
            )
            st.rerun()

        jd_text = st.text_area(
            "請貼上目標職缺 JD",
            key="jd_input_text",
            height=240,
            max_chars=MAX_JD_CHARS + 1000,
            placeholder="貼上目標職缺的工作內容、技能要求與加分條件...",
            label_visibility="collapsed",
        )
        if len(jd_text) > MAX_JD_CHARS:
            st.warning(
                f"JD 字數超過建議上限（{MAX_JD_CHARS} 字），分析時將自動截斷以節省 Token 額度。"
            )
        else:
            st.caption(f"目前字數：{len(jd_text)} / 建議上限 {MAX_JD_CHARS} 字")

    with col_pdf:
        st.markdown("**📄 上傳個人 PDF 履歷**")
        uploaded_pdf = st.file_uploader(
            "僅支援可選取文字之 PDF（上限 10 MB）",
            type=["pdf"],
            accept_multiple_files=False,
        )

        if uploaded_pdf is not None:
            raw_bytes = uploaded_pdf.getvalue()
            file_hash = hashlib.sha256(raw_bytes).hexdigest()
            if st.session_state.get("resume_file_hash") != file_hash:
                try:
                    parsed = parse_resume_pdf(raw_bytes, max_chars=MAX_RESUME_CHARS)
                    st.session_state["resume_file_hash"] = file_hash
                    st.session_state["resume_filename"] = uploaded_pdf.name
                    st.session_state["resume_text"] = parsed.text
                    st.session_state["resume_meta"] = {
                        "pages": parsed.page_count,
                        "chars": parsed.char_count,
                        "truncated": parsed.was_truncated,
                    }
                    st.session_state["resume_parse_error"] = ""
                except PDFParseError as exc:
                    st.session_state["resume_parse_error"] = str(exc)
                    st.session_state["resume_text"] = ""

        if st.session_state.get("resume_parse_error"):
            st.error(st.session_state["resume_parse_error"])
        elif st.session_state.get("resume_text"):
            meta = st.session_state.get("resume_meta", {})
            st.success(
                f"已解析 `{st.session_state.get('resume_filename', '')}`（{meta.get('pages', '?')} 頁，{meta.get('chars', 0)} 字）"
            )
            if meta.get("truncated"):
                st.warning(
                    f"履歷文本較長，已自動截斷至 {MAX_RESUME_CHARS} 字以節省 Groq 額度。"
                )
            with st.expander("檢視擷取後的履歷純文字"):
                st.text(st.session_state["resume_text"])
        else:
            st.info("請上傳一份 `.pdf` 履歷檔案以開始分析。")

    st.markdown("")
    run_disabled = not (
        st.session_state.get("jd_input_text", "").strip()
        and st.session_state.get("resume_text", "").strip()
    )
    if st.button(
        "🔍 開始 AI 履歷健檢（消耗 1 次 LLM 呼叫）",
        type="primary",
        disabled=run_disabled,
        width="stretch",
    ):
        api_key = st.session_state.get("effective_api_key", "")
        if not api_key:
            st.error("請先在 `.env` 或左側側邊欄填入 `GROQ_API_KEY`。")
        else:
            llm = LLMService(
                api_key=api_key,
                model=st.session_state.get("llm_model"),
                usage_tracker=st.session_state["token_usage"],
            )
            sys_prompt, usr_prompt = build_resume_check_prompts(
                jd_text=st.session_state["jd_input_text"],
                resume_text=st.session_state["resume_text"],
                language=language,
                persona=persona,
            )
            with st.spinner("AI 面試官正在逐行交叉比對 JD 與履歷..."):
                try:
                    report = llm.generate_structured(
                        system_prompt=sys_prompt,
                        user_prompt=usr_prompt,
                        response_model=ResumeReport,
                        max_tokens=3000,
                        temperature=0.25,
                    )
                    st.session_state["resume_report"] = report
                    st.session_state["interview_engine"] = None
                    st.session_state["interview_result"] = None

                    # Persist Stage 1 baseline record to SQLite
                    record = HistoryRecord(
                        language=language,
                        persona=persona,
                        target_role_summary=report.target_role_summary,
                        jd_text=st.session_state["jd_input_text"],
                        resume_filename=st.session_state.get("resume_filename", ""),
                        match_score=report.match_score,
                        resume_report=report,
                    )
                    record_id = storage.save_record(record)
                    st.session_state["current_record_id"] = record_id
                    st.toast("履歷健檢完成並已自動保存至本機歷史紀錄！", icon="✅")
                    st.rerun()
                except LLMServiceError as exc:
                    st.error(str(exc))

    # Render report if present
    existing_report: ResumeReport | None = st.session_state.get("resume_report")
    if existing_report is not None:
        st.divider()
        render_resume_report_view(
            report=existing_report,
            resume_filename=st.session_state.get("resume_filename", ""),
            jd_text=st.session_state.get("jd_input_text", ""),
            language=language,
            persona=persona,
            show_stage2_cta=True,
        )
