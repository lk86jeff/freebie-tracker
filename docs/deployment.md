# Freebie tracker：部署與離線驗證

此 fork 保留上游的 `tracker.py`、預設 `sources.json`、packs 與 MIT 授權。不帶參數執行 tracker 仍使用上游清單；`run-tracker.sh` 明確選用 `sources.deployment.json`，延續原部署的 29 個項目（15 個 feed，其餘為頁面或社群）。兩份清單各自維護。

## 離線驗證

在 repo 根目錄執行：

```sh
python3 -B -m unittest discover -s tests -v
python3 -B packs/lint_packs.py
sh -n run-tracker.sh
```

測試使用合成資料和模擬請求，不連正式來源、不打 AI，也不發 Telegram。

## 線上作業

`run-tracker.sh` 是 Linux 排程使用的入口，假設程式在 `/opt/freebie-tracker`，執行狀態在 `/var/lib/freebie-tracker`。其行為包括抓取、清除逾 30 天差異紀錄、AI 篩選與 Telegram 通知。**不要拿它當本機測試**：即使開了通知 dry-run，仍可能呼叫 AI。正式搬遷時沿用既有排程和狀態，只切換一套，避免重複推播。

- `ai_filter.py`：原有 OpenRouter 主路線、1min.AI 備援及獨立 1min.AI 對照。
- `notify.py`：既有篩選結果的整理、去重和 Telegram 推播。
- 由排程的服務環境提供 `OPENROUTER_API_KEY`、`ONEMINAI_API_KEY`、`TG_BOT_TOKEN`、`TG_CHAT_ID` 等所需變數。不要提交環境檔、憑證、通知對象或執行歷史。

## 選用：匯出抓取狀態

設定 `FREEBIE_STATUS_OUTPUT` 後，wrapper 會在本次抓取差異存檔後寫出 JSON。未設定時行為不變；匯出失敗會保留既有快照，不阻斷篩選或通知。也可用**合成差異檔**手動測試：

```sh
python3 export_status.py --diff /path/to/fixture-diff.json --output /path/to/freebie-status.json
```

輸出目錄須先存在，由服務帳號控制。檔案預設為 `0600`。若日報 Web 與 Freebie 使用不同帳號，可用專用群組與 setgid 交接目錄（例如 `2750`），並設 `FREEBIE_STATUS_GROUP_READABLE=1`，手動匯出則加 `--group-readable`，檔案會是 `0640`。只交付這份 JSON，不共享原始差異、狀態目錄或環境檔。日報 Web 的 `TG_DIGEST_FREEBIE_STATUS` 可指向輸出檔的絕對路徑。

```json
{"generated_at":"2026-12-09T08:00:00Z","status":"partial","counts":{"new":2,"changed":1,"removed":0,"errors":1}}
```

`generated_at` 是 UTC 匯出時間；差異檔有錯誤紀錄時為 `partial`，否則為 `ok`。計數只代表抓取結果，不代表 AI 處理或推播送達。沒有在正式機器啟用此匯出。
