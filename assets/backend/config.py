# 全部設定集中在這裡。改任何一項之前,先讀 references/architecture.md。
QDRANT_URL = "http://127.0.0.1:6333"
COLLECTION_NAME = "knowledge_base"

# 中文語料務必使用多語模型;換模型要同步改 VECTOR_SIZE 並重新匯入全部資料。
EMBEDDING_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
VECTOR_SIZE = 384

DEFAULT_TOP_K = 5
MAX_TOP_K = 20
SCORE_THRESHOLD = 0.35   # 換嵌入模型後必須重新校準
BATCH_SIZE = 100

OLLAMA_URL = "http://127.0.0.1:11434"
LLM_MODEL = "qwen3:8b"   # 絕不可使用 :cloud 結尾的雲端模型
LLM_TIMEOUT = 120.0
LLM_NUM_CTX = 8192       # 預設 2048 會無聲截斷參考資料,導致模型編造
LLM_TEMPERATURE = 0.2
