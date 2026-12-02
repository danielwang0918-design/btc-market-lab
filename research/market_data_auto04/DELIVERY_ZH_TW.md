# MARKET-DATA-AUTO-04｜資料基礎設施研究交付

編製日期：2026-12-02（台灣）。狀態：**離線測試與跨 Run 持久化驗證通過；真實資料供應驗收仍 BLOCKED**。
已完成兩次實際手動 Actions；詳細證據見本文件末段及 ACCEPTANCE_EVIDENCE.json。
兩次執行的程式版本均為 d7928ed2e3559d3b720e8aa8f350bdfe0251713e。
後續報告提交僅更新交付文件，不改變已測程式、測試或工作流。
Artifact 的 acceptance.json、tests.json、REPORT_ZH_TW.md、quality_issues.json
及 SHA256SUMS.json 保留每次執行當時的完整證據。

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

新增測試檔含 32 項離線案例，涵蓋使用者列出的全部 12 項要求。
兩次手動執行均完成此分支全部 70 項 unittest（新增 32、原有 38），失敗/錯誤/跳過皆 0。
這個計數只涵蓋本次參考分支，不代表其他歷史研究分支的全部測試。
沒有刪除、放寬或跳過既有測試。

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

## 已完成的實際驗收

使用者完成 GitHub 網頁登入後，已透過網頁執行兩次 workflow_dispatch；
未使用本機 Mac Terminal。兩次原 append job 均 skipped，僅開發分支驗收 job 執行。

| 驗收 | 第一次 | 第二次 |
|---|---|---|
| Run ID | [46814116324](https://github.com/danielwang0918-design/btc-market-lab/actions/runs/46814116324) | [46814266138](https://github.com/danielwang0918-design/btc-market-lab/actions/runs/46814266138) |
| 實際開始時間（UTC） | 2026-12-02 05:02 | 2026-12-02 05:03 |
| 完整測試 | 70/70，失敗/錯誤/跳過 0 | 70/70，失敗/錯誤/跳過 0 |
| 合成整合、同 Run 還原 | PASS | PASS |
| 跨 Run 還原 | NOT_RUN（首次無前次） | PASS，從第一次 Artifact 還原 |
| Artifact ID | 15573330118 | 15572666926 |
| Artifact bytes | 36299 | 48396 |
| 合成市場 K 線 | 6 | 6 |
| 合成衍生品快照 | 10 | 10 |
| 原始回應紀錄 | 12 | 24 |
| SQLite integrity_check | ok | ok |

第二次在全新 runner 核驗第一份 ZIP digest、逐檔 SHA256、DB byte/logical SHA、
外鍵/完整性/原始回應後還原。重播固定合成資料，市場筆數保持 6/10，
raw receipts 從 12 增至 24。未用同一次執行的 round-trip 冒充此跨 Run 結果。

Artifact ZIP SHA256：
- 第一次：2c1ae4a68d5a6251597cc6082b8d9fc08522a6811c0b76b2335553bd59132367
- 第二次：09d106f9bccfc5098cffc40e0eee7852f853db89218d0e14dc1ca8f225936b83

backup.sqlite byte SHA256：
- 第一次：0b54490ec21ee2a767a5192ecc8a46ce8e91b788c543ea1a36eba783619dc6f4
- 第二次：ab562897b9ab17808f3e044fbef8f833f4c6824e57290f20d9db018cb3fe2529

第二份 DB logical SHA256：
868ef464a965d9169aa9391158c6786ff67370d6c78aa3b35bb98df6d535538c。

### 資料品質與真實來源結果

第二次稽核 integrity_check=ok，hash/provenance 檢查通過；
DB 共 62 筆品質紀錄，保留未收盤排除、有限歷史、缺觀測時間、待確認單位、
延遲 OI 與授權 gate 等證據。這些紀錄包括合成測試情境，不代表真實市場異常統計。
研究層真實筆數為 0，不能用 6/10 的合成筆數宣稱取得真實行情。

| 來源 | 本次 smoke 結果 | HTTP | 新真實資料 |
|---|---|---|---|
| Kraken | skipped：RAW_ARTIFACT_PERMISSION_PENDING | 未送出請求 | 0 |
| Hyperliquid | skipped：RAW_ARTIFACT_PERMISSION_PENDING | 未送出請求 | 0 |
| Deribit | skipped：COLLECTION_PERMISSION_PENDING | 未送出請求 | 0 |

來源 gate 是實際執行結果，不是 HTTP 403/451；403/451/429 的通過項目為離線模擬測試。
舊 Run HTTP200 與原始 SHA256 僅作先前證據，不當成本 PR 的新真實市場數據。
跨 Run 持久化目前只驗證合成資料庫，不能延伸宣稱長期真實供應已驗收。
目前 Actions 有一項 Node20 action metadata 棄用警告，runner 已強制以 Node24 執行，
不影響本次成功；沒有為消除警告新增無關工程修改。

## 尚未完成及驗收狀態

- 真實 smoke/行情持久化仍受上述收集或公開 raw 發布權限 gate 阻擋，尚未完成真實資料供應驗收。
- 正式私人長期儲存位置及來源許可尚未確定；Artifact 到期日為 2027-03-02，不作永久保存承諾。
- 三來源真實 raw 發布權限尚未通過；Deribit 個人用途範圍及 Hyperliquid 欄位單位仍待確認。
- 目前沒有交付「本 PR 已取得」的新真實行情，舊 Run 證據單列；不以合成資料代替。
- BTC 主標的已建模；ETH 輔助未加入此最小範圍版本。
- 沒有新回測、績效最佳化、自動下單、帳戶連線、付費儲存或自動合併。
