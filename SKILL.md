---
name: local-rag-stack
description: 在單機上架設「完全地端、資料不外流」的 RAG 問答系統 —— Qdrant 向量庫 + 多語 sentence-transformers 嵌入 + Ollama 本地 LLM + FastAPI 串流後端。當使用者想建立 FAQ 機器人、客服問答、內部知識庫、文件語意搜尋,或提到 RAG、向量資料庫、Qdrant、Ollama、embedding、地端模型、離線 LLM、資料不能外流、不想用 OpenAI API 時,請務必使用這個 skill。即使使用者只說「想做一個能回答問題的系統」「把這些 FAQ 變成可以問的」「像 ChatGPT 但資料要留在自己機器上」而沒有講出 RAG 這個詞,也適用。也涵蓋既有 RAG 系統的除錯:檢索不準、答案亂編、模型悄悄走雲端、串流卡住。
---

# 地端 RAG 問答系統

這個 skill 的目標,是讓你在一台機器上把「一份 FAQ / 知識文件」變成「能用自然語言問答的服務」,而且**全程沒有任何一個 byte 離開這台機器**。

## 為什麼要在意「地端」

多數 RAG 教學會叫你呼叫 OpenAI 的 embedding API 和 GPT。對學校、醫院、公部門、法務單位來說這是不能接受的 —— 學生的個資、內部規章、尚未公告的流程,一旦送進第三方 API 就失去控制。

所以這套架構的每一層都選了可以離線跑的元件。**這個限制是設計的核心,不是附加選項**,後面每個決策都要用「這會不會讓資料外流」來檢查。

## 架構全貌

```
使用者提問
   ↓
FastAPI  (127.0.0.1:8000)
   ↓
① 嵌入:sentence-transformers 本地模型 → 384 維向量
   ↓
② 檢索:Qdrant 餘弦相似度,取 top-k、過門檻
   ↓
③ 生成:Ollama 本地 LLM,把檢索結果當作唯一依據
   ↓
SSE 串流逐字回傳 + 附上引用來源
```

三個元件各自的角色與替代方案,以及為什麼這樣選,見 `references/architecture.md`。**第一次架設前先讀它**,尤其是嵌入模型的選擇 —— 中文語料選錯模型,後面再怎麼調都救不回來。

## 建置流程

### 步驟 0:確認前置

需要 Docker(跑 Qdrant)、Python 3.11+、Ollama。三者都能離線運作。

```bash
docker info >/dev/null 2>&1 && echo "Docker OK" || echo "Docker 未啟動"
python3 --version
ollama --version
```

### 步驟 1:拉起專案骨架

`scripts/bootstrap.sh` 會建好目錄、venv、docker-compose、並把 `assets/` 裡的樣板複製到位:

```bash
bash <skill-path>/scripts/bootstrap.sh ~/my-rag
```

它刻意**不會**自動匯入資料或啟動服務 —— 你應該先看過設定再決定。

### 步驟 2:準備資料

資料以 CSV 為單一來源(single source of truth),欄位:

| 欄位 | 必要 | 用途 |
|---|---|---|
| `id` | ✅ | 穩定識別碼,決定更新時覆蓋哪一筆 |
| `question` | ✅ | 使用者可能怎麼問 |
| `answer` | ✅ | 正解;LLM 只能根據這裡回答 |
| `category` | | 分類,一起參與嵌入 |
| `url` | | 出處連結,回答時附給使用者查證 |
| `keywords` | | 補充同義詞,提升檢索命中 |

範例見 `assets/faq.sample.csv`。

**為什麼用 CSV 而不是直接寫進資料庫**:業務單位的同仁會用 Excel 維護內容,他們不會下 SQL。讓他們編輯熟悉的表格、你負責匯入,是這類專案唯一能長期運作的分工。

### 步驟 3:嵌入與匯入

`assets/scripts/import_faq.py` 做的事:讀 CSV → 組合嵌入文本 → 批次向量化 → 重建 collection → 寫入 Qdrant → 驗證筆數。

組合嵌入文本時**要把 category / question / answer / keywords 全部串進去**,而不是只嵌入 question:

```python
f'分類：\n{category}\n\n問題：\n{question}\n\n答案：\n{answer}\n\n關鍵字：\n{keywords}'
```

使用者的問法常常更接近答案的內容而非標題(問「延畢要花多少錢」,對應的標題可能是「修業年限相關規定」)。把答案也嵌入進去,召回率會明顯提升。

匯入採取 **recreate collection**(先刪再建)而不是逐筆 upsert。知識庫通常只有幾百到幾萬筆,整批重建只要幾十秒,卻能保證「CSV 刪掉的那筆,資料庫裡也真的消失了」。增量更新最常見的 bug 就是舊資料陰魂不散,繼續被檢索出來餵給 LLM。

### 步驟 4:接上 LLM

關鍵在 system prompt。RAG 的失敗模式不是「找不到資料」,而是「找到了但模型自己加油添醋」—— 編出一個不存在的表單名稱、一個錯的截止日期。對行政系統來說,這比答不出來危險得多。

`assets/backend/llm.py` 的 prompt 用了幾個有效的約束:

- 明講**只能**根據參考資料回答,不可自行編造流程、期限、單位名稱或網址
- 找不到就明說查不到,並指引該問誰 —— 給模型一條「誠實的退路」,它才不會硬掰
- 不要說「根據參考資料」這種字眼 —— 使用者要的是像真人客服講話,不是像檢索系統
- 限制長度(三句內),避免模型把所有檢索結果流水帳念一遍

`temperature` 設 0.2。這不是創意寫作,同一個問題應該每次都得到一樣的答案。

### 步驟 5:串流回傳

用 SSE(Server-Sent Events)逐字吐字,不要等整段生成完才回。本地 8B 模型在 Mac 上大約每秒 20–40 token,一段三句話的回答要 3–5 秒 —— 沒有串流的話,使用者會以為當掉了。

事件分三種:`sources`(先送檢索結果,讓來源卡片立刻出現)、`token`(逐字)、`done`。先送 sources 是刻意的:使用者在等生成的那幾秒有東西可看。

實作見 `assets/backend/main.py` 的 `/api/ask`,前端解析見 `assets/frontend/app.js`。

### 步驟 6:驗證

```bash
curl -s -u user:pass http://127.0.0.1:8000/api/health | python3 -m json.tool
```

必看兩個欄位:

- `points` —— 應等於 CSV 筆數,不符代表匯入沒完成
- `llm.local_only` —— **必須是 `true`**

`local_only` 是這套架構的安全閥。Ollama 允許掛載雲端模型(名稱帶 `:cloud`),一旦設定寫錯指到雲端模型,整個「地端」的前提就破了,而且從外觀完全看不出來。健康檢查主動比對模型是否帶 `remote_host` 欄位,把這件事變成可稽核的。

## 對外開放

預設綁 `127.0.0.1`,只有本機能連。要讓別人用,選項與取捨見 `references/deployment.md`。

一句話總結:**cloudflared quick tunnel 適合展示,不適合正式上線** —— 它的網址是隨機產生的,容器一重啟就換一個,舊網址立刻失效。

## 出問題時

`references/troubleshooting.md` 收錄了實際踩過的坑,包含:

- 檢索回傳空的 / 分數都很低
- LLM 回答明顯在編造
- qwen3 等模型把思考過程一起吐出來
- 串流卡住或一次全部湧出
- 匯入後筆數對不上
- CSV 中文變亂碼
- 服務重啟後網址失效

## 收尾提醒

如果這套系統要給真實使用者(學生、民眾、客戶)用,在公開前確認:

1. **答案內容是否經過覆核** —— RAG 忠實地重現知識庫,包含裡面的錯誤。草稿狀態的答案會被一字不差地講給使用者聽。
2. **頁面上是否標示 AI 生成** —— 涉及權益、期限、法規的回答,要讓使用者知道應以正式公告為準。
3. **機器是否會睡眠** —— 筆電闔上就斷線。長期服務要關閉自動睡眠,或改放在不會休眠的機器上。
