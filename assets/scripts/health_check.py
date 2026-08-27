#!/usr/bin/env python3
"""上線前檢查。local_only 為 false 代表資料正在外流,應立即停止服務。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.config import COLLECTION_NAME, EMBEDDING_MODEL
from backend.llm import check_llm
from backend.qdrant_service import check_connection, count_points

ok = True

try:
    check_connection()
    points = count_points()
    print(f"[ok]   Qdrant 已連線,collection={COLLECTION_NAME},points={points}")
    if points == 0:
        print("[warn] 向量庫是空的,請先執行 import_faq.py")
        ok = False
except Exception as exc:
    print(f"[fail] Qdrant 無法連線：{exc}")
    ok = False

print(f"[info] 嵌入模型 {EMBEDDING_MODEL}")

try:
    llm = check_llm()
    if not llm["installed"]:
        print(f"[fail] 模型未安裝：{llm['model']}(執行 ollama pull {llm['model']})")
        ok = False
    elif not llm["local_only"]:
        print(f"[FAIL] {llm['model']} 是雲端模型,資料正在外流!")
        ok = False
    else:
        print(f"[ok]   LLM {llm['model']} 在本機執行")
except Exception as exc:
    print(f"[fail] Ollama 無法連線：{exc}")
    ok = False

print("HEALTH PASS" if ok else "HEALTH FAIL")
sys.exit(0 if ok else 1)
