# MARKET-DATA-AUTO-04｜資料基礎設施研究交付

編製日期：2026-12-02（台灣）。狀態：**程式草案；等待手動 Actions 實際驗收**。
本文件不是已通過的測試報告；每次實際結果以 Artifact 的 acceptance.json、tests.json、
REPORT_ZH_TW.md、quality_issues.json 及 SHA256SUMS.json 為準。

## 開發前檢查

參考分支 research/market-force-05-data 固定基底：
60204f9b8310c646fba714af2cd5df887d14448e。
倉庫遞迴檔案樹沒有 AGENTS.md；工作目錄及其上層候選位置讀取均不存在。
已閱讀現有三個主要內容：Binance 收集器/研究測試、market_force_05 官方封存下載及 checksum
核驗程式、MARKET-DATA-AUTO-01/02 連通性探測流程。現有程式沒有持久化 SQLite
或三來源分開入庫流程，因此只增加獨立 market_data_auto04 套件。
不重寫 Binance 封存下載器，也不接入策略/凍結模型。
新分支 research/market-data-auto-04；Draft PR 以參考分支為 base，避免夾帶其全部研究改動。

## 資料庫 schema

完整可執行 DDL：market_data_auto04/schema.sql（schema version 1）。

| 表 | 內容與重要限制 |
|---|---|
| data_sources | 交易所、BTC/USD、原生代碼、商品、原生單位、官方文件、收集/研究/發布權限、profile SHA、持續性 403/451 停止狀態 |
| raw_responses | 每次請求獨立 UUID、原始 BLOB、SHA256、bytes、HTTP、方法/URL/請求、請求/接收時間、run/source；禁止 UPDATE/DELETE |
| market_candles | 1h/4h/1d、UTC 開盤/排他收盤時間、精確十進位文字 OHLCV、原生 BTC 成交量、USD/BTC 價格、觀測/接收/可用時間 |
| derivative_snapshots | 個別 OI/funding/premium/mark/index 指標及原生單位；有效觀測時間可空，回應容器時間另存；不合併交易所 |
| collection_runs | 自有執行 UUID、GitHub Run ID、commit、實際起訖、模式、前次備份 SHA256、結果 |
| data_quality_issues | 缺值、時間異常、缺棒、未收盤排除、HTTP、授權、單位、觀測時間等稽核證據 |
| backup_manifest | 一致性備份 ID、建立時間、檔名、外部 manifest 指向、邏輯 SHA256 |

兩個 research_* views 僅回傳 data_kind=real、research_permission=approved、
units_verified=1 的資料。目前三個來源的研究權限均 pending，因此正式研究層預期為空。
合成資料有獨立 source_id 後綴與 synthetic 模式，永遠排除於研究 views。

市場紀錄按來源/交易對/商品/週期/開盤時間去重；快照按來源、指標、
已知觀測時間或缺時快照內容指紋去重。同一自然鍵價格變動只記衝突、不覆寫。
每次回應仍獨立留存，重複 API 呼叫不會被誤認成沒有發生。
decimal 文字不經 float 四捨五入；NULL 不填零，真實零成交量保留並警示。
入庫使用 SQLite transaction，失敗整批回滾；原始證據在之前獨立提交。

## 來源與實測邊界

先前 Run 46807521817 在 2026-12-02 04:07 UTC 的成功證據如下；
**這些不是本 PR 新實測或新單元測試的結果**。

| 來源 | 舊實測 HTTP/bytes | 舊原始回應 SHA256 |
|---|---:|---|
| Kraken BTC/USD 1H | 200 / 59706 | dbc08c3e352d486cd0bfc71700623d16bfc09baffde9dc317ae0f450b739c80b |
| Deribit BTC index | 200 / 165 | f803c55eb1d293af74473889b385c9999da02e1c08505b7bfd7c53760780046d |
| Deribit BTC perpetual | 200 / 887 | d85a3bf5ae42f3e98b1a57bd095c7acd21e0fd35dce944d45ebd54f4c0627c97 |
| Hyperliquid context | 200 / 72726 | 308bed1e7e62da2179da2d36833e88e825164137713d725c63a2536220636fd4 |

舊 Artifact ID 15569646082，ZIP SHA256：
aa09450c7b2ec290a29779410f1280f35f2443219189252661f699cd305d761f。
另核對 Run 46806913946，其 Binance/Bybit/OKX 受限即時 API 不作本次重試或繞行。
Bybit 歷史成交檔只確認過目錄，檔案尚未驗證；本次不宣稱已收集。

Kraken OHLC 最多最近 720 列，最後一列官方明示為未收盤，永遠排除。
BTC/USD 的 USD 報價與 Binance USDT 不同，不能替代其模型輸入。
Hyperliquid metaAndAssetCtxs 沒有交易所觀測時間；openInterest 原生單位與 funding
欄位期間仍待逐欄確認，不假設 OI 是 USD、不年化 funding。
Deribit inverse OI 原生 USD，但官方目前明示 OI 固定延遲 8 小時；
ticker timestamp 是容器時間證據，不被冒充成 OI 有效觀測時間。
其 current_funding 不與 funding_8h 混用。

公開 API 可讀不等於有公開散布權。此倉庫是公開倉庫。
Deribit 條款市場資料原則限個人用途，其他用途需事先書面許可；
Kraken/Hyperliquid 的公開 Artifact 散布權仍未確認。
sources.py 分開記錄 collection_permission、research_permission、artifact_permission；
目前 live_smoke 會輸出明確 skipped 與原因，**不向未通過收集/原始發布 gate 的來源送出請求**。
不得靠輸入旗標將 pending 改為 approved。需有可核驗的授權證據及新版本 source profile，
在獨立審查後才可啟用真實收集並發布原始 Artifact。不得購買授權或代接受法律條款。

官方依據（閱讀日期 2026-12-02）：
- https://docs.kraken.com/api-reference/market-data/get-ohlc-data
- https://support.kraken.com/articles/206548367-what-are-the-api-rate-limits-
- https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint/perpetuals
- https://hyperliquid.gitbook.io/hyperliquid-docs/trading/funding
- https://docs.deribit.com/api-reference/market-data/public-ticker
- https://support.deribit.com/hc/en-us/articles/31424939178397-Funding-Specifications
- https://support.deribit.com/hc/en-us/articles/25944532191645-Deribit-Exchange-Membership-Terms-Deribit-FZE

## 手動驗收及強制案例

新增測試檔含 32 項離線案例，涵蓋使用者列出的全部 12 項要求；
「有測試定義」不等於已執行通過。完整 suite 由 unittest discovery 執行，
不只挑本次新增測試，也不刪除或跳過既有測試。

| 要求 | 驗證重點 |
|---|---|
| 重複收集 | 同內容重跑市場筆數不變，raw receipts 增加 |
| 未收盤 K 線 | 三週期排除當根及 Kraken 最末列 |
| 缺失欄位 | 快照缺欄位無零值補造；OHLC 缺欄位拒絕批次並留原始回應 |
| HTTP 403/451/429 | 跨呼叫持續停源；Retry-After；過長等待直接停止；有限重試 |
| 時間戳異常 | 未對齊、未來時間、時鐘倒退 |
| 原生單位隔離 | 同名 OI 在不同來源仍保留 USD/API 原生未確認等不同單位 |
| 原始回應竄改 | SQL 不可覆寫；離線竄改偵測；匯出檔不覆寫 |
| rollback | 第二根失敗時第一根也回滾，raw 證據仍在 |
| 備份還原 | SQLite backup API、byte SHA、邏輯 SHA、integrity、拒絕壞檔/覆寫 |
| 交易所隔離 | 同名 mark/OI 不跨來源合併 |
| 跨次持久化 | 不同 DB instance 還原及重跑；另以兩個實際 Actions Run 驗證 |
| 未來資訊 | available_at 至少為首次真實接收時間；事後補抓不能提前可用 |

步驟：
1. 手動選擇 research/market-data-auto-04，執行既有
   prospective-daily-archive.yml 的 branch-only 驗收入口。
   這只是讓未合併工作流可從已登記 workflow_dispatch 入口啟動；新 job 僅內容/Actions 讀權限。
   原 append job 僅允許 main，避免開發分支誤寫正式封存。
2. 首次 previous_run_id 留空；live_smoke 可 true 以核對 permission gates。
3. 成功後第二次手動填入首次 Run ID，還原其 Artifact 後重跑。
   第二次必須有新 Run ID，cross_run=PASS、無重複市場筆數、更多原始接收證據。
4. 取得兩次實際 Run/Artifact ID/digest，更新 PR 驗收表。沒有第二次就不能稱跨 Run 通過。

新市場驗收 workflow 只有 workflow_dispatch/workflow_call；沒有 push/PR/cron 觸發。
原排程檔在開發分支的最小入口調整不會變更 main 的執行版本。
未修改 main、原始 Genesis、凍結 CSV、模型、既有研究輸出。

## 持久化及長期備份方案（待驗收，尚未部署）

Actions runner 是暫時環境。每次明示指定前次成功 Run，
驗證 GitHub ZIP digest 與逐檔 SHA，再驗證 SQLite byte/logical SHA、integrity 及外鍵，
還原到全新路徑。結束使用 SQLite backup API 產生一致性備份。
外部 JSON 保存資料庫 byte SHA，DB 內僅保存邏輯 digest 及外部指向，
避免「檔案存自己的 SHA」的循環定義。原始回應另行逐檔匯出及驗證。
HTTP403/451 的封鎖狀態也隨備份還原，不會在下一批偷偷重試。

Artifact 90 天到期，也可能被刪除，不是長期保存承諾。
建議由使用者選擇免費、私人且持久的自有主機/儲存；研究資料與公開程式分開。
一個寫入程序、每批 transaction、每批一致性備份，留三份副本、兩種媒體、一份離線。
定期還原演練要核對 logical digest、raw SHA、資料範圍及來源停用狀態。
不購買服務，不擅自新建私人儲存、發布資料或啟用正式定時任務。
回退只停用新收集入口、保留不可變備份；不回寫/覆蓋凍結資料。

## 尚未完成及驗收狀態

- 尚待兩次手動 Actions 實際執行、完整 suite 計數、artifact ID/SHA 驗證。
- 目前工具連線可管理 PR/commit，但沒有 workflow_dispatch 能力；
  瀏覽器 GitHub 未登入，須使用者完成網頁登入才可手動觸發。不使用 Mac Terminal。
- 三來源真實 raw 發布權限尚未通過；Deribit 個人用途範圍及 Hyperliquid 欄位單位仍待確認。
- 目前沒有交付「本 PR 已取得」的新真實行情，舊 Run 證據單列；不以合成資料代替。
- BTC 主標的已建模；ETH 輔助未加入此最小範圍版本。
- 沒有新回測、績效最佳化、自動下單、帳戶連線、付費儲存或自動合併。
