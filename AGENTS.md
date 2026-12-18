# AGENTS.md — 沉浸式 AI 模擬面試官與履歷健檢

本文件為「沉浸式 AI 模擬面試官與履歷健檢」期末專案的架構規格與 AI Agent 開發指南。所有參與本專案開發、重構或除錯的 Agent 與開發者，請務必遵循本文件的技術選型、流程規格、目錄分層與測試標準。

---

## 1. 專案總覽 (Project Overview)

### 1.1 專案目標
針對求職者實戰經驗不足與履歷盲點，打造一套以**本地端 Demo 展示**為目標的單體 Web 應用。系統扮演預設為「嚴格但具建設性」（並可切換風格）的 AI 面試官，完整串聯兩大核心階段：

1. **階段一：履歷健檢 (Resume Health Check)**
   - 流程：`輸入目標 JD` + `上傳 PDF 履歷` → `文本解析 (pypdf)` → `LLM 交叉比對分析 (Llama 3 70B)` → `履歷優化建議報告`
   - 產出：JD 匹配度評分、缺失關鍵字標記、履歷盲點診斷與具體修改方向。
2. **階段二：實戰面試與綜合檢討 (Live Mock Interview & STAR Review)**
   - 流程：`LLM 提取履歷弱點` → `生成客製化題庫 (5 題)` → `語音提問 (gTTS)` → `使用者語音回答 (含文字備援)` → `Groq Whisper STT 轉文字` → `智慧動態追問 (每題最多 1 次)` → `LLM 邏輯與 STAR 架構分析` → `綜合檢討面板 (語速、語氣、邏輯盲點、STAR 評分、建議範例)`
   - 延伸功能：本機 SQLite 歷史紀錄保存、中／英文面試模式切換、面試官風格切換、完整報告匯出（Markdown / PDF）。

---

## 2. 技術棧與外部服務 (Tech Stack)

| 元件 | 選用技術 / 套件 | 備註與實作要求 |
| :--- | :--- | :--- |
| **語言與環境** | Python 3.10+ | 建議使用 `venv` 隔離相依套件 |
| **應用框架 / UI** | **Streamlit** | 單體應用；使用原生 `st.audio_input` 錄音、`st.audio` 播放語音、`plotly` 呈現評分圖表 |
| **核心 LLM** | **Groq API — Llama 3 70B 系列** | 透過 `.env` 的 `GROQ_LLM_MODEL` 設定（預設使用 Groq 當前可用的 Llama 3 70B 模型，如 `llama-3.3-70b-versatile`），**禁止將模型 ID 寫死於業務邏輯中** |
| **語音轉文字 (STT)** | **Groq Whisper API** | 與 LLM 共用同一把 `GROQ_API_KEY`，透過 `GROQ_STT_MODEL` 設定（預設 `whisper-large-v3-turbo`）以確保低延遲 |
| **文字轉語音 (TTS)** | **gTTS** (`gTTS`) | 免費免金鑰；輸出至記憶體 `io.BytesIO` 供 Streamlit 播放，避免於磁碟殘留大量暫存 `.mp3` 檔 |
| **PDF 履歷解析** | **pypdf** (`pypdf` / 相容 `PyPDF2`) | 純本機解析、免額外 API 金鑰；建議保留抽象介面以便未來替換 `LlamaParse` |
| **資料結構驗證** | **Pydantic v2** | 強制驗證 LLM 回傳之 JSON 結構，避免前端解析失敗 |
| **本機歷史儲存** | **SQLite** (`sqlite3`) | 單一本機檔案（預設 `data/interview_history.db`），免帳號登入即可查閱歷史健檢與面試紀錄 |
| **報告匯出** | **Markdown + PDF** | 支援 `.md` 與 `.pdf` 下載；PDF 產出須正確處理**繁體中文字體**（如載入系統中文字型或內附開源字型），避免出現方塊亂碼 |
| **測試工具** | **pytest** | 針對核心邏輯與狀態機撰寫單元測試（Mock 外部 API） |

---

## 3. 建議目錄結構與模組分層 (Architecture)

嚴禁將所有 Prompt、API 呼叫、資料庫操作與畫面元件堆疊在單一 `app.py` 檔案中。請遵循以下分層結構：

```text
.
├── AGENTS.md                   # 本專案開發規範與 AI Agent 指南
├── README.md                   # 專案簡介、安裝與啟動步驟
├── requirements.txt            # Python 套件相依清單
├── .env.example                # 環境變數範本（不含真實金鑰）
├── .gitignore                  # 忽略 .env, venv, __pycache__, data/*.db 等
├── app.py                      # Streamlit 進入點、頁面路由與全域 Session State 初始化
├── src/
│   ├── config.py               # 載入 .env 設定與預設常數
│   ├── models/
│   │   └── schemas.py          # Pydantic 模型：ResumeReport, InterviewQuestion, TurnRecord, StarScore, InterviewResult
│   ├── prompts/
│   │   ├── resume_check.py     # 階段一：JD 與履歷交叉比對 Prompt 模板
│   │   ├── interview.py        # 階段二：弱點提取、5 題生成、智慧追問 Prompt 模板
│   │   └── evaluation.py       # STAR 拆解評分、語氣/邏輯盲點與優化範例 Prompt 模板
│   ├── services/
│   │   ├── pdf_parser.py       # PDF 文本擷取、清理與防呆檢查
│   │   ├── llm_service.py      # Groq Chat Completion 封裝、JSON Mode 解析與重試機制
│   │   ├── stt_service.py      # Groq Whisper 音訊轉錄與音訊秒數讀取
│   │   ├── tts_service.py      # gTTS 語音合成（依語言切換 zh-tw / en，回傳 bytes）
│   │   ├── interview_engine.py # 面試流程狀態機（5 題主問題 + 每題最多 1 次智慧追問控制）
│   │   ├── analytics.py        # 語速計算（中文 CPM / 英文 WPM）、基本表達統計
│   │   ├── storage.py          # SQLite 資料庫初始化與歷史紀錄 CRUD
│   │   └── exporter.py         # 履歷報告與 STAR 面試報告之 Markdown / PDF 匯出器
│   └── ui/
│       ├── sidebar.py          # 側邊欄：語言切換、面試官風格、API 狀態與歷史紀錄選單
│       ├── stage1_resume.py    # 階段一：JD 輸入、PDF 上傳與健檢報告呈現
│       ├── stage2_interview.py # 階段二：5 題語音面試互動、錄音元件與文字備援輸入
│       ├── stage3_dashboard.py # 綜合檢討面板（雷達圖、語速、STAR 拆解、範例對照與匯出）
│       └── history_view.py     # 歷史紀錄檢視與重新匯出頁面
└── tests/
    ├── test_pdf_parser.py
    ├── test_analytics.py
    ├── test_interview_engine.py
    ├── test_storage.py
    └── test_exporter.py
```

---

## 4. 核心功能規格 (Functional Specifications)

### 4.1 全域設定（Sidebar）
- **面試語言切換**：支援 `繁體中文 (zh-TW)` 與 `English (en)`。切換後須同步影響：
  1. LLM Prompt 的輸出語系（繁體中文模式須自然支援英文專有名詞）。
  2. Groq Whisper 的語言提示參數（`zh` / `en`）。
  3. `gTTS` 的發音語系（`zh-tw` / `en`）。
- **面試官風格／嚴格度切換**：
  - 預設：`嚴格但具建設性 (strict)` — 精準指出履歷破綻與回答盲點，給出務實改善方向。
  - 選配：`友善引導 (supportive)` — 鼓勵式提問，適合新手建立信心。
  - 選配：`高壓深度追問 (pressure)` — 模擬頂尖科技業或資深主管的尖銳追問。
- **歷史紀錄存取**：側邊欄可瀏覽並載入儲存在本機 SQLite 的過往紀錄（含時間、目標職稱摘要、綜合分數），支援檢視與刪除。

### 4.2 階段一：履歷健檢 (Resume Health Check)
- **輸入**：
  - 目標職缺描述（JD）文字輸入框。
  - 個人 PDF 履歷上傳器（限制 `.pdf`，驗證檔案大小與可擷取文字）。
- **核心分析（LLM 輸出須為結構化 JSON）**：
  - `match_score` (0–100)：JD 與履歷整體契合度分數。
  - `strengths`：履歷中符合 JD 的亮點。
  - `missing_keywords`：JD 要求但履歷缺失的關鍵技能／關鍵字清單。
  - `weaknesses_and_gaps`：履歷中的破綻、模糊宣稱（如無數據支撐的成果）或邏輯斷層（此欄位將直接餵給階段二出題）。
  - `rewrite_suggestions`：具體段落修改建議（包含原句問題與建議改寫方向）。
- **銜接設計**：完成分析後自動提供「進入階段二：開始實戰模擬面試」按鈕，並支援直接匯出履歷健檢報告。

### 4.3 階段二：實戰語音面試 (Live Voice Mock Interview)
- **客製化出題**：
  - 根據履歷內容、目標 JD 與階段一提取的弱點，一次生成 **5 題專屬考題**（每題含 `id`, `category`, `question_text`, `target_weakness`, `expected_points`）。
- **單題語音互動流程**：
  1. 透過 `gTTS` 合成當前題目語音並於前端播放，同時顯示題目文字與作答進度（如 `第 1 / 5 題`）。
  2. **雙模式作答**：
     - **主要模式（語音）**：透過 `st.audio_input` 錄製回答 → 呼叫 Groq Whisper 轉錄為逐字稿，並計算音訊實際長度（秒）。
     - **備援模式（文字）**：隨時允許使用者改用文字框輸入回答（因應麥克風權限異常或現場 Demo 環境吵雜），文字作答須標註 `input_mode="text"`，不誤算語速。
  3. **智慧動態追問機制（上限嚴格控制）**：
     - 使用者提交主考題回答後，由 LLM 評估回答是否具體、是否有數據或方法論佐證（例如：使用者說「提升 20% 效率」但未交代策略，則追問「你提到提升了 20% 效率，具體是用了什麼策略？」）。
     - 若判斷「需要追問」且該題尚未追問過 → 生成 1 題追問並以語音提問，等待使用者回覆。
     - 若判斷「細節已足夠」或「該題已追問達 1 次上限」 → 直接進入下一道主考題。
     - **強制逃生口**：UI 必須隨時提供「跳過追問／前往下一題」按鈕，避免 Demo 時卡關。

### 4.4 階段三（面試結算）：綜合檢討面板與報告匯出
- **量化指標與 STAR 架構分析**：
  - 逐題拆解使用者回答（合併主回答與追問回答）在 **S (Situation)、T (Task)、A (Action)、R (Result)** 四個維度的完整度與評分（0–100 或 1–5 分制，前後端須統一）。
  - **語速分析**：依據 Whisper 逐字稿字數／詞數與有效音訊時長計算：
    - 繁體中文：計算 **CPM（字／分鐘）**（參考舒適區間約 180–260 字／分）。
    - 英文：計算 **WPM（詞／分鐘）**（參考舒適區間約 120–160 詞／分）。
    - 純文字備援作答時，標示為「N/A（文字備援模式）」。
  - **語氣與邏輯盲點**：評估表達自信度、條理性、贅字與邏輯漏洞，給予量化分數與具體說明。
  - **建議範例**：為每一題產出符合 STAR 原則的「優化後參考回答範例」，方便使用者對照學習。
- **視覺化面板**：
  - 總分卡片、STAR + 邏輯／語氣多維度雷達圖、各題得分與語速對照表、可展開的逐題逐字稿與 STAR 優化對照。
- **儲存與匯出**：
  - 面試結算完成後自動寫入 SQLite 歷史紀錄。
  - 提供一鍵下載 **Markdown (`.md`)** 與 **PDF (`.pdf`)** 完整報告（包含階段一履歷健檢摘要 + 階段二面試總評與逐題 STAR 建議）。

---

## 5. 環境變數與安全規範 (Configuration & Security)

請在專案根目錄維護 `.env.example`，實際金鑰僅存於本機 `.env`（絕不提交至 Git）：

```env
GROQ_API_KEY=your_groq_api_key_here
GROQ_LLM_MODEL=llama-3.3-70b-versatile
GROQ_STT_MODEL=whisper-large-v3-turbo
DB_PATH=data/interview_history.db
```

- 啟動應用時若未設定 `GROQ_API_KEY`，須在 Streamlit 介面顯示清楚的設定提醒（並可選擇性允許於側邊欄暫時輸入 Session 級金鑰方便 Demo），不可直接拋出未處理的例外崩潰。
- `.gitignore` 必含：`.env`, `.venv/`, `venv/`, `__pycache__/`, `*.pyc`, `data/*.db`, `*.mp3`, `*.wav`。

---

## 6. 穩定性、狀態管理與防呆要求 (Reliability Rules)

1. **防範 Streamlit 重跑 (Rerun) 濫用 API**：
   - 所有跨互動狀態（解析後的履歷文本、階段一報告、5 題題庫、當前題號、追問旗標、已產生的 TTS `bytes` 快取、逐題回答紀錄與最終 STAR 報告）皆須存放於 `st.session_state`。
   - 同一題目的 TTS 音訊只應合成一次並快取於 `st.session_state`，不可在每次按鈕點擊重跑時重複呼叫 `gTTS`。
2. **LLM 結構化輸出防護**：
   - 使用 Groq JSON Mode 並以 Pydantic 解析驗證；若 LLM 回傳格式異常，應具備至少 1 次自動修復／重試與優雅降級錯誤提示。
3. **輸入邊界處理**：
   - **掃描版／空白 PDF**：若 `pypdf` 擷取出的有效文字為空或過短（如 < 30 字），明確提示使用者該 PDF 可能為純圖片掃描檔，請改上傳可選取文字之 PDF。
   - **過長履歷／JD**：設定合理字元上限與截斷提醒，避免超出 Token 限制。
   - **空白或過短錄音**：錄音小於 1 秒或轉錄結果為空時，提示使用者重新錄音或切換至文字備援模式。
   - **API 限流 (HTTP 429)**：對 Groq 請求實作退避重試（exponential backoff），失敗時顯示友善重試提示。
4. **PDF 中文匯出防亂碼**：
   - 產生 PDF 報告時必須明確載入支援繁體中文的 TrueType 字型（Windows 可優先嘗試系統內建 `msjh.ttc` / `kaiu.ttf` 或專案內建 Noto Sans TC），禁止使用僅支援 ASCII 的預設字型（如 Helvetica）輸出中文。

---

## 7. 開發與測試規範 (Engineering & Testing Standards)

- **程式碼品質**：
  - 全面使用 Python Type Hints，函式保持短小單一職責。
  - Prompt 文字集中於 `src/prompts/` 管理，使用具名參數渲染，禁止散落在 `src/ui/` 中。
  - UI 層（`src/ui/`）僅負責畫面呈現與操作觸發，所有業務邏輯與 API 呼叫封裝於 `src/services/`。
- **基本單元測試 (`pytest`)**：
  - 所有測試皆須**離線可執行**（對 Groq API 與 `gTTS` 使用 Mock / Stub，不可在跑測試時消耗真實 API 額度）。
  - 必測項目：
    1. `test_pdf_parser.py`：正常文字 PDF 解析、空白／損毀 PDF 防呆。
    2. `test_analytics.py`：中文 CPM 與英文 WPM 語速計算、零秒音訊與文字模式防呆。
    3. `test_interview_engine.py`：5 題主流程推進、每題最多追問 1 次上限保證、跳過追問與正常結束條件。
    4. `test_storage.py`：SQLite 建表、寫入、讀取列表、讀取單筆與刪除紀錄（使用暫存路徑或 `:memory:`）。
    5. `test_exporter.py`：Markdown 內容完整性與含繁體中文之 PDF 位元組產出驗證。
- **建議驗證指令**：
  ```powershell
  pytest
  streamlit run app.py
  ```

---

## 8. 建議實作里程碑 (Implementation Roadmap)

後續開始正式開發專案時，建議依以下順序分步實作與驗證：

1. **M1 — 專案骨架與基礎建設**：建立目錄、`requirements.txt`、`.env.example`、`.gitignore`、`src/config.py`、`src/models/schemas.py` 與 `src/services/storage.py`。
2. **M2 — 階段一（履歷健檢）**：實作 `pdf_parser.py`、`llm_service.py`、`prompts/resume_check.py` 與 `ui/stage1_resume.py`，跑通 JD + PDF → 健檢報告。
3. **M3 — 階段二（語音面試與智慧追問）**：實作 `tts_service.py`、`stt_service.py`、`interview_engine.py`、`prompts/interview.py` 與 `ui/stage2_interview.py`（含語音錄製與文字備援）。
4. **M4 — 綜合檢討面板、歷史紀錄與匯出**：實作 `analytics.py`、`prompts/evaluation.py`、`exporter.py`、`ui/stage3_dashboard.py` 與 `ui/history_view.py`。
5. **M5 — 測試與 Demo 打磨**：補齊 `tests/` 單元測試、驗證中／英文切換與面試官人設切換、撰寫完整 `README.md` 展示操作流程。

---

## 9. AI Agent 協作守則 (Agent Guidelines)

- **先讀再改**：動手修改程式碼前，先確認本文件規範與相關模組介面，維持 `ui / services / prompts / models` 清晰邊界。
- **Schema 同步**：修改 `src/models/schemas.py` 或 Prompt JSON 結構時，必須同步更新對應的 UI 元件、匯出邏輯與單元測試。
- **最小改動與驗證**：每次完成一個里程碑或修復錯誤後，務必執行 `pytest` 確認核心測試全數通過，並確認 `streamlit run app.py` 無啟動錯誤。
- **不擅自替換約定技術棧**：未經使用者同意，不得將架構改寫為其他前端框架（如 React）或引入額外付費 API（如 OpenAI API、LlamaParse、Google Cloud TTS）。
