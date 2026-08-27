#!/usr/bin/env python3
"""比較不同「嵌入文本組合方式」在你自己語料上的檢索表現。

為什麼需要這支腳本:把哪些欄位串進嵌入文本(只有問題?要不要加答案?
關鍵字有沒有幫助?)沒有普世正確答案,它取決於你的語料長什麼樣——
答案的長度、關鍵字寫得好不好、使用者問法離標題多遠。

**這件事一定要在真實語料上測。** 在十幾筆的玩具資料上測會得到相反的
結論:小語料裡關鍵字通常是照著測試問題寫的,於是「問題+關鍵字」看起來
無敵;換到幾百筆真實資料,同樣的組合可能掉到最差。用你自己的資料、
自己的問法,量出來的才算數。

用法:
    .venv/bin/python scripts/tune_embedding.py

測試案例直接沿用 test_search.py 裡的 CASES,所以先把那份改成你自己的。

判讀:
  TOP1  排在第一名的比例——影響使用者看到的來源卡片順序
  TOP5  進入前 k 名的比例——**最重要**,沒進去 LLM 就看不到正解
  MRR   平均倒數排名,綜合指標,越高越好

不要只看 TOP1 就換組合,TOP5 掉下去的代價大得多。
"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np
from sentence_transformers import SentenceTransformer

from backend.config import EMBEDDING_MODEL, DEFAULT_TOP_K

CSV = ROOT / "data" / "faq.csv"


def load_cases():
    """沿用 test_search.py 的 CASES,避免兩邊各維護一份測試問法。"""
    try:
        from test_search import CASES
        return CASES
    except ImportError:
        raise SystemExit("找不到 scripts/test_search.py 裡的 CASES")


def g(row, key):
    return (row.get(key) or "").strip()


# 想試自己的組合就加在這裡。key 會直接印在報表上。
VARIANTS = {
    "A 分類+問題+答案+關鍵字（預設）": lambda r: (
        f'分類：\n{g(r, "category")}\n\n問題：\n{g(r, "question")}\n\n'
        f'答案：\n{g(r, "answer")}\n\n關鍵字：\n{g(r, "keywords")}'
    ),
    "B 問題+關鍵字+分類": lambda r: f'{g(r, "category")}。{g(r, "question")} {g(r, "keywords")}',
    "C 只有問題": lambda r: g(r, "question"),
    "D 問題+關鍵字": lambda r: f'{g(r, "question")} {g(r, "keywords")}',
    "E 問題+答案": lambda r: f'{g(r, "question")}。{g(r, "answer")}',
}


def main():
    if not CSV.exists():
        raise SystemExit(f"CSV 不存在：{CSV}")
    rows = list(csv.DictReader(CSV.open(encoding="utf-8-sig")))
    cases = load_cases()
    if not rows or not cases:
        raise SystemExit("語料或測試案例是空的")

    ids = [str(r.get("id", "")).strip() for r in rows]
    for _, expected in cases:
        if expected not in ids:
            raise SystemExit(f"測試案例期望的 id={expected} 不在語料裡")

    print(f"語料 {len(rows)} 筆,測試 {len(cases)} 題,模型 {EMBEDDING_MODEL}")
    if len(rows) < 50:
        print("⚠  語料太小,結論可能與真實情況相反,僅供參考\n")
    else:
        print()

    model = SentenceTransformer(EMBEDDING_MODEL)
    qv = model.encode([q for q, _ in cases], normalize_embeddings=True, show_progress_bar=False)

    print(f"{'組合方式':<32}{'TOP1':>8}{f'TOP{DEFAULT_TOP_K}':>8}{'MRR':>8}")
    print("-" * 56)
    misses = {}
    for name, fn in VARIANTS.items():
        dv = model.encode([fn(r) for r in rows], normalize_embeddings=True, show_progress_bar=False)
        sims = qv @ dv.T
        top1 = topk = 0
        rr = 0.0
        bad = []
        for i, (query, expected) in enumerate(cases):
            ranked = [ids[j] for j in np.argsort(-sims[i])]
            rank = ranked.index(expected)
            if rank == 0:
                top1 += 1
            if rank < DEFAULT_TOP_K:
                topk += 1
            else:
                bad.append((query, rank + 1))
            rr += 1 / (rank + 1)
        misses[name] = bad
        n = len(cases)
        print(f"{name:<32}{top1:>5}/{n}{topk:>5}/{n}{rr / n:>8.3f}")

    print(f"\n未進前 {DEFAULT_TOP_K} 名的題目:")
    for name, bad in misses.items():
        detail = "、".join(f"{q}（第 {r} 名）" for q, r in bad) if bad else "無"
        print(f"  {name}：{detail}")

    print(
        "\n若某個組合明顯較好,把 scripts/import_faq.py 裡的嵌入文本改成它,"
        "\n然後重新匯入並跑 test_search.py 確認。"
    )


if __name__ == "__main__":
    main()
