from functools import lru_cache
from sentence_transformers import SentenceTransformer
from .config import EMBEDDING_MODEL, VECTOR_SIZE

@lru_cache(maxsize=1)
def get_model():
    """模型載入要數秒,快取起來避免每次請求重載。"""
    return SentenceTransformer(EMBEDDING_MODEL)

def embed_text(text: str) -> list[float]:
    if not text or not text.strip():
        raise ValueError("文字不可空白")
    vector = get_model().encode(text.strip(), normalize_embeddings=True).tolist()
    if len(vector) != VECTOR_SIZE:
        raise RuntimeError(f"向量維度錯誤：預期 {VECTOR_SIZE}，實際 {len(vector)}")
    return vector

def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts or any(not x.strip() for x in texts):
        raise ValueError("文字不可空白")
    vectors = get_model().encode(texts, normalize_embeddings=True).tolist()
    if any(len(v) != VECTOR_SIZE for v in vectors):
        raise RuntimeError("向量維度錯誤")
    return vectors
