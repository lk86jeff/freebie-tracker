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

`run-tracker.sh` 是 Linux 排程使用的入口，假設程式在 `/opt/freebie-tracker`，執行狀態在 `/var/lib/freebie-tracker`。其行為只包括抓取、保存本次差異到 `history/`、清除逾 30 天差異紀錄，以及選用的收集統計匯出。AI 篩選、備援與 Telegram 通知已集中到 tg-group-digest 面板和 worker；此 repo 不再呼叫 OpenRouter、1min.AI 或 Telegram。正式搬遷時沿用既有狀態，只切換一套，避免重複處理。

- `history/` 內的時間戳 JSON 是交給 tg-group-digest 中央 AI worker 的輸入。若兩個服務使用不同帳號，請用專用群組與 setgid 交接目錄，並設 `FREEBIE_DIFF_GROUP_READABLE=1` 讓差異檔為 `0640`。
- 不要提交環境檔、憑證、通知對象或執行歷史。

## 中央抓取間隔

`deploy/freebie-tracker.timer` 每分鐘啟動一次 wrapper，但 wrapper 先讀 `FREEBIE_SCHEDULE_CONTROL` 指定的控制 JSON；未到時間就立即結束，不會抓取來源。控制檔由 tg-group-digest 面板依 Freebie「抓取間隔」寫入，格式只有中央排程資訊：

```json
{"version": 1, "interval": 720, "updated_at": 1796800000.0}
```

收集器自己的 attempt／success 寫在 `FREEBIE_SCHEDULE_STATE`（預設 `/var/lib/freebie-tracker/collector-state.json`），與控制檔分開，避免兩個服務同時寫同一個檔案。第一次沒有 state 時視為到期；成功後等 `interval` 分鐘；失敗保留 `attempt`，最多等 60 分鐘重試；即使 tracker 為了保留錯誤 diff 而以 0 結束，只要全部來源都失敗也不算成功。這個規則與 tg-group-digest 的群組摘要排程相同。控制檔或 state 檔不含憑證，都用原子取代寫入並設為 `0640`，供跨帳號面板狀態顯示。

中央排程版本的 systemd 安裝方式：

```sh
sudo install -m 644 deploy/freebie-tracker.service deploy/freebie-tracker.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now freebie-tracker.timer
```

`deploy/freebie-tracker.service` 已設定 `FREEBIE_SCHEDULE_CONTROL=/var/lib/freebie-tracker/collector-control.json`。不使用中央排程時，不要設定 `FREEBIE_SCHEDULE_CONTROL`；wrapper 會維持原本「timer 啟動就抓取」的行為。使用 `deploy/` 內的 timer 時必須搭配 tg-group-digest 控制檔，否則 collector 會一直判定未到時間。

## 選用：匯出抓取狀態

設定 `FREEBIE_STATUS_OUTPUT` 後，wrapper 會在本次抓取差異存檔後寫出 JSON。未設定時行為不變；匯出失敗會保留既有快照，不阻斷收集或中央 AI 處理。也可用**合成差異檔**手動測試：

```sh
python3 export_status.py --diff /path/to/fixture-diff.json --output /path/to/freebie-status.json
```

輸出目錄須先存在，由服務帳號控制。檔案預設為 `0600`。若日報 Web 與 Freebie 使用不同帳號，可用專用群組與 setgid 交接目錄（例如 `2750`），並設 `FREEBIE_STATUS_GROUP_READABLE=1`，手動匯出則加 `--group-readable`，檔案會是 `0640`。這份 JSON 只供面板顯示收集器健康狀態；中央 AI 需要的是 `history/` 的時間戳差異檔，不是這份統計。日報 Web 的 `TG_DIGEST_FREEBIE_STATUS` 可指向輸出檔的絕對路徑。

```json
{"generated_at":"2026-12-09T08:00:00Z","status":"partial","counts":{"new":2,"changed":1,"removed":0,"errors":1}}
```

`generated_at` 是 UTC 匯出時間；差異檔有錯誤紀錄時為 `partial`，否則為 `ok`。計數只代表抓取結果，不代表 AI 處理或推播送達。東京 ARM 正式機器已啟用此匯出；其他環境可不安裝。
