# AI-ADAPTIVE-01A｜研究狀態與方法

**本輪已完成真實歷史比較與逐列對帳：固定K100未通過增量價值驗收。**
完整數字與限制見 [RESULTS_ZH_TW.md](RESULTS_ZH_TW.md)、去重表見
[DEDUPLICATION_ZH_TW.md](DEDUPLICATION_ZH_TW.md)，執行證據見 RUN_EVIDENCE.json。
原始FORESIGHT-03仍BLOCKED，缺失舊研究包的全面去重仍REVISE。

日期：2026-12-03。只做歷史機率研究，不改正式策略、不合併PR、不下單。
先提交 protocol.json，執行資料稽核；成功後另開 research Run 才計算歷史方向結果。

去重表見 research_catalog.json。文件可證不等於原始包已核驗；原始ZIP缺失保留REVISE。
可讀Chat「開始市場模擬」明示KNN尚未執行；本次只作可讀來源範圍內的新基準。
既有MA200/ATR/RVOL/ER/break20與LR不重做；原始FORESIGHT-03獨立BLOCKED。

資料取自既有frozen_history_v1.zip，核對24份CSV及原封存SHA256/bytes。
BTC三週期逐列品質稽核，異常隔離但原始檔不改寫、不補缺棒。
OI/Funding缺可靠歷史發布時間，完全不入模。
每日UTC00:00，使用已收盤1H/4H/1D。24H標籤不共享未來棒，但特徵與鄰居仍序列相依；
K100不是100個獨立試驗，需另報ESS與區塊區間。

A無條件機率；B沿用4H MA200狀態的歷史類別機率；C固定K100等權近鄰；
D不實作。標準化及搜尋只准使用當下已成熟Train樣本，Validation/Test不入庫、不挑參數。
Test已反覆開啟，只作歷史探索，不稱新OOS。完整定義見protocol.json。

不計算stop/target、交易資金曲線或參數尋優；Brier與校準不是獲利證明。
收盤邊界只作歷史可用時間代理，不是當時真實接收時間公證。
