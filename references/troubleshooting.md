# 疑難排解

按照「症狀 → 先確認什麼 → 怎麼修」整理。都是實際踩過的坑。

## 目錄

- [檢索類](#檢索類)
- [生成類](#生成類)
- [串流類](#串流類)
- [資料匯入類](#資料匯入類)
- [服務與連線類](#服務與連線類)
- [先跑這個:分層定位](#先跑這個分層定位)

---

## 先跑這個:分層定位

RAG 有三層(嵌入 → 檢索 → 生成),問題出在哪一層,修法完全不同。先分層再動手,不要瞎猜:

```bash
# 第 0 層:元件活著嗎
curl -s http://127.0.0.1:6333/collections | python3 -m json.tool   # Qdrant
curl -s http://127.0.0.1:11434/api/tags | python3 -m json.tool     # Ollama

# 第 1+2 層:嵌入與檢索(繞過 LLM)
curl -s -X POST http://127.0.0.1:8000/api/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"換成你的真實問法","limit":5}' | python3 -m json.tool

# 第 3 層:加上生成
curl -s -X POST http://127.0.0.1:8000/api/ask \
  -H 'Content-Type: application/json' \
  -d '{"query":"換成你的真實問法","limit":5,"stream":false}' | python3 -m json.tool
```

`/api/search` 對、`/api/ask` 錯 → 問題在 LLM 或 prompt。
`/api/search` 就錯了 → 問題在嵌入或資料,別去調 prompt。

---

## 檢索類

### 回傳空陣列

依序確認:

1. **資料真的進去了嗎** —— `/api/health` 的 `points` 是不是 0
2. **分數是不是都低於門檻** —— 暫時把 `SCORE_THRESHOLD` 設成 0.0 重試,如果這樣就有結果,是門檻問題;如果還是空的,是資料或嵌入問題
3. **collection 名稱有沒有寫錯** —— 匯入腳本和查詢用的是不是同一個

### 分數普遍偏低(全部落在 0.2–0.4)

**最可能是嵌入模型不支援中文。** 檢查 `EMBEDDING_MODEL` 是不是 `all-MiniLM-L6-v2` 這類純英文模型,是的話換成 `paraphrase-multilingual-MiniLM-L12-v2`,並重新匯入。

次要原因:嵌入文本只放了 question。把 category / answer / keywords 一起串進去再重匯。

### 找得到但排序不對

在 CSV 的 `keywords` 欄補上使用者實際會用的講法 —— 口語、簡稱、錯字、舊制名稱。這比調參數有效得多,而且可以交給業務單位自己維護。

如果補了還是不行,考慮升級嵌入模型(見 `architecture.md`)。

---

## 生成類

### 模型在編造內容

先確認**檢索到的資料裡到底有沒有正解**(跑 `/api/search`)。分兩種情況:

- **檢索結果裡沒有** → 這是檢索問題,往上一節找;prompt 再嚴也救不了模型沒看到的東西。
- **檢索結果裡有,但答案錯了** → 往下看。

依可能性排序:

1. **`num_ctx` 太小**。Ollama 預設 2048,五筆 FAQ 常常超過,超出部分被無聲截斷。設成 8192。這是最常見的原因,而且完全沒有錯誤訊息。
2. **prompt 沒給「誠實的退路」**。要明確允許模型說「查不到」並指引該問誰,否則它會傾向硬掰。
3. **`temperature` 太高**。設 0.2 或更低。
4. **參考資料本身就是錯的**。RAG 忠實重現知識庫,包含裡面的錯誤 —— 這種時候要修的是 CSV。

### 回答裡出現 `<think>` 或大段內心戲

qwen3 等模型預設開啟思考模式。在 `/api/chat` 的 payload 加 `"think": False`。

如果模型不支援這個參數,退而求其次在串流時過濾掉 `<think>` 到 `</think>` 之間的內容。

### 回答太長、把檢索結果流水帳念一遍

在 system prompt 限制長度(「三句話以內」),並要求聚焦在使用者真正問的事情上。也要明講不要輸出「根據參考資料」「資料 1 顯示」這類字眼 —— 使用者要的是像真人客服講話。

### 回答速度很慢(超過 15 秒)

- 模型太大了。8B 是體感與品質的甜蜜點,換 70B 在單機上會慢到不能用。
- 首次呼叫包含模型載入時間(數十秒),之後會快很多。要避免的話讓 Ollama 保持模型常駐。
- `top_k` 調小,context 短一點就快一點。

---

## 串流類

### 前端等很久才一次全部出現

1. `StreamingResponse` 的 header 要有 `X-Accel-Buffering: no` 和 `Cache-Control: no-cache`,否則中間的 proxy 會幫你緩衝。
2. Ollama 的 payload 要 `"stream": True`。
3. 前端不能用 `await response.text()` —— 那會等到全部結束。要用 `response.body.getReader()` 逐塊讀。

### SSE 訊息解析錯亂

網路傳來的 chunk **不保證切在事件邊界上**,一個事件可能被切成兩塊送達。必須自己維護 buffer:

```js
buffer += decoder.decode(value, {stream: true});
const frames = buffer.split('\n\n');
buffer = frames.pop();          // 最後一塊可能不完整,留著等下一輪
for (const frame of frames) { /* 解析 */ }
```

漏掉 `buffer = frames.pop()` 這行,長回答會偶發性地掉字或炸掉 —— 短回答測不出來,上線才發作。

---

## 資料匯入類

### 匯入後筆數對不上

匯入腳本應該在最後主動比對 CSV 筆數與 Qdrant `count`,不符就直接失敗。靜默的部分匯入比整個失敗更糟 —— 你會以為系統正常,實際上有一批資料永遠檢索不到。

常見原因是 CSV 裡有重複的 `id`,後面的把前面的覆蓋掉了。

### question 欄位裡出現的是答案的片段

CSV 欄數錯位。欄位內有未加引號的半形逗號時,**pandas 不會報錯** —— 它把多出來的欄位當成索引,整列無聲位移,於是 `question` 拿到的是答案中段的文字。你只會看到「匯入成功」,直到檢索結果看起來很怪才發現。

中文資料特別容易中招,因為輸入法很容易打出半形逗號。

修法有兩種,擇一即可:

```csv
1,分類,問題,"答案裡有,逗號要用雙引號包起來",https://...,關鍵字
1,分類,問題,答案裡用全形逗號就不必加引號,https://...,關鍵字
```

`import_faq.py` 的 `validate_shape()` 會在 pandas 之前用 `csv` 模組檢查每列欄數,不一致就列出行號並中止。**不要把這個檢查拿掉** —— 它擋的正是這種無聲的資料損壞。

### 中文變成亂碼

Excel 另存的 CSV 開頭會有 BOM。用 `encoding="utf-8-sig"` 讀取(它同時能處理有 BOM 和沒 BOM 的檔案):

```python
try:
    df = pd.read_csv(CSV, encoding="utf-8-sig", dtype=str)
except UnicodeDecodeError:
    df = pd.read_csv(CSV, encoding="utf-8", dtype=str)
```

`dtype=str` 也很重要,否則 pandas 會把 `001` 這種 id 變成整數 `1`,更新時就對不上了。

### id 不是數字導致寫入失敗

Qdrant 的 point id 只接受**無號整數或 UUID**,不吃任意字串。用 uuid5 做確定性映射,同一個字串永遠得到同一個 UUID,更新時才能正確覆蓋:

```python
def point_id(value):
    text = str(value).strip()
    try:
        number = int(text)
        if str(number) == text and number >= 0:
            return number
    except ValueError:
        pass
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"rag:{text}"))
```

用 uuid4 會每次產生新 id,更新就變成無限累積重複資料。

### 刪掉的資料還是被檢索出來

用 recreate collection(先刪再建)而不是逐筆 upsert。詳見 SKILL.md 步驟 3。

---

## 服務與連線類

### `local_only` 是 false

`/api/tags` 裡該模型帶有 `remote_host` 欄位,代表它是雲端模型。確認 `LLM_MODEL` 沒有寫成 `:cloud` 結尾的名稱,並用 `ollama pull <model>` 把本地版本拉下來。

**這個狀態下資料正在外流,應該立刻停止服務。**

### 重啟後對外網址失效

cloudflared quick tunnel(`--url` 模式)的網址是隨機的,容器一重啟就換。查目前網址:

```bash
docker logs <cloudflared-container> 2>&1 | grep -o 'https://[a-z-]*\.trycloudflare\.com' | tail -1
```

要固定網址請改用 Named Tunnel,見 `deployment.md`。

### Qdrant 連不上

```bash
docker compose ps          # 容器在跑嗎
docker compose logs qdrant # 有沒有錯誤
curl -fsS http://127.0.0.1:6333   # 埠通嗎
```

啟動腳本裡要有等待迴圈 —— Docker 說容器「started」不代表 Qdrant 已經可以接受連線,直接匯入會失敗:

```bash
for i in {1..60}; do curl -fsS http://127.0.0.1:6333 >/dev/null && break; sleep 2; done
```

### 服務隔天就斷了

機器睡眠了。macOS 上檢查:

```bash
pmset -g | grep -E "^\s*sleep"
```

長期服務要關閉自動睡眠,或改放在不會休眠的機器上。筆電闔上蓋子一樣會斷。
