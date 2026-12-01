# LIVE-DATA-03 排程部署與回退方案

本文件是部署提案；main 與正式排程未變動。先交付並驗收 MARKET-01 真實統計，再決定是否啟用每小時供應。

## 核准前可審閱範圍

- 將 `deployment/live-data-03-hourly.yml.proposed` 複製至 main 的 `.github/workflows/live-data-03.yml`，僅新增這一份市場資料工作流程；原每日前瞻封存排程另案處理。
- 工作流程使用完整固定程式 commit SHA；不追蹤移動分支。GITHUB_TOKEN 只有 contents:read、actions:read；市場 API 僅公開 GET，不需要交易 API 金鑰。
- 每小時第 10 分鐘執行，台灣亦為每小時 :10。GitHub 排程可能延遲；每次以實際伺服器時間向下取完整收盤時段，不假造準點觀測。
- 工作併發群組一次只執行一批，不取消正在保存證據的執行。
- 首次啟用從已驗收 artifact 恢復；之後從 main 此工作流程最近成功 artifact 恢復。校驗 GitHub ZIP digest、SHA256SUMS 與 LATEST 的 state hash；缺失或過期時停止，不能默默重設歷史。
- 每次保存所有舊排名及進出名單；原始 50 個交易對資料、停牌證據及原 artifact ZIP 保留。每個來源獨立擷取與核驗重疊，新增幣種才做歷史初始化。

## 驗收與發布

1. 審閱固定版本及實際 Run、Artifact、逐檔雜湊、純加密池與宏觀隔離結果。
2. 核准後才提出 main 工作流程檔的實際單檔變更；使用候選檔指定的 seed Run 與程式 SHA。
3. 啟用後先手動執行一次，驗證恢復鏈、完整 150 份純加密檔與 OKX 六份獨立備援；下一小時確認新增已收盤 K 線及未重複。
4. 不通過的執行保存 artifact 與錯誤，但不成為下一次的 accepted state；既有 SNDKB 宏觀異常持續保留，不以刪除換取整批 PASS。
5. 可計算指標的歷史門檻與品質門檻分開：例如 1D 少於 200 根可通過資料品質，但 EMA200／趨勢仍為 null。

## 回退

- 停用新增的 hourly 工作流程或移除其 cron；不影響原每日封存。
- 將固定程式 SHA 與種子 state 指回上一個已驗收版本和 artifact，保留所有失敗、排名及市場快照，不刪除或重寫任何資料。
- 在 Actions 以唯讀方式重跑恢復驗證，通過才重新啟用。
- 新版分類或計算定義需新版本標記，不能改寫已交付的歷史報告。
- Artifact 保存 90 天。每小時成功狀態會接續排名、CSV 與來源證據，但 Actions 的容量及保存期限仍有限；長期正式運行前須另核准不可變的長期保存位置與定期封存搬移。缺失的原始證據不得重造。

## 研究交接

`LATEST.json` 指定本包最新快照。其下 `market_01_statistics.csv`／`market_01_statistics.json` 含所有交易對及週期；依 `pure_selected` 篩純加密池，依 `category` 取宏觀／包裝型觀察。
`not_computable` 與獨立 JSON 列出缺值原因；不得把空值轉 0。
主行情與 OKX 資料不可直接拼接。MARKET-01 為描述統計，未驗證交易優勢。

候選檔固定程式 SHA：`c7fca72d1e21e5cfe94cd2a2591f81d81ea180a8`；首次恢復 seed Run：`46638380471`。此 Run 必須實際成功並核驗 artifact 後才能部署；失敗不可繼續。

候選排程的 state.commit 記錄固定 checkout 程式 SHA；LATEST.json 另列 workflow_commit，區分 main 排程檔版本與實際研究程式版本。
