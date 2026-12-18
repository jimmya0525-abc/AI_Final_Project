"""Stage 2 UI: 5-question tailored voice mock interview with smart single follow-up & text fallback."""

from __future__ import annotations

import hashlib

import streamlit as st

from src.config import NUM_QUESTIONS
from src.models.schemas import (
    EvaluationPayload,
    FollowUpDecision,
    HistoryRecord,
    QuestionBank,
    ResumeReport,
)
from src.prompts.evaluation import build_evaluation_prompts
from src.prompts.interview import (
    build_followup_decision_prompts,
    build_question_generation_prompts,
)
from src.services.interview_engine import InterviewEngine, build_interview_result
from src.services.llm_service import LLMService, LLMServiceError
from src.services.storage import HistoryStorage
from src.services.stt_service import STTError, STTService
from src.services.tts_service import TTSError, synthesize_speech


def _ensure_tts_audio(prompt_text: str, language: str) -> None:
    """Synthesize and render interviewer voice (cached in session_state to prevent rerun waste)."""
    try:
        audio_bytes = synthesize_speech(
            text=prompt_text,
            language=language,
            cache=st.session_state["tts_cache"],
        )
        st.audio(audio_bytes, format="audio/mp3")
    except TTSError as exc:
        st.warning(str(exc))


def _submit_answer_to_engine(
    engine: InterviewEngine,
    answer_text: str,
    input_mode: str,
    audio_seconds: float,
    language: str,
    persona: str,
) -> None:
    """Submit either a main answer (with smart 1-time follow-up check) or a follow-up answer."""
    if not answer_text.strip():
        st.warning("請先錄製語音或輸入回答內容再提交。")
        return

    if engine.phase == "awaiting_followup":
        transition = engine.submit_followup_answer(
            answer=answer_text,
            input_mode=input_mode,  # type: ignore[arg-type]
            audio_seconds=audio_seconds,
        )
        if transition.completed_interview:
            st.toast("5 題實戰面試已全部完成！", icon="🎉")
        else:
            st.toast("已記錄追問回答，進入下一道主考題。", icon="➡️")
        st.rerun()
        return

    # Main answer -> call lean follow-up decider (only 1 short LLM call)
    api_key = st.session_state.get("effective_api_key", "")
    llm = LLMService(
        api_key=api_key,
        model=st.session_state.get("llm_model"),
        usage_tracker=st.session_state["token_usage"],
    )

    def _decide_followup(question, ans_str: str) -> FollowUpDecision:
        sys_p, usr_p = build_followup_decision_prompts(
            question=question,
            answer=ans_str,
            language=language,
            persona=persona,
        )
        return llm.generate_structured(
            system_prompt=sys_p,
            user_prompt=usr_p,
            response_model=FollowUpDecision,
            max_tokens=1000,
            temperature=0.2,
        )

    with st.spinner("面試官正在評估您的回答深度..."):
        try:
            transition = engine.submit_main_answer(
                answer=answer_text,
                input_mode=input_mode,  # type: ignore[arg-type]
                audio_seconds=audio_seconds,
                followup_decider=_decide_followup,
            )
        except LLMServiceError as exc:
            st.error(f"追問判定失敗：{exc}（已改為直接推進至下一題，不中斷面試）")
            engine.submit_main_answer(
                answer=answer_text,
                input_mode=input_mode,  # type: ignore[arg-type]
                audio_seconds=audio_seconds,
                followup_decider=None,
            )
            st.rerun()
            return

    if transition.triggered_followup:
        st.toast("面試官針對回答細節提出追問（每題上限 1 次）！", icon="⚡")
    elif transition.completed_interview:
        st.toast("5 題實戰面試已全部完成！", icon="🎉")
    else:
        st.toast("回答具體清晰，直接進入下一題！", icon="✅")
    st.rerun()


def render_stage2_page(storage: HistoryStorage, stt_model: str) -> None:
    """Render Stage 2 live voice mock interview flow."""
    st.header("2️⃣ 階段二：實戰語音面試 (Live Mock Interview)")
    language = st.session_state.get("language", "zh-TW")
    persona = st.session_state.get("persona", "strict")
    api_key = st.session_state.get("effective_api_key", "")

    resume_report: ResumeReport | None = st.session_state.get("resume_report")
    if resume_report is None:
        st.info("請先完成「階段一：履歷健檢」，系統才能根據您的履歷弱點與目標 JD 生成 5 題客製化考題。")
        if st.button("前往階段一：履歷健檢", type="primary"):
            st.session_state["active_page"] = "stage1"
            st.rerun()
        return

    engine: InterviewEngine | None = st.session_state.get("interview_engine")

    # Step 2A: Generate 5 tailored questions in ONE quota-efficient call
    if engine is None:
        st.subheader(f"準備開始面試：{resume_report.target_role_summary}")
        with st.container(border=True):
            st.markdown("**本次面試將優先針對以下履歷盲點出題（共 5 題，每題最多 1 次動態追問）：**")
            for w in resume_report.weaknesses_and_gaps or ["一般職位適配與專案深挖"]:
                st.markdown(f"- {w}")

        if st.button(
            f"🚀 生成 {NUM_QUESTIONS} 題客製化題庫並開始面試（消耗 1 次 LLM 呼叫）",
            type="primary",
            width="stretch",
        ):
            if not api_key:
                st.error("請先設定 `GROQ_API_KEY`。")
                return
            llm = LLMService(
                api_key=api_key,
                model=st.session_state.get("llm_model"),
                usage_tracker=st.session_state["token_usage"],
            )
            sys_p, usr_p = build_question_generation_prompts(
                jd_text=st.session_state.get("jd_input_text", ""),
                resume_text=st.session_state.get("resume_text", ""),
                weaknesses=resume_report.weaknesses_and_gaps,
                language=language,
                persona=persona,
                num_questions=NUM_QUESTIONS,
            )
            with st.spinner("AI 面試官正在量身設計 5 題專屬面試考題..."):
                try:
                    bank = llm.generate_structured(
                        system_prompt=sys_p,
                        user_prompt=usr_p,
                        response_model=QuestionBank,
                        max_tokens=3000,
                        temperature=0.35,
                    )
                    if not bank.questions:
                        st.error("題庫生成為空，請重試。")
                        return
                    questions = bank.questions[:NUM_QUESTIONS]
                    # Normalize sequential IDs 1..N
                    normalized = [
                        q.model_copy(update={"id": idx})
                        for idx, q in enumerate(questions, start=1)
                    ]
                    st.session_state["interview_engine"] = InterviewEngine(normalized)
                    st.session_state["interview_result"] = None
                    st.rerun()
                except LLMServiceError as exc:
                    st.error(str(exc))
        return

    # Step 2B: Interview completed -> run batched Stage 3 STAR evaluation
    if engine.is_completed:
        st.success("🎉 您已完成全部實戰面試題目！")
        with st.expander("檢視本次作答逐字稿摘要", expanded=False):
            for t in engine.completed_turns:
                st.markdown(f"**Q{t.question_id}. {t.question_text}**")
                st.write(f"主回答（{t.main_input_mode}）：{t.main_answer or '（已跳過）'}")
                if t.followup_question:
                    st.write(f"追問：{t.followup_question}")
                    fu = "（已跳過）" if t.followup_skipped else (t.followup_answer or "（未作答）")
                    st.write(f"追問回答：{fu}")
                st.divider()

        col_eval, col_restart = st.columns([2, 1])
        with col_eval:
            if st.button(
                "📊 生成 STAR 綜合檢討報告（1 次批次 LLM 呼叫最省額度）",
                type="primary",
                width="stretch",
            ):
                if not api_key:
                    st.error("請先設定 `GROQ_API_KEY`。")
                    return
                llm = LLMService(
                    api_key=api_key,
                    model=st.session_state.get("llm_model"),
                    usage_tracker=st.session_state["token_usage"],
                )
                sys_p, usr_p = build_evaluation_prompts(
                    role_summary=resume_report.target_role_summary,
                    turns=engine.completed_turns,
                    language=language,
                    persona=persona,
                )
                with st.spinner("正在進行 STAR 架構拆解、語速分析與優化範例生成..."):
                    try:
                        payload = llm.generate_structured(
                            system_prompt=sys_p,
                            user_prompt=usr_p,
                            response_model=EvaluationPayload,
                            max_tokens=5500,
                            temperature=0.25,
                        )
                        result = build_interview_result(
                            payload=payload,
                            turns=engine.completed_turns,
                            language=language,
                        )
                        st.session_state["interview_result"] = result

                        # Save / update local SQLite history record
                        record = HistoryRecord(
                            id=st.session_state.get("current_record_id"),
                            language=language,
                            persona=persona,
                            target_role_summary=resume_report.target_role_summary,
                            jd_text=st.session_state.get("jd_input_text", ""),
                            resume_filename=st.session_state.get("resume_filename", ""),
                            match_score=resume_report.match_score,
                            overall_interview_score=result.overall_score,
                            resume_report=resume_report,
                            turns=engine.completed_turns,
                            interview_result=result,
                        )
                        saved_id = storage.save_record(record)
                        st.session_state["current_record_id"] = saved_id
                        st.session_state["active_page"] = "stage3"
                        st.toast("綜合檢討報告已生成並儲存至本機 SQLite！", icon="✅")
                        st.rerun()
                    except LLMServiceError as exc:
                        st.error(str(exc))

        with col_restart:
            if st.button("🔄 重新生成題庫重練", width="stretch"):
                st.session_state["interview_engine"] = None
                st.session_state["interview_result"] = None
                st.rerun()
        return

    # Step 2C: Active Question / Follow-Up Loop
    question = engine.current_question
    assert question is not None
    q_num = engine.current_index + 1
    total_q = engine.total_questions

    st.progress(engine.current_index / float(total_q))
    badge_cols = st.columns([2, 1.5, 1.5])
    badge_cols[0].markdown(f"### 第 {q_num} / {total_q} 題 ｜ `{question.category}`")
    if engine.phase == "awaiting_followup":
        badge_cols[1].warning("⚡ 智慧動態追問（1/1）")
    else:
        badge_cols[1].info("🎙️ 主考題作答中")

    with badge_cols[2]:
        if engine.phase == "awaiting_followup":
            if st.button("⏭️ 跳過追問／前往下一題", width="stretch"):
                engine.skip_followup()
                st.rerun()
        else:
            if st.button("⏭️ 跳過本題", width="stretch"):
                engine.skip_current_question()
                st.rerun()

    # Interviewer Prompt Card
    prompt_text = engine.current_prompt_text
    with st.container(border=True):
        if engine.phase == "awaiting_followup":
            st.markdown("#### ⚡ 面試官追問：")
            st.markdown(f"### {prompt_text}")
            if engine.active_followup_reason:
                st.caption(f"追問原因：{engine.active_followup_reason}")
        else:
            st.markdown("#### 🗣️ 面試官提問：")
            st.markdown(f"### {prompt_text}")
            if question.target_weakness:
                with st.expander("查看本題鎖定的履歷弱點（練習提示）", expanded=False):
                    st.write(f"**考察目標**：{question.target_weakness}")
                    if question.expected_points:
                        st.write("**建議涵蓋要點**：")
                        for pt in question.expected_points:
                            st.markdown(f"- {pt}")

        st.markdown("**🔊 聆聽題目語音（gTTS 已快取不重複合成）**")
        _ensure_tts_audio(prompt_text, language=language)

    # Dual Answer Mode (Voice primary + Text fallback)
    turn_key = f"q{question.id}_{engine.phase}"
    mode_choice = st.radio(
        "選擇作答方式",
        options=["audio", "text"],
        format_func=lambda m: (
            "🎙️ 語音錄音回答（Groq Whisper 轉錄，會計算語速）"
            if m == "audio"
            else "⌨️ 文字備援輸入（麥克風異常或吵雜環境適用，不計語速）"
        ),
        horizontal=True,
        key=f"mode_{turn_key}",
    )

    if mode_choice == "audio":
        audio_file = st.audio_input(
            "點擊麥克風開始錄音，完成後再次點擊停止",
            key=f"rec_{turn_key}",
        )
        if audio_file is not None:
            raw_audio = audio_file.getvalue()
            audio_sig = hashlib.sha256(raw_audio).hexdigest()[:16]
            transcript_state_key = f"stt_res_{turn_key}_{audio_sig}"

            if transcript_state_key not in st.session_state:
                if not api_key:
                    st.error("請先設定 `GROQ_API_KEY` 以使用 Whisper 語音轉文字。")
                else:
                    stt = STTService(api_key=api_key, model=stt_model)
                    with st.spinner("正在透過 Groq Whisper 轉錄您的回答..."):
                        try:
                            res = stt.transcribe(
                                audio_bytes=raw_audio,
                                language=language,
                                filename=getattr(audio_file, "name", "answer.wav") or "answer.wav",
                                cache=st.session_state["stt_cache"],
                            )
                            st.session_state[transcript_state_key] = res
                        except STTError as exc:
                            st.error(str(exc))

            stt_res = st.session_state.get(transcript_state_key)
            if stt_res is not None:
                st.caption(f"✅ 轉錄完成｜有效錄音時長：`{stt_res.duration_seconds:.1f} 秒`")
                edited_transcript = st.text_area(
                    "逐字稿確認（如專有名詞有誤可微調後再提交）",
                    value=stt_res.text,
                    height=130,
                    key=f"edit_{transcript_state_key}",
                )
                if st.button(
                    "✅ 確認並提交語音回答",
                    type="primary",
                    width="stretch",
                    key=f"submit_audio_{turn_key}",
                ):
                    _submit_answer_to_engine(
                        engine=engine,
                        answer_text=edited_transcript,
                        input_mode="audio",
                        audio_seconds=stt_res.duration_seconds,
                        language=language,
                        persona=persona,
                    )
    else:
        text_answer = st.text_area(
            "請輸入您的回答（文字備援模式）",
            height=150,
            placeholder="建議依照 STAR 原則（情境、任務、行動、量化結果）組織您的回答...",
            key=f"text_ans_{turn_key}",
        )
        if st.button(
            "✅ 提交文字回答",
            type="primary",
            width="stretch",
            key=f"submit_text_{turn_key}",
        ):
            _submit_answer_to_engine(
                engine=engine,
                answer_text=text_answer,
                input_mode="text",
                audio_seconds=0.0,
                language=language,
                persona=persona,
            )

    # Progress log of already answered questions
    if engine.completed_turns:
        with st.expander(f"已完成題目紀錄（{len(engine.completed_turns)} 題）", expanded=False):
            for prev in engine.completed_turns:
                st.markdown(f"**Q{prev.question_id}. {prev.question_text}**")
                st.caption(
                    f"模式：{prev.main_input_mode} ｜ 回答：{prev.main_answer[:120] or '（略過）'}"
                )
