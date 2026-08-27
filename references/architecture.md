# 架構選擇與理由

每個元件都必須能離線運作。以下說明為什麼選它、什麼時候該換掉。

## 目錄

- [向量資料庫:Qdrant](#向量資料庫qdrant)
- [嵌入模型:paraphrase-multilingual-MiniLM-L12-v2](#嵌入模型)
- [生成模型:Ollama + qwen3:8b](#生成模型)
- [後端:FastAPI](#後端fastapi)
- [檢索參數怎麼調](#檢索參數怎麼調)
- [嵌入文本要放哪些欄位](#嵌入文本要放哪些欄位)

---

## 向量資料庫:Qdrant

用 Docker 跑,資料存在本機 volume:

```yaml
services:
  qdrant:
    image: qdrant/qdrant:latest
    container_name: rag-qdrant
    ports:
      - "127.0.0.1:6333:6333"   # 綁 127.0.0.1,不是 0.0.0.0
      - "127.0.0.1:6334:6334"
    volumes:
      - qdrant_storage:/qdrant/storage
    restart: unless-stopped
volumes:
  qdrant_storage:
```

**port 前面的 `127.0.0.1:` 不能省。** 寫成 `"6333:6333"` 會綁到 `0.0.0.0`,同網段任何人都能讀寫你的向量庫,而 Qdrant 預設沒有密碼。這是最容易犯又最難察覺的錯。

**為什麼是 Qdrant 而不是別的**

| 選項 | 取捨 |
|---|---|
| **Qdrant** | 單一容器就能跑,內建 score threshold 與 payload 過濾,Python client 好用。幾百萬筆內綽綽有餘。 |
| Chroma | 更輕量、可純 Python 嵌入式,適合原型。資料量大或要多程序共用時力有未逮。 |
| pgvector | 已經有 Postgres 就順手,可跟業務資料 JOIN。但要自己管索引調校。 |
| FAISS | 最快,但只是索引函式庫 —— 沒有持久化、沒有 payload、沒有服務層,全部要自己寫。 |
| Pinecone / Weaviate Cloud | ❌ 雲端服務,違反地端前提。 |

**幾百筆資料需要向量資料庫嗎?** 嚴格說不需要,用 numpy 算餘弦相似度就夠。但用了 Qdrant,之後長到幾萬筆時不用重寫 —— 而知識庫總是會長大。

## 嵌入模型

```
sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2   (384 維)
```

**中文語料必須用多語模型。** 這是最關鍵的一個決定。`all-MiniLM-L6-v2` 是英文教學裡的預設選擇,但它幾乎沒見過中文 —— 拿它跑中文 FAQ,相似度分數會擠在一個很窄的區間,看起來「有在運作」卻完全排不出正確順序。這種失敗很陰險,因為系統不會報錯。

第一次架設時務必實測:拿五個真實問法丟進去,看正確答案有沒有排在第一。沒有的話先換模型,不要急著調 threshold。

**升級路徑**:如果檢索品質不夠,`BAAI/bge-m3`(1024 維)在中文上明顯更強,代價是模型大得多、嵌入慢好幾倍。換模型要同步改 `VECTOR_SIZE` 並**重新匯入全部資料** —— 不同模型的向量空間互不相容,混用等於亂數。

`normalize_embeddings=True` 要開。向量正規化後,餘弦相似度等於內積,分數落在 0–1 之間,threshold 才有直觀意義。

## 生成模型

```
Ollama + qwen3:8b   (約 5.2 GB)
```

**選 8B 級別的理由**:RAG 的生成階段其實不難 —— 事實都在 context 裡了,模型只要做「讀懂 + 改寫成自然語言」。這是小模型也做得好的事。真正吃模型能力的是推理和知識,而那些我們刻意不讓它做。

在 Apple Silicon 上 8B 模型大約每秒 20–40 token,配合串流體感良好。16GB 記憶體的機器跑得動。

**中文場景選 qwen3 系列**,它的繁體中文輸出比同尺寸的 llama3 自然得多。

**必須關掉思考模式**:qwen3 預設會輸出 `<think>...</think>` 推理段落,直接串到前端就是一堆使用者看不懂的內心戲。在 Ollama 的 `/api/chat` payload 裡設 `"think": False`。

**`num_ctx` 要設夠大**(建議 8192)。Ollama 預設 context 只有 2048 token,塞五筆 FAQ 很容易超過,超出的部分會被**無聲截斷** —— 模型看不到後面的參考資料,於是開始編造。這是「明明檢索到了卻答錯」的常見元凶。

**絕不要用帶 `:cloud` 的模型。** Ollama 現在支援掛載雲端模型,設定寫錯就整個破功。用健康檢查把關(見下)。

## 後端:FastAPI

原生支援 async 與 `StreamingResponse`,SSE 幾行就能寫完;Pydantic 幫忙擋掉空字串、超界的 limit 等髒輸入。

**存取控制**用 HTTP Basic middleware 讀取一個 gitignore 掉的密碼檔就夠了。這不是給網際網路用的強認證,目的是擋掉「網址被轉貼出去就任人瀏覽」。比對密碼用 `secrets.compare_digest` 而非 `==`,避免時序側channel。

**健康檢查是這套架構的安全閥**,一定要實作,而且要檢查到 `local_only`:

```python
def check_llm() -> dict:
    with httpx.Client(timeout=10.0) as client:
        tags = client.get(f"{OLLAMA_URL}/api/tags").json()
    names = [m.get("name", "") for m in tags.get("models", [])]
    installed = LLM_MODEL in names
    remote = next((m for m in tags.get("models", [])
                   if m.get("name") == LLM_MODEL and m.get("remote_host")), None)
    return {
        "model": LLM_MODEL,
        "installed": installed,
        "local_only": installed and remote is None,   # 這一行是重點
        "available_models": names,
    }
```

沒有這個檢查,「資料是否留在本機」就只是一個口頭承諾,無法稽核。

## 檢索參數怎麼調

```python
DEFAULT_TOP_K = 5
SCORE_THRESHOLD = 0.35
```

**top_k = 5 的取捨**:給太少,正確答案可能落在第 6 名;給太多,不相關的內容會稀釋 context,模型反而被帶偏。3–7 之間是合理範圍。

**threshold 是防呆而非篩選**。它的作用是讓「完全不相關的問題」乾脆回傳空集合,前端就能誠實說「查不到」,而不是硬塞五筆風馬牛不相及的資料給 LLM,逼它從中硬掰。

0.35 是 MiniLM 多語模型的經驗值,**換嵌入模型就要重新校準**。校準方法:拿 10 個該答得出來的問題和 10 個明顯無關的問題,看兩群分數的分界落在哪裡,取中間偏保守的值。

寧可 threshold 偏低讓 LLM 自己說「查不到」,也不要偏高造成該答的問題答不出來 —— 前者只是多花一次生成,後者是使用者體驗的直接失敗。

## 嵌入文本要放哪些欄位

預設把 category / question / answer / keywords 全部串進去:

```python
f'分類：\n{category}\n\n問題：\n{question}\n\n答案：\n{answer}\n\n關鍵字：\n{keywords}'
```

理由是使用者的問法常常更接近答案的內容而非標題 —— 問「延畢要花多少錢」,對應的標題可能是「修業年限相關規定」。

**但這個選擇是語料相依的,而且很容易測出相反的結論。** 用 `scripts/tune_embedding.py` 在你自己的資料上量,不要照抄別人的組合。

### 一個實測案例

同一組變體,在兩份語料上跑出完全相反的排名:

| 組合 | 5 筆玩具語料 TOP1 | 169 筆真實語料 TOP1 | 真實語料 MRR |
|---|---|---|---|
| A 分類+問題+答案+關鍵字 | 3/5 | **9/14** | **0.698** |
| C 只有問題 | 3/5 | 7/14 | 0.650 |
| D 問題+關鍵字 | **5/5** | 3/14 | 0.386 |

玩具語料的冠軍 D,在真實語料上掉到接近最差。

原因是小語料的 keywords 通常是「照著測試問題寫的」—— 等於先看考題再準備答案,於是「問題+關鍵字」看起來無敵。換到真實語料,keywords 是同仁按自己的理解隨手填的,品質參差,反而變成噪音;此時答案提供的豐富語意就派上用場了。

**教訓:檢索策略不要在十幾筆的測試資料上調。** 至少要幾十筆真實語料、以及使用者真的會打出來的問法,量出來的數字才有意義。`tune_embedding.py` 在語料少於 50 筆時會主動警告。
