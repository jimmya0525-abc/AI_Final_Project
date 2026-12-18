"""Sidebar UI: global language, interviewer persona, model/API key, quota tracker, and history shortcuts."""

from __future__ import annotations

import streamlit as st

from src.config import (
    LANGUAGE_OPTIONS,
    MODEL_PRESETS,
    PERSONA_OPTIONS,
    AppConfig,
)
from src.models.schemas import TokenUsage
from src.services.storage import HistoryStorage


def render_sidebar(config: AppConfig, storage: HistoryStorage) -> None:
    """Render global navigation, interview settings, API status, and token usage monitor."""
    with st.sidebar:
        st.title("🎯 AI 模擬面試官")
        st.caption("沉浸式履歷健檢 × 語音面試 × STAR 評分")

        # Page navigation
        pages = [
            ("stage1", "1️⃣ 階段一：履歷健檢"),
            ("stage2", "2️⃣ 階段二：實戰語音面試"),
            ("stage3", "3️⃣ 綜合檢討面板"),
            ("history", "🗂️ 歷史紀錄"),
        ]
        page_keys = [p[0] for p in pages]
        page_labels = {p[0]: p[1] for p in pages}
        current_page = st.session_state.get("active_page", "stage1")
        if current_page not in page_keys:
            current_page = "stage1"
        st.session_state["nav_radio"] = current_page

        def _on_nav_change() -> None:
            st.session_state["active_page"] = st.session_state["nav_radio"]

        st.radio(
            "功能導覽",
            options=page_keys,
            format_func=lambda k: page_labels[k],
            key="nav_radio",
            on_change=_on_nav_change,
        )

        st.divider()
        st.subheader("⚙️ 全域面試設定")

        # Language switcher
        lang_keys = list(LANGUAGE_OPTIONS.keys())
        cur_lang = st.session_state.get("language", "zh-TW")
        new_lang = st.selectbox(
            "面試語言",
            options=lang_keys,
            index=lang_keys.index(cur_lang) if cur_lang in lang_keys else 0,
            format_func=lambda k: LANGUAGE_OPTIONS[k]["label"],  # type: ignore[index]
        )
        st.session_state["language"] = new_lang

        # Persona switcher
        persona_keys = list(PERSONA_OPTIONS.keys())
        cur_persona = st.session_state.get("persona", "strict")
        label_field = "label_en" if new_lang == "en" else "label_zh"
        desc_field = "desc_en" if new_lang == "en" else "desc_zh"

        new_persona = st.selectbox(
            "面試官風格",
            options=persona_keys,
            index=persona_keys.index(cur_persona) if cur_persona in persona_keys else 0,
            format_func=lambda k: PERSONA_OPTIONS[k][label_field],  # type: ignore[index]
        )
        st.session_state["persona"] = new_persona
        st.caption(PERSONA_OPTIONS[new_persona][desc_field])  # type: ignore[index]

        # Model switcher (defaults to .env GROQ_LLM_MODEL, allows quota-saving preset)
        preset_ids = [m[0] for m in MODEL_PRESETS]
        preset_labels = {m[0]: m[1] for m in MODEL_PRESETS}
        env_model = config.groq_llm_model
        if env_model not in preset_ids:
            preset_ids.insert(0, env_model)
            preset_labels[env_model] = f"{env_model}（.env 設定）"
        preset_ids.append("__custom__")
        preset_labels["__custom__"] = "自訂模型 ID..."

        cur_model = st.session_state.get("llm_model", env_model)
        default_select = cur_model if cur_model in preset_ids else "__custom__"
        chosen_model = st.selectbox(
            "Groq LLM 模型（可切省額度版）",
            options=preset_ids,
            index=preset_ids.index(default_select),
            format_func=lambda k: preset_labels[k],
        )
        if chosen_model == "__custom__":
            custom_val = st.text_input(
                "輸入 Groq 模型 ID",
                value=cur_model if cur_model != "__custom__" else env_model,
            ).strip()
            st.session_state["llm_model"] = custom_val or env_model
        else:
            st.session_state["llm_model"] = chosen_model

        st.divider()
        st.subheader("🔑 Groq API 狀態")

        env_has_key = bool(config.groq_api_key)
        session_key = st.text_input(
            "臨時 Session API Key（選填，覆蓋 .env）",
            value=st.session_state.get("session_api_key", ""),
            type="password",
            placeholder="gsk_...",
            help="僅暫存於本次瀏覽器 Session，不會寫入硬碟。若已設定 .env 可留空。",
        ).strip()
        st.session_state["session_api_key"] = session_key

        effective_key = session_key or config.groq_api_key
        st.session_state["effective_api_key"] = effective_key

        if effective_key:
            source_label = "Session 臨時輸入" if session_key else ".env 設定檔"
            st.success(f"API Key 已就緒（來源：{source_label}）")
        else:
            st.warning(
                "尚未設定 `GROQ_API_KEY`！請在專案根目錄 `.env` 填入，或在上方暫時輸入以啟動分析與面試。"
            )

        # Quota / Token Usage Monitor
        usage: TokenUsage = st.session_state.get("token_usage", TokenUsage())
        st.divider()
        st.subheader("📊 本次額度監控")
        col1, col2 = st.columns(2)
        col1.metric("LLM 呼叫", f"{usage.api_calls} 次")
        col2.metric("累計 Tokens", f"{usage.total_tokens:,}")
        st.caption(
            f"Input: {usage.prompt_tokens:,} ｜ Output: {usage.completion_tokens:,}"
        )

        # Quick History Preview
        st.divider()
        st.subheader("🕒 最近紀錄")
        records = storage.list_records(limit=5)
        if not records:
            st.caption("尚無本機歷史紀錄。")
        else:
            for item in records:
                score_badge = (
                    f"面試 {item['overall_interview_score']}分"
                    if item["overall_interview_score"] is not None
                    else f"履歷 {item['match_score']}分"
                )
                label = f"#{item['id']} {item['target_role_summary']} ({score_badge})"
                if st.button(label, key=f"sidebar_hist_{item['id']}", width="stretch"):
                    st.session_state["selected_history_id"] = item["id"]
                    st.session_state["active_page"] = "history"
                    st.rerun()
