#!/usr/bin/env python3
"""從 CSV 匯入知識庫到 Qdrant。整批重建,不做增量更新。"""
import csv, logging, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd
from backend.config import BATCH_SIZE
from backend.embedding import embed_texts
from backend.qdrant_service import recreate_collection, upsert_points, count_points

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
CSV = ROOT / "data" / "faq.csv"
REQUIRED = {"id", "question", "answer"}
OPTIONAL = ("category", "url", "keywords")


def validate_shape(path: Path):
    """檢查每列欄數是否一致。

    這一步不能省:欄位裡出現未加引號的半形逗號時,pandas 不會報錯,
    而是把多出來的欄位當成索引,整列無聲位移——question 欄會變成答案的
    片段,你卻只會看到「匯入成功」。中文資料尤其容易中招,因為輸入法
    很容易打出半形逗號。與其之後在檢索結果裡才發現,不如在這裡擋下。
    """
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = [r for r in csv.reader(fh) if any(cell.strip() for cell in r)]
    if not rows:
        raise SystemExit("CSV 是空的")
    width = len(rows[0])
    bad = [(i, len(r)) for i, r in enumerate(rows[1:], start=2) if len(r) != width]
    if bad:
        detail = "\n".join(f"  第 {i} 行：{n} 欄（標題列為 {width} 欄）" for i, n in bad[:10])
        more = f"\n  …另有 {len(bad) - 10} 行" if len(bad) > 10 else ""
        raise SystemExit(
            f"CSV 欄數不一致，通常是欄位內有未加引號的半形逗號：\n{detail}{more}\n"
            f"修法：把含逗號的欄位用雙引號包起來（\"文字,文字\"），或改用全形逗號。"
        )


def main():
    if not CSV.exists():
        raise SystemExit(f"CSV 不存在：{CSV}")

    validate_shape(CSV)

    # utf-8-sig 同時處理有 BOM(Excel 另存)與沒 BOM 的檔案
    # dtype=str 避免 "001" 這種 id 被轉成整數 1,導致更新時對不上
    try:
        df = pd.read_csv(CSV, encoding="utf-8-sig", dtype=str)
    except UnicodeDecodeError:
        df = pd.read_csv(CSV, encoding="utf-8", dtype=str)

    missing = REQUIRED - set(df.columns)
    if missing:
        raise SystemExit(f"CSV 缺少必要欄位：{', '.join(sorted(missing))}")
    for col in OPTIONAL:
        if col not in df:
            df[col] = ""
    df = df.fillna("")

    records = df[["id", *OPTIONAL, "question", "answer"]].to_dict("records")
    if not records:
        raise SystemExit("CSV 沒有資料")
    print(f"讀到 {len(records)} 筆")

    recreate_collection()
    for start in range(0, len(records), BATCH_SIZE):
        batch = records[start : start + BATCH_SIZE]
        # 把 category/answer/keywords 全部串進嵌入文本。使用者的問法常常
        # 更接近答案內容而非標題,只嵌入 question 會明顯損失召回率。
        texts = [
            f'分類：\n{r["category"]}\n\n問題：\n{r["question"]}\n\n'
            f'答案：\n{r["answer"]}\n\n關鍵字：\n{r["keywords"]}'
            for r in batch
        ]
        upsert_points(batch, embed_texts(texts))
        print(f"已嵌入 {min(start + BATCH_SIZE, len(records))} / {len(records)}")

    # 主動驗證。靜默的部分匯入比整個失敗更糟——你會以為系統正常。
    actual = count_points()
    if actual != len(records):
        raise SystemExit(f"匯入數量不符：預期 {len(records)}，實際 {actual}（檢查 CSV 是否有重複 id）")
    print(f"Qdrant: {actual} points")
    print("IMPORT PASS")


if __name__ == "__main__":
    main()
