"""Local SQLite History View UI: browse, inspect, re-export, and delete past sessions."""

from __future__ import annotations

import streamlit as st

from src.services.storage import HistoryStorage
from src.ui.stage1_resume import render_resume_report_view
from src.ui.stage3_dashboard import render_dashboard_content


def render_history_page(storage: HistoryStorage) -> None:
    """Render local history list and detailed viewer."""
    st.header("🗂️ 本機歷史紀錄 (SQLite)")
    st.caption("所有履歷健檢與模擬面試紀錄皆自動儲存在本機 SQLite 資料庫，免帳號登入即可隨時複習與重新匯出。")

    summaries = storage.list_records(limit=100)
    if not summaries:
        st.info("目前尚未保存任何紀錄。完成階段一履歷健檢或階段二模擬面試後會自動建立紀錄。")
        return

    id_options = [row["id"] for row in summaries]
    label_map = {}
    for row in summaries:
        interview_str = (
            f"面試 {row['overall_interview_score']} 分"
            if row["overall_interview_score"] is not None
            else "僅完成履歷健檢"
        )
        label_map[row["id"]] = (
            f"#{row['id']}｜{row['created_at']}｜{row['target_role_summary']}｜"
            f"履歷 {row['match_score']} 分｜{interview_str}"
        )

    preselected = st.session_state.get("selected_history_id")
    default_idx = id_options.index(preselected) if preselected in id_options else 0

    sel_col, del_col = st.columns([4, 1])
    with sel_col:
        selected_id = st.selectbox(
            "選擇歷史紀錄",
            options=id_options,
            index=default_idx,
            format_func=lambda rid: label_map[rid],
        )
        st.session_state["selected_history_id"] = selected_id

    with del_col:
        st.markdown("<br/>", unsafe_allow_html=True)
        if st.button("🗑️ 刪除此紀錄", width="stretch"):
            storage.delete_record(selected_id)
            st.session_state["selected_history_id"] = None
            st.toast(f"已刪除紀錄 #{selected_id}", icon="🗑️")
            st.rerun()

    record = storage.get_record(selected_id)
    if record is None:
        st.warning("找不到該筆紀錄，可能已被刪除。")
        return

    tab_interview, tab_resume = st.tabs(
        ["📈 面試綜合檢討與匯出", "📄 階段一履歷健檢報告"]
    )
    with tab_interview:
        render_dashboard_content(record, key_prefix=f"hist_{record.id}")
    with tab_resume:
        render_resume_report_view(
            report=record.resume_report,
            resume_filename=record.resume_filename,
            jd_text=record.jd_text,
            language=record.language,
            persona=record.persona,
            show_stage2_cta=False,
        )
