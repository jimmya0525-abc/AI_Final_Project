"""Application configuration and constants loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

from dotenv import load_dotenv

load_dotenv()

LanguageCode = Literal["zh-TW", "en"]
PersonaCode = Literal["strict", "supportive", "pressure"]

DEFAULT_LLM_MODEL = "openai/gpt-oss-120b"
QUOTA_SAVER_LLM_MODEL = "openai/gpt-oss-20b"
DEFAULT_STT_MODEL = "whisper-large-v3-turbo"
DEFAULT_DB_PATH = "data/interview_history.db"

# Input & quota protection guardrails
MAX_RESUME_CHARS = 7500
MAX_JD_CHARS = 3500
MIN_RESUME_CHARS = 30
MIN_AUDIO_SECONDS = 1.0
MAX_PDF_SIZE_MB = 10

# Interview engine rules
NUM_QUESTIONS = 5
MAX_FOLLOWUPS_PER_QUESTION = 1

LANGUAGE_OPTIONS: dict[LanguageCode, dict[str, str]] = {
    "zh-TW": {
        "label": "繁體中文 (zh-TW)",
        "whisper_lang": "zh",
        "gtts_lang": "zh-tw",
    },
    "en": {
        "label": "English (en)",
        "whisper_lang": "en",
        "gtts_lang": "en",
    },
}

PERSONA_OPTIONS: dict[PersonaCode, dict[str, str]] = {
    "strict": {
        "label_zh": "嚴格但具建設性（預設）",
        "label_en": "Strict & Constructive (Default)",
        "desc_zh": "精準指出履歷破綻與回答盲點，語氣專業直接並給出務實改善方向。",
        "desc_en": "Directly pinpoints resume gaps and logical flaws with constructive, actionable advice.",
    },
    "supportive": {
        "label_zh": "友善引導",
        "label_en": "Supportive & Encouraging",
        "desc_zh": "以鼓勵和循序引導方式提問，協助建立回答信心與架構。",
        "desc_en": "Warm and encouraging tone that guides the candidate to articulate structured answers.",
    },
    "pressure": {
        "label_zh": "高壓深度追問",
        "label_en": "High-Pressure Deep Dive",
        "desc_zh": "模擬頂尖科技業資深主管的尖銳提問，嚴格檢視數據、權衡取捨與個人貢獻。",
        "desc_en": "Simulates a senior bar-raiser interview, probing relentlessly on metrics, trade-offs, and ownership.",
    },
}

# Suggested model presets for Sidebar (default always reads GROQ_LLM_MODEL from .env)
MODEL_PRESETS: list[tuple[str, str]] = [
    ("openai/gpt-oss-120b", "GPT-OSS 120B（Groq 現役旗艦推薦）"),
    ("qwen/qwen3.8-27b", "Qwen 3.8 27B（繁中優異／均衡）"),
    ("openai/gpt-oss-20b", "GPT-OSS 20B（省額度／測試推薦）"),
]


@dataclass(frozen=True)
class AppConfig:
    """Resolved runtime configuration."""

    groq_api_key: str
    groq_llm_model: str
    groq_stt_model: str
    db_path: str


def _get_setting(key: str, default: str = "") -> str:
    """Read setting from environment variables first, falling back to Streamlit Cloud secrets."""
    val = os.getenv(key, "").strip()
    if val:
        return val
    try:
        import streamlit as st

        if key in st.secrets:
            secret_val = str(st.secrets[key]).strip()
            if secret_val:
                return secret_val
    except Exception:
        pass
    return default


def load_config() -> AppConfig:
    """Load configuration from environment variables or Streamlit secrets with safe defaults."""
    load_dotenv(override=False)
    api_key = _get_setting("GROQ_API_KEY", "")
    if api_key == "your_groq_api_key_here":
        api_key = ""

    return AppConfig(
        groq_api_key=api_key,
        groq_llm_model=_get_setting("GROQ_LLM_MODEL", DEFAULT_LLM_MODEL)
        or DEFAULT_LLM_MODEL,
        groq_stt_model=_get_setting("GROQ_STT_MODEL", DEFAULT_STT_MODEL)
        or DEFAULT_STT_MODEL,
        db_path=_get_setting("DB_PATH", DEFAULT_DB_PATH) or DEFAULT_DB_PATH,
    )
