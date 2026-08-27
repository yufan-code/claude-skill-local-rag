#!/usr/bin/env python3
"""用真實問法檢查檢索品質。第一次架設與換嵌入模型後都要跑。

正確答案沒有排在第一,先換模型或補 keywords,不要急著調 threshold。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.embedding import embed_text
from backend.qdrant_service import search

# 換成你自己領域裡使用者真的會問的話,包含口語與簡稱
QUERIES = [
    "我這學期不想念了",
    "延畢要怎麼申請",
    "分數算錯了可以重算嗎",
    "要怎麼拿在學證明",
]

for q in QUERIES:
    hits = search(embed_text(q), 3)
    print(f"\n問：{q}")
    if not hits:
        print("  (無結果——低於 SCORE_THRESHOLD)")
        continue
    for h in hits:
        print(f"  {h.score:.3f}  {h.payload.get('question', '')}")
