# STOP-LOSS-ROOT-05-DATA｜最終交付

資料補充及驗收已執行。**完整1,230事件覆蓋驗收：FAIL；來源與雜湊：PASS；3個未核驗事件的後續研究：BLOCKED。**

## 實際結果

- 完整24H事件窗 **1,227/1,230（99.756098%）**。
- 去重1H棒 **28,958/28,961（99.989641%）**；29,520個事件-棒需求完整保留。
- 原24CSV SHA/bytes與lock、ROOT05八幣原1H CSV hash/列數及需求窗均核對；原1H共555,506列。
- 508月檔及10個官方日檔共518份ZIP/CHECKSUM核驗。5個2026-11月檔404由同Spot官方日檔補齊，無未解決HTTP來源缺口。
- HTTP200：1,036次；HTTP404：5次；沒有403/451或規避限制。
- 全來源列OHLCV對帳：370,839 MATCH、45 MISMATCH。45筆均保留，其中3筆落在需求窗，未放寬任何精度條件。
- 12項專項檢查全通過（不是市場績效）；真實逐棒守恆、逐事件合計及518份官方原始檔另行重核。
- 原交付包1,080個member SHA再次核驗通過。沒有新增策略、交易重播、參數搜尋或止損變更。

|幣種|完整事件窗|已核驗去重棒|
|---|---:|---:|
|BNB|144/144|3364/3364|
|BTC|196/196|4636/4636|
|DOGE|149/150|3524/3525|
|ETH|178/178|4217/4217|
|NEAR|150/150|3507/3507|
|SOL|146/147|3462/3463|
|XRP|136/136|3200/3200|
|ZEC|128/129|3048/3049|

## 未通過的三棒

UTC，數值為原始凍結CSV → 官方Spot月檔，不改寫原檔。

|幣種|open UTC|差異|
|---|---|---|
|DOGE|2021-12-27T07:00:00Z|volume：13633038.00000000 → 13629809.00000000|
|SOL|2022-04-13T05:00:00Z|close：104.62000000 → 104.63000000；volume：52498.74000000 → 52471.36000000|
|ZEC|2021-12-27T07:00:00Z|volume：2537.30100000 → 2507.34300000|

三個原事件身份：DOGE:1640628000000、SOL:1649858400000、ZEC:1640631600000，各23/24棒核驗，24H合計留空。
原始12欄行情回應、官方CHECKSUM、原CSV列號、差異與全部45筆證據均在交付包。
不能以新成交量搭配不一致的舊OHLCV冒充完整市場證據，也未用其他官方檔擇優取代差異。

## 交付下載

- [最終完整ZIP及繁體中文報告](https://github.com/danielwang0918-design/btc-market-lab/actions/runs/47117460581/artifacts/15725933600) — Artifact **15725933600**。
- 完整ZIP內含原始資料擷取包 `original_collection_complete.zip`（不改寫），其內有原交接包、24CSV種子、來源ZIP/CHECKSUM/HTTP回應、逐棒flow、1230事件窗及追溯、差異、測試與來源程式。
- 最終頂層另有 `REPORT_ZH_TW.md`、`result.json`、`target_mismatch_details.json`、`all_45_ohlcv_discrepancies.csv`、`missing_required_bars.csv`、`unknown_events.csv`、`coverage_by_asset.csv`、`SHA256SUMS.json`；各檔亦受最終ZIP SHA保護。
- 最終完整ZIP：49031082 bytes；SHA256 **d068ba8b218b332be4a6bdc12eaf7bd2f88c5b968494bbfa81a6c6e46ba5ce79**。
- GitHub Artifact ZIP（外層）：49042805 bytes；SHA256 **1516d0be9661749f5d42d60f4e2a13de85f54610774f2ceaf93da725d68c33bb**。不要混稱兩層SHA。

|階段|Run|Artifact|結果|
|---|---|---|---|
|原包輸入核對|[47097337670](https://github.com/danielwang0918-design/btc-market-lab/actions/runs/47097337670)|15714740447|PASS：原ZIP6檔與需求計數|
|實際資料擷取|[47116241137](https://github.com/danielwang0918-design/btc-market-lab/actions/runs/47116241137)|15727001633|未通過全覆蓋門檻，Run failure；資料與缺失均保留|
|只讀最終重核|[47117460581](https://github.com/danielwang0918-design/btc-market-lab/actions/runs/47117460581)|15725933600|核對流程成功，完整覆蓋結果FAIL；沒有新交易所請求|

實際擷取程式 **7fc159100484056b08485e0abb03b60ad7919dbe**；最終只讀核對程式 **eadcadb65825c0256ab74b98e718ddce8ff8a979**。
原collection狀態BLOCKED把5個已補齊的404也計入；最終把來源與資料一致性分開，完整覆蓋FAIL僅因3筆OHLCV不一致。原報告／狀態未刪改，保存在原封存內。

## 資料語意與限制

主動買入為官方Spot kline報告；主動賣出=總量−主動買入，delta=買入−賣出；沒有以K線漲跌推估CVD。
base／quote原生單位分開；2025起微秒先驗原始inclusive close邊界再轉UTC毫秒。
所有補抓標retrospective_backfill，保存真正received_at，歷史發布／當時接收時間UNKNOWN，非前瞻登錄。
依原清單窗口終點fill_ms，全部1,230窗含signal_ms之後已收盤棒，禁止將其回填到原訊號形成時的決策。
沒有重播或認證ROOT04既有績效；此階段不宣稱任何交易優勢。

main仍為3e82556cd2add416cd797b466fcfc0e2edaa86a7；Genesis封存分支仍為0f424ae4011d433675ac4a0d8a871f938d15e12b；PR31仍為d9138c1436866942b9859ae99deac77724a6bf29。
本次只讀原資料／沿用研究核心，沒有修改正式策略、止損、Genesis、原CSV或main，不使用Mac/Terminal進行研究計算，沒有交易帳戶、私鑰、付費服務、正式排程或自動合併。
Artifact90日保存至2027-03-03附近，應另存完整ZIP與獨立SHA。停在資料驗收，沒有進入策略尋優。
