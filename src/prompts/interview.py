"""Stage 2 prompt templates: 5 tailored questions + smart single follow-up decision."""

from __future__ import annotations

from src.config import NUM_QUESTIONS
from src.models.schemas import InterviewQuestion

_PERSONA_STYLE = {
    "strict": {
        "zh-TW": "語氣嚴格、專業且具建設性，直擊履歷破綻與量化細節。",
        "en": "Strict, sharp, and constructive tone targeting resume gaps and measurable outcomes.",
    },
    "supportive": {
        "zh-TW": "語氣友善鼓勵，引導求職者一步步展開專案細節與貢獻。",
        "en": "Warm, encouraging tone guiding the candidate to elaborate clearly.",
    },
    "pressure": {
        "zh-TW": "語氣犀利緊湊，模擬高壓技術與主管面試，追問決策權衡與個人真實貢獻。",
        "en": "Intense bar-raiser tone probing trade-offs, edge cases, and real individual ownership.",
    },
}


def build_question_generation_prompts(
    jd_text: str,
    resume_text: str,
    weaknesses: list[str],
    language: str = "zh-TW",
    persona: str = "strict",
    num_questions: int = NUM_QUESTIONS,
) -> tuple[str, str]:
    """Generate all 5 tailored questions in a single quota-efficient LLM call."""
    lang_key = "en" if language == "en" else "zh-TW"
    style = _PERSONA_STYLE.get(persona, _PERSONA_STYLE["strict"])[lang_key]
    lang_rule = (
        "Write all questions and fields in natural spoken English."
        if lang_key == "en"
        else "所有題目與欄位請使用自然口語的繁體中文（可保留英文技術專有名詞），適合直接以語音朗讀提問。"
    )

    system_prompt = (
        f"You are an AI mock interviewer. {style}\n"
        f"{lang_rule}\n"
        f"Generate EXACTLY {num_questions} tailored interview questions targeting the candidate's resume weaknesses and the JD.\n"
        "Cover a balanced mix: resume deep-dive (unquantified claims), technical/domain capability, problem-solving, and behavioral STAR scenarios.\n"
        "Return ONLY valid JSON matching:\n"
        "{\n"
        '  "questions": [\n'
        "    {\n"
        '      "id": 1,\n'
        '      "category": "short label (e.g., 履歷深挖 / 技術實作 / 行為面試)",\n'
        '      "question_text": "clear, natural spoken question (1-2 sentences)",\n'
        '      "target_weakness": "specific resume gap or JD requirement tested",\n'
        '      "expected_points": ["2-3 concrete points expected in a strong answer"]\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    weakness_block = "\n".join(f"- {w}" for w in weaknesses[:6]) or "- General JD fit & impact verification"
    # Slice inputs to save prompt tokens while preserving key context
    user_prompt = (
        f"### EXTRACTED RESUME WEAKNESSES\n{weakness_block}\n\n"
        f"### TARGET JD (EXCERPT)\n{jd_text.strip()[:2200]}\n\n"
        f"### CANDIDATE RESUME (EXCERPT)\n{resume_text.strip()[:4500]}"
    )
    return system_prompt, user_prompt


def build_followup_decision_prompts(
    question: InterviewQuestion,
    answer: str,
    language: str = "zh-TW",
    persona: str = "strict",
) -> tuple[str, str]:
    """Ultra-lean prompt evaluating ONLY the current Q&A to decide if 1 follow-up is needed."""
    lang_key = "en" if language == "en" else "zh-TW"
    style = _PERSONA_STYLE.get(persona, _PERSONA_STYLE["strict"])[lang_key]
    lang_rule = (
        "Output reason and followup_question in natural spoken English."
        if lang_key == "en"
        else "請以自然口語的繁體中文撰寫 reason 與 followup_question（保留英文專有名詞）。"
    )

    system_prompt = (
        f"You are an AI interviewer evaluating ONE answer to decide whether to ask ONE probing follow-up.\n"
        f"{style} {lang_rule}\n"
        "Set needs_followup=true ONLY if the answer is vague, lacks concrete methodology/strategy, omits measurable results, or misses key expected points (e.g., claiming '20% faster' without explaining HOW).\n"
        "Set needs_followup=false if the answer already explains concrete actions and outcomes clearly.\n"
        "Return ONLY valid JSON:\n"
        '{"needs_followup": true/false, "reason": "1 concise sentence", "followup_question": "1 sharp spoken follow-up question (empty string if false)"}'
    )

    expected = ", ".join(question.expected_points[:3]) if question.expected_points else "concrete action and result"
    user_prompt = (
        f"Question: {question.question_text}\n"
        f"Target Weakness: {question.target_weakness}\n"
        f"Expected Points: {expected}\n"
        f"Candidate Answer: {answer.strip()[:1800]}"
    )
    return system_prompt, user_prompt
