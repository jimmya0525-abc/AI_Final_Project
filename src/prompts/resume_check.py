"""Stage 1 prompt templates: JD vs. Resume cross-comparison analysis."""

from __future__ import annotations

from src.config import MAX_JD_CHARS, MAX_RESUME_CHARS

_PERSONA_GUIDANCE = {
    "strict": {
        "zh-TW": "你是一位嚴格但具建設性的資深面試官，直接指出履歷破綻、缺乏數據的宣稱與技能缺口，並給予務實具體的修改建議。",
        "en": "You are a strict yet constructive senior hiring manager. Directly call out resume gaps, unquantified claims, and missing skills with practical fixes.",
    },
    "supportive": {
        "zh-TW": "你是一位友善且具引導性的職涯顧問兼面試官，先肯定亮點，再以溫和具體的方式指出可補強之處。",
        "en": "You are a supportive career coach and interviewer. Highlight strengths first, then give encouraging, actionable improvement tips.",
    },
    "pressure": {
        "zh-TW": "你是一位頂尖科技公司的高標準 Bar-Raiser 主管，用最挑剔的標準審查履歷中的每個模糊描述與缺乏佐證的成果。",
        "en": "You are a bar-raiser interviewer at a top tech company. Scrutinize every vague claim, weak metric, and skill gap ruthlessly yet professionally.",
    },
}


def build_resume_check_prompts(
    jd_text: str,
    resume_text: str,
    language: str = "zh-TW",
    persona: str = "strict",
) -> tuple[str, str]:
    """Build compact, quota-friendly prompts for Stage 1 resume health check."""
    lang_key = "en" if language == "en" else "zh-TW"
    persona_text = _PERSONA_GUIDANCE.get(persona, _PERSONA_GUIDANCE["strict"])[lang_key]

    lang_rule = (
        "Output all field values in natural English."
        if lang_key == "en"
        else "所有欄位文字請使用自然流暢的繁體中文（保留英文技術專有名詞）。"
    )

    system_prompt = (
        f"{persona_text}\n"
        f"{lang_rule}\n"
        "Compare the candidate's resume against the target Job Description (JD) and return ONLY a valid JSON object with this exact schema:\n"
        "{\n"
        '  "target_role_summary": "concise role title (<= 20 chars)",\n'
        '  "match_score": 0-100 integer,\n'
        '  "strengths": ["3-4 concise strengths aligned to JD"],\n'
        '  "missing_keywords": ["4-8 key skills/keywords required by JD but absent in resume"],\n'
        '  "weaknesses_and_gaps": ["3-5 resume blind spots, vague claims lacking metrics, or logic gaps"],\n'
        '  "rewrite_suggestions": [\n'
        '    {"original_issue": "brief quote/issue from resume", "suggestion": "concrete improved rewrite direction"}\n'
        "  ]\n"
        "}\n"
        "Keep rewrite_suggestions to 3-4 high-impact items. Be concise and specific."
    )

    trimmed_jd = jd_text.strip()[:MAX_JD_CHARS]
    trimmed_resume = resume_text.strip()[:MAX_RESUME_CHARS]

    user_prompt = (
        f"### TARGET JD\n{trimmed_jd}\n\n"
        f"### CANDIDATE RESUME\n{trimmed_resume}"
    )
    return system_prompt, user_prompt
