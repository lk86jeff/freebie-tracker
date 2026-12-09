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

`run-tracker.sh` 是 Linux 排程使用的入口，假設程式在 `/opt/freebie-tracker`，執行狀態在 `/var/lib/freebie-tracker`。其行為只包括抓取、保存本次差異到 `history/`、清除逾 30 天差異紀錄，以及選用的收集統計匯出。AI 篩選、備援與 Telegram 通知已集中到 tg-group-digest 面板和 worker；此 repo 不再呼叫 OpenRouter、1min.AI 或 Telegram。正式搬遷時沿用既有排程和狀態，只切換一套，避免重複處理。

- `history/` 內的時間戳 JSON 是交給 tg-group-digest 中央 AI worker 的輸入。若兩個服務使用不同帳號，請用專用群組與 setgid 交接目錄，並設 `FREEBIE_DIFF_GROUP_READABLE=1` 讓差異檔為 `0640`。
- 不要提交環境檔、憑證、通知對象或執行歷史。

## 選用：匯出抓取狀態

設定 `FREEBIE_STATUS_OUTPUT` 後，wrapper 會在本次抓取差異存檔後寫出 JSON。未設定時行為不變；匯出失敗會保留既有快照，不阻斷收集或中央 AI 處理。也可用**合成差異檔**手動測試：

```sh
python3 export_status.py --diff /path/to/fixture-diff.json --output /path/to/freebie-status.json
```

輸出目錄須先存在，由服務帳號控制。檔案預設為 `0600`。若日報 Web 與 Freebie 使用不同帳號，可用專用群組與 setgid 交接目錄（例如 `2750`），並設 `FREEBIE_STATUS_GROUP_READABLE=1`，手動匯出則加 `--group-readable`，檔案會是 `0640`。這份 JSON 只供面板顯示收集器健康狀態；中央 AI 需要的是 `history/` 的時間戳差異檔，不是這份統計。日報 Web 的 `TG_DIGEST_FREEBIE_STATUS` 可指向輸出檔的絕對路徑。

```json
{"generated_at":"2026-12-09T08:00:00Z","status":"partial","counts":{"new":2,"changed":1,"removed":0,"errors":1}}
```

`generated_at` 是 UTC 匯出時間；差異檔有錯誤紀錄時為 `partial`，否則為 `ok`。計數只代表抓取結果，不代表 AI 處理或推播送達。沒有在正式機器啟用此匯出。
