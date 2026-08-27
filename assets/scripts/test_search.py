#!/usr/bin/env python3
"""檢索品質回歸測試。

第一次架設、換嵌入模型、改 SCORE_THRESHOLD 之後都要跑。

寫測試案例時,請用使用者「真的會打出來的話」——口語、簡稱、錯字、
舊制名稱,而不是知識庫裡的標題。用標題去測必然全過,測不出東西。

失敗時的處置順序:
  1. 先確認嵌入模型支援中文(見 references/architecture.md)
  2. 在 CSV 的 keywords 欄補上使用者實際的講法——最有效,而且
     可以交給業務單位自己維護
  3. 以上都做了還是不行,才考慮升級到 BAAI/bge-m3
不要一開始就調 SCORE_THRESHOLD,那只是把問題藏起來。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.config import DEFAULT_TOP_K
from backend.embedding import embed_text
from backend.qdrant_service import search

# (使用者的問法, 期望命中的 id)——換成你自己領域的案例。
# 這幾題搭配 faq.sample.csv 應該全數 TOP1,當作「管線接通了」的基準線。
CASES = [
    ("我這學期不想念了", "2"),
    ("四年念不完可以延長嗎", "1"),
    ("分數算錯了可以重算嗎", "3"),
    ("要怎麼拿在學證明", "4"),
    ("超過加退選時間還能加課嗎", "5"),
]

def main():
    top1 = hit = 0

    for query, expected in CASES:
        hits = search(embed_text(query), DEFAULT_TOP_K)
        ids = [str(h.payload.get("id", "")) for h in hits]

        if not ids:
            verdict = "MISS  (無結果,低於 SCORE_THRESHOLD)"
        elif ids[0] == expected:
            verdict = "TOP1"
            top1 += 1
            hit += 1
        elif expected in ids:
            verdict = f"HIT   (排在第 {ids.index(expected) + 1} 名)"
            hit += 1
        else:
            verdict = f"MISS  (前 {len(ids)} 名都沒有 id={expected})"

        print(f"[{verdict:<28}] {query}")
        for h in hits[:3]:
            mark = "←" if str(h.payload.get("id", "")) == expected else " "
            print(f"      {h.score:.3f} {mark} {h.payload.get('question', '')}")
        print()

    total = len(CASES)
    print(f"排第一：{top1}/{total}    進入前 {DEFAULT_TOP_K} 名：{hit}/{total}")

    # 用「有沒有進 top-k」當門檻而非「排不排第一」:進不了 top-k 代表 LLM
    # 根本看不到正解,再好的 prompt 也救不回來;排第二第三則不影響生成品質。
    if hit < total:
        print("SEARCH FAIL")
        return 1
    print("SEARCH PASS")
    return 0


# 包在 main() 裡是為了讓 tune_embedding.py 能安全地 import CASES,
# 不會順帶執行整輪測試。
if __name__ == "__main__":
    sys.exit(main())
