"""Stage 3 prompt templates: batched STAR breakdown, tone/logic blind spots, and improved examples."""

from __future__ import annotations

from src.models.schemas import TurnRecord

_PERSONA_REVIEW = {
    "strict": {
        "zh-TW": "以嚴格但具建設性的評審標準給分，絕不浮誇給高分，清楚指出邏輯破綻與可落地的改寫範例。",
        "en": "Grade strictly yet constructively. Do not inflate scores; pinpoint exact logical gaps and provide strong STAR rewrites.",
    },
    "supportive": {
        "zh-TW": "以鼓勵且具指導性的口吻評析，肯定做得好的地方並具體示範如何把回答改寫得更有說服力。",
        "en": "Review encouragingly, acknowledging strengths while demonstrating concrete STAR improvements.",
    },
    "pressure": {
        "zh-TW": "以頂尖科技業資深主管標準嚴格評分，重點檢驗量化結果、個人貢獻度與邏輯嚴密性。",
        "en": "Grade with top-tier bar-raiser rigor, focusing on metrics, personal ownership, and airtight logic.",
    },
}


def build_evaluation_prompts(
    role_summary: str,
    turns: list[TurnRecord],
    language: str = "zh-TW",
    persona: str = "strict",
) -> tuple[str, str]:
    """Batch-evaluate all interview turns in ONE LLM call to dramatically reduce token usage."""
    lang_key = "en" if language == "en" else "zh-TW"
    tone_rule = _PERSONA_REVIEW.get(persona, _PERSONA_REVIEW["strict"])[lang_key]
    lang_rule = (
        "Write all textual fields in clear, professional English."
        if lang_key == "en"
        else "所有評語、盲點與建議範例皆請使用繁體中文（保留英文專有名詞）。"
    )

    system_prompt = (
        f"You are an expert interview evaluator performing STAR (Situation, Task, Action, Result) and tone/logic analysis.\n"
        f"{tone_rule}\n{lang_rule}\n"
        "Evaluate EVERY provided question_id using a unified 0-100 scoring scale (if an answer was skipped or empty, score 0-20).\n"
        "Return ONLY valid JSON matching this exact schema:\n"
        "{\n"
        '  "executive_summary": "2-3 sentence overall evaluation",\n'
        '  "top_strengths": ["2-3 key strengths"],\n'
        '  "key_improvements": ["2-4 highest-priority action items"],\n'
        '  "question_reviews": [\n'
        "    {\n"
        '      "question_id": 1,\n'
        '      "star": {\n'
        '        "situation": 0-100,\n'
        '        "task": 0-100,\n'
        '        "action": 0-100,\n'
        '        "result": 0-100,\n'
        '        "overall": 0-100,\n'
        '        "situation_comment": "brief comment",\n'
        '        "task_comment": "brief comment",\n'
        '        "action_comment": "brief comment",\n'
        '        "result_comment": "brief comment"\n'
        "      },\n"
        '      "tone_score": 0-100,\n'
        '      "logic_score": 0-100,\n'
        '      "tone_and_logic_feedback": "concise evaluation of confidence, clarity, filler words, and logic",\n'
        '      "blind_spots": ["1-3 specific logic blind spots or missing proofs"],\n'
        '      "improved_star_example": "concise polished STAR answer example the candidate can study (3-5 sentences)"\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    blocks: list[str] = [f"Target Role: {role_summary or 'Software/Tech Role'}"]
    for turn in turns:
        answer_text = turn.combined_answer.strip() or "(Candidate skipped / no answer)"
        blocks.append(
            f"---\n"
            f"question_id: {turn.question_id}\n"
            f"Category: {turn.category}\n"
            f"Question: {turn.question_text}\n"
            f"Target Weakness: {turn.target_weakness}\n"
            f"Candidate Answer:\n{answer_text[:1800]}"
        )

    user_prompt = "\n".join(blocks)
    return system_prompt, user_prompt
