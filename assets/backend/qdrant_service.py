import uuid
from qdrant_client import QdrantClient, models
from .config import QDRANT_URL, COLLECTION_NAME, VECTOR_SIZE, SCORE_THRESHOLD

client = QdrantClient(url=QDRANT_URL)

def check_connection():
    client.get_collections()
    return True

def collection_exists():
    return client.collection_exists(COLLECTION_NAME)

def create_collection():
    if not collection_exists():
        client.create_collection(
            COLLECTION_NAME,
            vectors_config=models.VectorParams(size=VECTOR_SIZE, distance=models.Distance.COSINE),
        )

def recreate_collection():
    """先刪再建。保證 CSV 移除的資料不會殘留在庫裡繼續被檢索。"""
    if collection_exists():
        client.delete_collection(COLLECTION_NAME)
    create_collection()

def count_points():
    return client.count(COLLECTION_NAME, exact=True).count if collection_exists() else 0

def point_id(value):
    """Qdrant 只接受無號整數或 UUID。用 uuid5 做確定性映射,
    同一個字串永遠得到同一個 id,更新時才能正確覆蓋而非重複累積。"""
    text = str(value).strip()
    try:
        number = int(text)
        if str(number) == text and number >= 0:
            return number
    except ValueError:
        pass
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"rag:{text}"))

def upsert_points(records, vectors):
    points = [
        models.PointStruct(id=point_id(r["id"]), vector=v, payload=r)
        for r, v in zip(records, vectors)
    ]
    client.upsert(COLLECTION_NAME, points=points, wait=True)

def search(vector, limit):
    result = client.query_points(
        collection_name=COLLECTION_NAME,
        query=vector,
        limit=limit,
        score_threshold=SCORE_THRESHOLD,
        with_payload=True,
    )
    return result.points
