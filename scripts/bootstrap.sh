#!/usr/bin/env bash
# 建立地端 RAG 專案骨架。
#
# 刻意不自動匯入資料、不自動啟動服務 —— 你應該先看過設定再決定。
# 用法:bash bootstrap.sh ~/my-rag

set -euo pipefail

TARGET="${1:-}"
if [[ -z "$TARGET" ]]; then
  echo "用法：bash bootstrap.sh <目標目錄>"
  exit 1
fi

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ASSETS="$SKILL_DIR/assets"

if [[ -e "$TARGET" && -n "$(ls -A "$TARGET" 2>/dev/null)" ]]; then
  echo "錯誤：$TARGET 已存在且非空,請換一個目錄避免覆蓋既有檔案。"
  exit 1
fi

echo "==> 建立目錄結構"
mkdir -p "$TARGET"/{backend,frontend,scripts,data}
cd "$TARGET"

echo "==> 複製樣板"
cp "$ASSETS"/backend/*.py "$ASSETS"/backend/requirements.txt backend/
cp "$ASSETS"/frontend/* frontend/
cp "$ASSETS"/scripts/*.py scripts/
cp "$ASSETS"/docker-compose.yml .
cp "$ASSETS"/faq.sample.csv data/faq.csv

cat > .gitignore <<'EOF'
.venv/
__pycache__/
*.pyc
*.log
.env
.access-key
data/
backup/
.DS_Store
EOF

# 資料目錄預設進 .gitignore:知識庫可能含個資或未公告的內部規章。
# 確定內容可公開再從 .gitignore 移除。

echo "==> 產生存取密碼"
if command -v openssl >/dev/null 2>&1; then
  openssl rand -hex 12 > .access-key
else
  head -c 24 /dev/urandom | xxd -p > .access-key
fi
chmod 600 .access-key
echo "    密碼寫在 $TARGET/.access-key(已 gitignore)"

echo "==> 建立 Python 虛擬環境"
python3 -m venv .venv
./.venv/bin/pip install --quiet --upgrade pip
echo "==> 安裝套件(sentence-transformers 較大,需要幾分鐘)"
./.venv/bin/pip install --quiet -r backend/requirements.txt

cat <<'NEXT'

骨架完成。接下來:

  1. 啟動 Qdrant
       docker compose up -d

  2. 下載本地模型(約 5GB,只需一次)
       ollama pull qwen3:8b

  3. 把 data/faq.csv 換成你自己的資料(欄位見 SKILL.md)

  4. 匯入並驗證
       .venv/bin/python scripts/import_faq.py
       .venv/bin/python scripts/health_check.py
       .venv/bin/python scripts/test_search.py

     test_search.py 是檢索品質的回歸測試,請把裡面的 CASES 換成你自己
     領域的問法(口語、簡稱,不要照抄知識庫標題)。沒全中時,先補 CSV
     的 keywords 欄,再考慮換嵌入模型。

     資料超過 50 筆後,可以跑 tune_embedding.py 比較幾種嵌入文本組合
     在你的語料上的表現。

  5. 啟動服務
       .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

     打開 http://127.0.0.1:8000 ,帳號隨意,密碼用 .access-key 的內容。

第一次跑 import_faq.py 會下載嵌入模型(約 500MB),請耐心等候。
NEXT
