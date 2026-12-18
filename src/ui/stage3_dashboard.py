"""Stage 3 UI: Comprehensive STAR dashboard, radar chart, speech metrics, examples, and export."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from src.models.schemas import HistoryRecord
from src.services.exporter import (
    export_full_report_markdown,
    export_full_report_pdf,
    sanitize_filename,
)


def _build_radar_chart(record: HistoryRecord) -> go.Figure:
    result = record.interview_result
    assert result is not None
    categories = [
        "S 情境 (Situation)",
        "T 任務 (Task)",
        "A 行動 (Action)",
        "R 結果 (Result)",
        "邏輯架構 (Logic)",
        "表達語氣 (Tone)",
    ]
    values = [
        result.avg_star_s,
        result.avg_star_t,
        result.avg_star_a,
        result.avg_star_r,
        result.avg_logic_score,
        result.avg_tone_score,
    ]
    # Close the radar loop
    categories_closed = categories + [categories[0]]
    values_closed = values + [values[0]]

    fig = go.Figure(
        data=[
            go.Scatterpolar(
                r=values_closed,
                theta=categories_closed,
                fill="toself",
                fillcolor="rgba(37, 99, 235, 0.22)",
                line=dict(color="#2563EB", width=2.5),
                name="本次表現",
            )
        ]
    )
    fig.update_layout(
        polar=dict(
            radialaxis=dict(visible=True, range=[0, 100], tickfont=dict(size=10)),
        ),
        showlegend=False,
        margin=dict(l=45, r=45, t=30, b=30),
        height=360,
    )
    return fig


def _build_question_bar_chart(record: HistoryRecord) -> go.Figure:
    result = record.interview_result
    assert result is not None
    q_labels = [f"Q{r.question_id}" for r in result.question_reviews]
    star_scores = [r.star.overall for r in result.question_reviews]
    logic_scores = [r.logic_score for r in result.question_reviews]
    tone_scores = [r.tone_score for r in result.question_reviews]

    fig = go.Figure(
        data=[
            go.Bar(name="STAR 總評", x=q_labels, y=star_scores, marker_color="#2563EB"),
            go.Bar(name="邏輯架構", x=q_labels, y=logic_scores, marker_color="#0EA5E9"),
            go.Bar(name="表達語氣", x=q_labels, y=tone_scores, marker_color="#10B981"),
        ]
    )
    fig.update_layout(
        barmode="group",
        yaxis=dict(range=[0, 100], title="分數 (0-100)"),
        margin=dict(l=20, r=20, t=30, b=20),
        height=360,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig


def render_dashboard_content(record: HistoryRecord, key_prefix: str = "live") -> None:
    """Reusable renderer for Stage 3 Comprehensive Review Dashboard & Export."""
    result = record.interview_result
    if result is None:
        st.info("此紀錄尚未完成階段二實戰面試與 STAR 綜合檢討。")
        return

    st.subheader(f"📈 綜合檢討面板 — {record.target_role_summary}")

    # Top KPI cards
    sm = result.overall_speech_metrics
    if sm and sm.rate_value is not None:
        speed_val = f"{sm.rate_value}"
        speed_delta = f"{sm.rate_unit}｜{sm.rate_status}"
    else:
        speed_val = "N/A"
        speed_delta = sm.rate_status if sm else "文字備援模式"

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("面試綜合總分", f"{result.overall_score} / 100")
    k2.metric("履歷 JD 匹配度", f"{record.resume_report.match_score} / 100")
    k3.metric("邏輯 / 語氣均分", f"{result.avg_logic_score} / {result.avg_tone_score}")
    k4.metric("整體語速", speed_val, delta=speed_delta, delta_color="off")

    # Charts Row
    c_radar, c_bar = st.columns(2)
    with c_radar:
        st.markdown("#### 🕸️ STAR 與表達多維度雷達圖")
        st.plotly_chart(
            _build_radar_chart(record),
            width="stretch",
            key=f"{key_prefix}_radar",
        )
    with c_bar:
        st.markdown("#### 📊 各題得分對照")
        st.plotly_chart(
            _build_question_bar_chart(record),
            width="stretch",
            key=f"{key_prefix}_bar",
        )

    # Executive Summary
    with st.container(border=True):
        st.markdown("#### 🧠 面試官總評")
        st.write(result.executive_summary)
        s_col, i_col = st.columns(2)
        with s_col:
            st.markdown("**✅ 核心優勢**")
            for s in result.top_strengths or ["（無）"]:
                st.markdown(f"- {s}")
        with i_col:
            st.markdown("**🎯 優先改善方向**")
            for imp in result.key_improvements or ["（無）"]:
                st.markdown(f"- {imp}")

    # Summary Table
    st.markdown("#### 📋 各題表現與語速一覽表")
    table_rows = []
    for rev in result.question_reviews:
        r_sm = rev.speech_metrics
        speed_str = (
            f"{r_sm.rate_value} {r_sm.rate_unit} ({r_sm.rate_status})"
            if r_sm and r_sm.rate_value is not None
            else (r_sm.rate_status if r_sm else "N/A")
        )
        table_rows.append(
            {
                "題號": f"Q{rev.question_id}",
                "S": rev.star.situation,
                "T": rev.star.task,
                "A": rev.star.action,
                "R": rev.star.result,
                "STAR 總評": rev.star.overall,
                "邏輯": rev.logic_score,
                "語氣": rev.tone_score,
                "語速": speed_str,
                "贅詞次數": r_sm.filler_count if r_sm else 0,
            }
        )
    st.dataframe(table_rows, width="stretch", hide_index=True)

    # Expandable Per-Question STAR Breakdown & Improved Example
    st.markdown("#### 🔍 逐題逐字稿、STAR 拆解與建議範例")
    turns_by_id = {t.question_id: t for t in record.turns}
    for rev in result.question_reviews:
        turn = turns_by_id.get(rev.question_id)
        header = f"Q{rev.question_id}. {rev.question_text} — STAR {rev.star.overall} 分"
        with st.expander(header, expanded=(rev.question_id == 1)):
            sc1, sc2, sc3, sc4 = st.columns(4)
            sc1.metric("S 情境", f"{rev.star.situation}")
            sc2.metric("T 任務", f"{rev.star.task}")
            sc3.metric("A 行動", f"{rev.star.action}")
            sc4.metric("R 結果", f"{rev.star.result}")

            st.caption(
                f"**S**：{rev.star.situation_comment} ｜ "
                f"**T**：{rev.star.task_comment} ｜ "
                f"**A**：{rev.star.action_comment} ｜ "
                f"**R**：{rev.star.result_comment}"
            )

            if turn is not None:
                st.markdown("**🗣️ 您的原始回答**")
                st.info(
                    f"主回答（{turn.main_input_mode}）：{turn.main_answer or '（未作答／略過）'}"
                )
                if turn.followup_question:
                    fu_ans = (
                        "（已跳過追問）"
                        if turn.followup_skipped
                        else (turn.followup_answer or "（未作答）")
                    )
                    st.warning(
                        f"**動態追問**：{turn.followup_question}\n\n**追問回答**：{fu_ans}"
                    )

            st.markdown(f"**🎯 語氣與邏輯分析（語氣 {rev.tone_score} / 邏輯 {rev.logic_score}）**")
            st.write(rev.tone_and_logic_feedback)

            if rev.blind_spots:
                st.markdown("**⚠️ 邏輯盲點**")
                for spot in rev.blind_spots:
                    st.markdown(f"- {spot}")

            if rev.improved_star_example:
                st.markdown("**✨ STAR 優化參考範例**")
                st.success(rev.improved_star_example)

    # Export Buttons
    st.divider()
    st.markdown("#### 📥 匯出完整報告（含階段一履歷健檢 ＋ 階段二 STAR 綜合檢討）")
    md_text = export_full_report_markdown(record)
    safe_role = sanitize_filename(record.target_role_summary, fallback="interview")
    e1, e2 = st.columns(2)
    with e1:
        st.download_button(
            "⬇️ 下載完整報告 (Markdown .md)",
            data=md_text.encode("utf-8"),
            file_name=f"interview_report_{safe_role}.md",
            mime="text/markdown",
            width="stretch",
            key=f"{key_prefix}_dl_md",
        )
    with e2:
        try:
            pdf_bytes = export_full_report_pdf(record)
            st.download_button(
                "⬇️ 下載完整報告 (PDF .pdf)",
                data=pdf_bytes,
                file_name=f"interview_report_{safe_role}.pdf",
                mime="application/pdf",
                width="stretch",
                key=f"{key_prefix}_dl_pdf",
            )
        except Exception as exc:
            st.error(f"PDF 匯出失敗：{exc}")


def render_stage3_page() -> None:
    """Render Stage 3 Dashboard for the current active session."""
    st.header("3️⃣ 綜合檢討面板 (STAR Review & Export)")
    resume_report = st.session_state.get("resume_report")
    interview_result = st.session_state.get("interview_result")
    engine = st.session_state.get("interview_engine")

    if resume_report is None or interview_result is None:
        st.info("尚未產生本次面試的綜合檢討報告。請先完成階段一與階段二，或至「歷史紀錄」檢視過往報告。")
        c1, c2 = st.columns(2)
        if c1.button("前往階段二：實戰面試", type="primary", width="stretch"):
            st.session_state["active_page"] = "stage2"
            st.rerun()
        if c2.button("前往歷史紀錄", width="stretch"):
            st.session_state["active_page"] = "history"
            st.rerun()
        return

    record = HistoryRecord(
        id=st.session_state.get("current_record_id"),
        language=st.session_state.get("language", "zh-TW"),
        persona=st.session_state.get("persona", "strict"),
        target_role_summary=resume_report.target_role_summary,
        jd_text=st.session_state.get("jd_input_text", ""),
        resume_filename=st.session_state.get("resume_filename", ""),
        match_score=resume_report.match_score,
        overall_interview_score=interview_result.overall_score,
        resume_report=resume_report,
        turns=engine.completed_turns if engine is not None else [],
        interview_result=interview_result,
    )
    render_dashboard_content(record, key_prefix="stage3_live")
