# 🎯 沉浸式 AI 模擬面試官與履歷健檢

> 🚀 **線上互動體驗連結（公開版）**：https://jimmya0525-abc-ai-final-project-app-kvamtf.streamlit.app/  
> *(開啟後於左側側邊欄填入你的 Groq API Key 即可立即體驗完整履歷健檢、動態面試與 STAR 評分！)*

本專案為結合 **JD 履歷健檢**、**低延遲語音模擬面試** 與 **STAR 原則量化評分** 的單體 Python Web 應用（Streamlit）。

---

## ✨ 核心功能

### 階段一：履歷健檢 (Resume Health Check)
- 上傳個人 PDF 履歷（`pypdf` 本機解析，內建掃描版 PDF 與超長字數防呆）並輸入目標職缺描述（JD）。
- 透過 **Groq API（Llama 3 70B 系列）** 進行交叉比對，輸出結構化 JSON 報告：
  - JD 匹配度評分（0–100）
  - 缺失關鍵字標記（Missing Keywords）
  - 履歷亮點與破綻盲點（自動串接至階段二出題）
  - 具體段落改寫建議
- 支援一鍵匯出 Markdown（`.md`）與繁體中文無亂碼 PDF（`.pdf`）報告。

### 階段二：實戰語音面試 (Live Voice Mock Interview)
- **客製化 5 題題庫**：單次 LLM 呼叫生成 5 題針對履歷弱點與 JD 的專屬考題。
- **語音互動與文字備援**：
  - 使用 `gTTS` 記憶體串流朗讀題目（快取於 `st.session_state`，防重跑重複合成）。
  - 使用 Streamlit 原生 `st.audio_input` 錄音並送交 **Groq Whisper (`whisper-large-v3-turbo`)** 轉錄逐字稿，同時精準計算錄音時長。
  - 隨時可切換「文字備援輸入」因應麥克風異常或 Demo 現場吵雜（文字作答不誤算語速）。
- **智慧動態追問（每題上限 1 次）**：若回答缺乏策略或數據佐證，自動提出 1 題具針對性的語音追問，並提供「跳過追問／前往下一題」逃生按鈕。

### 階段三：綜合檢討面板、本機歷史與報告匯出
- **單次批次 STAR 評分**：合併 5 題問答一次呼叫 LLM，大幅節省免費額度。
- **視覺化檢討**：6 維度 Plotly 雷達圖（S/T/A/R + 邏輯 + 語氣）、各題得分對照圖、語速分析（繁中 CPM 180–260／英文 WPM 120–160）、邏輯盲點與 STAR 優化參考範例。
- **延伸體驗**：側邊欄支援繁中／英文切換、面試官風格切換（嚴格但具建設性／友善引導／高壓深度追問）、即時 Token 額度監控，以及本機 SQLite 歷史紀錄檢視與重新匯出。

---

## 🚀 快速開始（Windows PowerShell）

### 1. 建立並啟用虛擬環境
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. 設定環境變數 (`.env`)
複製範本檔案並填入你的 [Groq API Key](https://console.groq.com/keys)：
```powershell
Copy-Item .env.example .env
```
編輯 `.env`：
```env
GROQ_API_KEY=gsk_你的實際金鑰
GROQ_LLM_MODEL=openai/gpt-oss-120b
GROQ_STT_MODEL=whisper-large-v3-turbo
DB_PATH=data/interview_history.db
```
> **提示**：你也可以不編輯 `.env`，啟動後直接在網頁左側側邊欄（Sidebar）貼上臨時 Session API Key，並可一鍵切換為 `openai/gpt-oss-20b`（省額度）或 `qwen/qwen3.8-27b`（繁中優異）。

### 3. 啟動應用
```powershell
streamlit run app.py
```

---

## ☁️ 雲端部署（Streamlit Community Cloud）
本專案已內建 `packages.txt`（自動安裝 Linux 繁體中文字型 `fonts-noto-cjk`）並支援 `st.secrets`：
1. 至 [Streamlit Community Cloud](https://share.streamlit.io/) 連接本 GitHub Repository，主程式選填 `app.py`。
2. 在 **Advanced settings → Secrets** 加入：
   ```toml
   GROQ_API_KEY = "gsk_你的實際金鑰"
   GROQ_LLM_MODEL = "openai/gpt-oss-120b"
   GROQ_STT_MODEL = "whisper-large-v3-turbo"
   ```
   （即使不預設 Secrets，訪客亦可直接於網頁側邊欄貼上自己的 Groq API Key 進行體驗。）

---

## 🧪 執行離線單元測試

所有單元測試皆已 Mock 外部 API，不消耗任何 Groq 額度：
```powershell
pytest
```

---

## 💡 節省 Groq 免費額度設計重點
1. **合併呼叫**：階段二 5 題生成僅需 1 次 LLM 呼叫；階段三 5 題 STAR 評分批次整合為 1 次 LLM 呼叫。
2. **精簡上下文**：智慧追問判定僅傳入當前單題與當題回答，不重複傳送整份履歷與歷史對話。
3. **重跑防呆快取**：PDF 解析、gTTS 音訊與 Whisper 轉錄結果皆以內容雜湊快取於 `st.session_state`，避免 Streamlit 重跑重複消耗額度。
4. **即時額度監控**：側邊欄即時顯示本次 Session 的 LLM 呼叫次數與累計 Token 用量。
