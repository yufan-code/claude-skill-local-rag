#!/usr/bin/env python3
"""從 CSV 匯入知識庫到 Qdrant。整批重建,不做增量更新。"""
import logging, sys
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


def main():
    if not CSV.exists():
        raise SystemExit(f"CSV 不存在：{CSV}")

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
