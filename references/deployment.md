# 對外開放的選項與取捨

預設綁 `127.0.0.1:8000`,只有本機能連。要讓別人用,依「誰會用、用多久」選方案。

**重要:對外開放的是介面,不是資料。** 向量庫與 LLM 仍然只跑在本機,使用者的提問也只在本機處理。但反過來說,開放後任何拿到網址的人都能問這個知識庫 —— 存取控制不是選配。

## 決策表

| 情境 | 方案 | 網址穩定 | 需要網域 |
|---|---|---|---|
| 同一台機器自己用 | 不開放,`127.0.0.1` | — | — |
| 同辦公室區域網路 | 綁 `0.0.0.0` + 防火牆 | 內網 IP | ❌ |
| 臨時展示給主管看 | cloudflared quick tunnel | ❌ 每次重啟就變 | ❌ |
| 正式對外服務 | cloudflared Named Tunnel | ✅ | ✅ |

---

## 區域網路

把 uvicorn 綁到 `0.0.0.0`:

```bash
uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

同網段用 `http://<你的內網IP>:8000` 連。

**注意 Qdrant 仍然要維持綁 `127.0.0.1`** —— 只開放 FastAPI 這一層。Qdrant 沒有預設密碼,暴露出去等於把整個知識庫的讀寫權開放給同網段所有人。

## cloudflared quick tunnel(臨時)

不需要網域、不需要登入,一行就有公開 HTTPS 網址:

```bash
docker run -d --name rag-tunnel --restart unless-stopped \
  cloudflare/cloudflared:latest tunnel --no-autoupdate \
  --protocol http2 --url http://host.docker.internal:8000
```

查網址:

```bash
docker logs rag-tunnel 2>&1 | grep -o 'https://[a-z-]*\.trycloudflare\.com' | tail -1
```

**唯一但致命的限制:網址是隨機產生的,容器一重啟就換一個,舊網址立刻失效。**

這代表你不能把網址印在公告上、寫進信件、貼在系網。適合的用途是「今天下午給主管看一下」,不適合任何需要別人記住或重複造訪的場景。

另外 quick tunnel 沒有 SLA,Cloudflare 可能隨時中斷。

## cloudflared Named Tunnel(正式)

需要一個放在 Cloudflare 上的網域。網址固定,可以綁 `faq.yourschool.edu.tw` 這種好記的名字。

```bash
cloudflared tunnel login
cloudflared tunnel create rag-faq
cloudflared tunnel route dns rag-faq faq.yourschool.edu.tw
```

設定檔 `~/.cloudflared/config.yml`:

```yaml
tunnel: rag-faq
credentials-file: /Users/<you>/.cloudflared/<tunnel-id>.json
ingress:
  - hostname: faq.yourschool.edu.tw
    service: http://127.0.0.1:8000
  - service: http_status:404
```

啟動:

```bash
cloudflared tunnel run rag-faq
```

要開機自動啟動,在 macOS 上用 `cloudflared service install`,或寫一個 launchd plist。

**Named Tunnel 還能加 Cloudflare Access**,做 email OTP 或串接學校 SSO,比 HTTP Basic 適合正式場景 —— 可以逐人授權、可以查存取紀錄、離職就撤銷。

## 存取控制

`assets/backend/main.py` 用 HTTP Basic middleware 讀取一個 gitignore 掉的密碼檔:

```python
ACCESS_KEY_FILE = ROOT / ".access-key"
```

這擋得住「網址被轉貼就任人瀏覽」,擋不住認真的攻擊者。密碼是共用的、無法追蹤是誰在用、也無法單獨撤銷某個人。

要更嚴謹就往上升級:Cloudflare Access(零程式碼)或 OAuth 串接既有帳號系統。

**密碼檔一定要進 `.gitignore`。** 連同 `.env`、`data/`(可能含個資)、`backup/`、`*.log` 一起。

## 上線前檢查

```bash
# 1. LLM 真的在本機
curl -s -u user:pass http://127.0.0.1:8000/api/health | python3 -m json.tool
#    確認 llm.local_only == true

# 2. Qdrant 沒有暴露到外部介面
docker compose ps
#    PORTS 欄應顯示 127.0.0.1:6333->6333,不是 0.0.0.0:6333->6333

# 3. 沒有密碼進不去
curl -s -o /dev/null -w "%{http_code}\n" https://<你的網址>/
#    應該回 401
```

三項都過了,再把網址發出去。
