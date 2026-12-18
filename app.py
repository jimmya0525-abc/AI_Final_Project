"""Streamlit entrypoint for Immersive AI Mock Interviewer & Resume Health Check."""

from __future__ import annotations

import streamlit as st

from src.config import AppConfig, load_config
from src.models.schemas import TokenUsage
from src.services.storage import HistoryStorage
from src.ui.history_view import render_history_page
from src.ui.sidebar import render_sidebar
from src.ui.stage1_resume import render_stage1_page
from src.ui.stage2_interview import render_stage2_page
from src.ui.stage3_dashboard import render_stage3_page

_CUSTOM_CSS = """
<style>
.kw-pill {
    display: inline-block;
    background-color: #FEE2E2;
    color: #991B1B;
    border: 1px solid #FCA5A5;
    border-radius: 999px;
    padding: 4px 12px;
    margin: 3px 6px 3px 0;
    font-size: 0.88rem;
    font-weight: 600;
}
</style>
"""


def _init_session_state(config: AppConfig) -> None:
    defaults = {
        "active_page": "stage1",
        "language": "zh-TW",
        "persona": "strict",
        "llm_model": config.groq_llm_model,
        "session_api_key": "",
        "effective_api_key": config.groq_api_key,
        "token_usage": TokenUsage(),
        "jd_input_text": "",
        "resume_text": "",
        "resume_filename": "",
        "resume_file_hash": "",
        "resume_meta": {},
        "resume_parse_error": "",
        "resume_report": None,
        "interview_engine": None,
        "interview_result": None,
        "current_record_id": None,
        "selected_history_id": None,
        "tts_cache": {},
        "stt_cache": {},
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def main() -> None:
    st.set_page_config(
        page_title="沉浸式 AI 模擬面試官與履歷健檢",
        page_icon="🎯",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(_CUSTOM_CSS, unsafe_allow_html=True)

    config = load_config()
    _init_session_state(config)
    storage = HistoryStorage(config.db_path)

    render_sidebar(config=config, storage=storage)

    active_page = st.session_state.get("active_page", "stage1")
    if active_page == "stage1":
        render_stage1_page(storage=storage)
    elif active_page == "stage2":
        render_stage2_page(storage=storage, stt_model=config.groq_stt_model)
    elif active_page == "stage3":
        render_stage3_page()
    elif active_page == "history":
        render_history_page(storage=storage)
    else:
        render_stage1_page(storage=storage)


if __name__ == "__main__":
    main()
