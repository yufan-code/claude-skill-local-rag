# local-rag-stack

一個 [Claude Code](https://claude.com/claude-code) skill:在單機上架設**完全地端、資料不外流**的 RAG 問答系統。

適用於學校、醫院、公部門、法務等「資料不能送進第三方 API」的場景。使用者用自然語言提問,系統從你自己的知識庫檢索,再由本地 LLM 生成像真人客服的回答 —— 全程沒有任何一個 byte 離開這台機器。

## 技術堆疊

| 層 | 元件 | 為什麼 |
|---|---|---|
| 向量庫 | Qdrant(Docker) | 單一容器,內建 score threshold 與 payload |
| 嵌入 | `paraphrase-multilingual-MiniLM-L12-v2` | 中文語料必須用多語模型 |
| 生成 | Ollama + `qwen3:8b` | 8B 在 Apple Silicon 上速度與品質的甜蜜點 |
| 後端 | FastAPI + SSE | 逐字串流,回答不用等 |

## 安裝

```bash
git clone https://github.com/yufan-code/claude-skill-local-rag.git \
  ~/.claude/skills/local-rag-stack
```

之後在 Claude Code 裡提到「想做一個 RAG」「FAQ 機器人」「資料不能外流的問答系統」時就會自動觸發。

## 快速開始

```bash
bash ~/.claude/skills/local-rag-stack/scripts/bootstrap.sh ~/my-rag
```

會建好目錄、venv、docker-compose、樣板程式碼,並產生一組隨機存取密碼。接著照終端機的指示匯入資料、啟動服務。

## 內容

```
SKILL.md                    主流程與設計理由
references/
  architecture.md           元件選擇、替代方案、檢索參數怎麼調
  troubleshooting.md        分層定位法 + 實際踩過的坑
  deployment.md             對外開放的四種方案與取捨
assets/                     可直接使用的樣板(backend / frontend / scripts)
scripts/bootstrap.sh        一鍵建立專案骨架
```

## 這個 skill 特別在意的幾件事

**`local_only` 健康檢查。** Ollama 支援掛載雲端模型,設定寫錯就整個破功,而且從外觀完全看不出來。健康檢查主動比對模型是否帶 `remote_host`,把「資料有沒有留在本機」變成可稽核的事實而非口頭承諾。

**中文嵌入模型。** 英文教學裡預設的 `all-MiniLM-L6-v2` 幾乎沒見過中文,拿來跑中文 FAQ 會「看起來有在運作」但完全排不出正確順序 —— 不會報錯,所以特別危險。

**防止模型編造。** RAG 的失敗模式不是找不到資料,而是找到了卻自行加油添醋 —— 編出不存在的表單名稱、錯的截止日期。對行政系統來說這比答不出來危險得多。`num_ctx` 設太小造成參考資料被無聲截斷,是最常見卻最難察覺的元凶。

**檢索策略要用真實語料量。** 附的 `tune_embedding.py` 會比較幾種嵌入文本組合在你自己資料上的 TOP1 / TOP-k / MRR。這件事沒有普世答案 —— 實測顯示同一組變體在 5 筆玩具語料和 169 筆真實語料上排名完全相反,玩具語料的冠軍在真實語料掉到接近最差。

**無聲的資料損壞。** CSV 欄位裡有未加引號的半形逗號時,pandas 不報錯而是整列位移,`question` 會變成答案的片段,你只看到「匯入成功」。匯入前的欄數驗證專門擋這個。

## 授權

MIT
