import json
import httpx
from .config import OLLAMA_URL, LLM_MODEL, LLM_TIMEOUT, LLM_NUM_CTX, LLM_TEMPERATURE

# RAG 的失敗模式不是「找不到」,而是「找到了但自行加油添醋」。
# 這段 prompt 的每一條都在防止那件事,改動前請先想清楚。
SYSTEM_PROMPT = """你是專業的客服助理，只依據下方提供的「參考資料」回答問題。

規則：
1. 一律使用繁體中文，語氣親切、專業，像真人客服在說話。
2. 只能根據參考資料回答，絕對不可以自行編造流程、期限、單位名稱或網址。
3. 直接用完整的句子回答，不要條列參考資料編號，也不要說「根據參考資料」這類字眼。
4. 若參考資料不足以回答，就明白說明目前查不到相關規定，並建議聯繫承辦單位確認。
5. 回答控制在三句話以內，聚焦在對方真正要問的事情。"""


def build_prompt(query: str, results: list[dict]) -> str:
    if not results:
        return f"參考資料：（無）\n\n問題：{query}"
    blocks = []
    for i, item in enumerate(results, 1):
        lines = [f"[資料 {i}]", f"問題：{item.get('question', '')}", f"答案：{item.get('answer', '')}"]
        if item.get("category"):
            lines.append(f"分類：{item['category']}")
        if item.get("url"):
            lines.append(f"網址：{item['url']}")
        blocks.append("\n".join(lines))
    return "參考資料：\n" + "\n\n".join(blocks) + f"\n\n問題：{query}"


def _payload(query: str, results: list[dict], stream: bool) -> dict:
    return {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_prompt(query, results)},
        ],
        "stream": stream,
        "think": False,  # 關掉 qwen3 的思考模式,否則 <think> 會串到前端
        "options": {"temperature": LLM_TEMPERATURE, "num_ctx": LLM_NUM_CTX},
    }


def check_llm() -> dict:
    """local_only 是這套架構的安全閥:確認模型不是雲端掛載的。"""
    with httpx.Client(timeout=10.0) as client:
        tags = client.get(f"{OLLAMA_URL}/api/tags").json()
    names = [m.get("name", "") for m in tags.get("models", [])]
    installed = LLM_MODEL in names
    remote = next(
        (m for m in tags.get("models", []) if m.get("name") == LLM_MODEL and m.get("remote_host")),
        None,
    )
    return {
        "model": LLM_MODEL,
        "installed": installed,
        "local_only": installed and remote is None,
        "available_models": names,
    }


def generate(query: str, results: list[dict]) -> str:
    with httpx.Client(timeout=LLM_TIMEOUT) as client:
        response = client.post(f"{OLLAMA_URL}/api/chat", json=_payload(query, results, False))
        response.raise_for_status()
        return response.json()["message"]["content"].strip()


def stream_generate(query: str, results: list[dict]):
    with httpx.Client(timeout=LLM_TIMEOUT) as client:
        with client.stream("POST", f"{OLLAMA_URL}/api/chat", json=_payload(query, results, True)) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line:
                    continue
                chunk = json.loads(line)
                piece = chunk.get("message", {}).get("content", "")
                if piece:
                    yield piece
                if chunk.get("done"):
                    return
