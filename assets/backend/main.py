import base64, json, logging, secrets, time
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from .config import COLLECTION_NAME, EMBEDDING_MODEL, LLM_MODEL
from .embedding import embed_text
from .llm import check_llm, generate, stream_generate
from .models import AskRequest, SearchRequest
from .qdrant_service import check_connection, count_points, search

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("rag")
ROOT = Path(__file__).resolve().parents[1]
app = FastAPI(title="地端知識庫問答")
app.mount("/static", StaticFiles(directory=ROOT / "frontend"), name="static")
ACCESS_KEY_FILE = ROOT / ".access-key"   # 記得加進 .gitignore


@app.middleware("http")
async def require_access_key(request: Request, call_next):
    """HTTP Basic 防止網址被轉貼就任人瀏覽。密碼檔不存在則不啟用。"""
    expected = ACCESS_KEY_FILE.read_text(encoding="utf-8").strip() if ACCESS_KEY_FILE.exists() else ""
    if expected:
        supplied = ""
        authorization = request.headers.get("Authorization", "")
        if authorization.startswith("Basic "):
            try:
                decoded = base64.b64decode(authorization[6:]).decode("utf-8")
                supplied = decoded.partition(":")[2]
            except Exception:
                supplied = ""
        # compare_digest 而非 == ,避免時序側channel
        if not secrets.compare_digest(supplied, expected):
            return JSONResponse(
                {"detail": "需要存取密碼"}, status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="RAG"'},
            )
    return await call_next(request)


@app.get("/")
def index():
    return FileResponse(ROOT / "frontend" / "index.html")


@app.get("/api/health")
def api_health():
    try:
        check_connection()
        health = {
            "status": "ok", "qdrant": "connected", "collection": COLLECTION_NAME,
            "points": count_points(), "embedding_model": EMBEDDING_MODEL,
        }
    except Exception as exc:
        log.exception("Qdrant health check failed")
        raise HTTPException(503, f"Qdrant 無法連線：{exc}")
    try:
        health["llm"] = check_llm()
    except Exception as exc:
        log.warning("Ollama health check failed: %s", exc)
        health["llm"] = {"model": LLM_MODEL, "installed": False, "error": str(exc)}
    return health


NO_MATCH = "目前找不到足夠相關的資料，請嘗試換一種問法。"
FIELDS = ("category", "question", "answer", "url", "keywords")


def retrieve(query: str, limit: int):
    hits = search(embed_text(query), limit)
    return [
        {"score": round(float(h.score), 6), **{k: h.payload.get(k, "") for k in FIELDS}}
        for h in hits
    ]


@app.post("/api/search")
def search_endpoint(request: SearchRequest):
    """純檢索,不經過 LLM。除錯時用它分辨問題出在哪一層。"""
    try:
        results = retrieve(request.query, request.limit)
        return {"query": request.query, "results": results, "message": None if results else NO_MATCH}
    except Exception as exc:
        log.exception("Search failed")
        raise HTTPException(503, f"搜尋服務暫時無法使用：{exc}")


@app.post("/api/ask")
def ask(request: AskRequest):
    try:
        results = retrieve(request.query, request.limit)
    except Exception as exc:
        log.exception("Retrieval failed")
        raise HTTPException(503, f"搜尋服務暫時無法使用：{exc}")

    if not request.stream:
        try:
            answer = generate(request.query, results) if results else NO_MATCH
        except Exception as exc:
            log.exception("LLM generation failed")
            raise HTTPException(503, f"地端模型無法回應：{exc}")
        return {"query": request.query, "answer": answer, "sources": results}

    def events():
        # 先送 sources,使用者在等生成的那幾秒就有東西可看
        yield sse("sources", {"results": results})
        if not results:
            yield sse("token", {"text": NO_MATCH})
            yield sse("done", {})
            return
        started = time.perf_counter()
        try:
            for piece in stream_generate(request.query, results):
                yield sse("token", {"text": piece})
        except Exception as exc:
            log.exception("LLM streaming failed")
            yield sse("error", {"detail": f"地端模型無法回應：{exc}"})
            return
        log.info("Ask query=%r duration_ms=%.1f sources=%d",
                 request.query, (time.perf_counter() - started) * 1000, len(results))
        yield sse("done", {})

    # X-Accel-Buffering: no 阻止中間 proxy 緩衝,否則串流會變成一次全出
    return StreamingResponse(
        events(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
