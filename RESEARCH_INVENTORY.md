# AI-RESEARCH-CORE-01｜研究與模組盤點
2026-12-03。只讀GitHub、可讀Codex chat狀態及Actions。完整分支SHA與30個open PR快照：
research_core/repository_inventory.json。未觀察到其他活躍核心修改；可見範圍不是全系統鎖。
另個BTC策略驗證chat未載入、最後中斷，其任務為只讀封存；沒有寫入其工作區或分支。

base：research/ai-adaptive-01a，beba5cd0c7bb0c6aa73ffd0e092ca176c2d73916。
既有P1唯讀checkout固定ea7cc6b7af81f9a8f4720ea83df9f818a699f6de。
base沒有root AGENTS；完整保留P1 AGENTS限制，再加入本次使用者永久原則。
本次八週期授權只用於新研究core，正式策略三週期不變。

|項目|狀態|既有證據／沿用|本次處理|
|---|---|---|---|
|mtf-bos-ob-retest-v1／P0|已存在、凍結|PR6 / e98c32117f7686d18d9e5a489433e0df5e16ed42，historical_backtest／market_research|不修改、不重播正式策略|
|P1-01～04|既有方法及結果|K線形態、區域、MA200/ATR、RVOL，PR7～11等|保留，不重跑|
|P1-05／06A／06B|已存在|有限資金、價格風險、逐筆停損診斷|沿用p1_portfolio的fill/net_per_unit/exit_price；只做合成成本對帳|
|P1-07|已存在|20日假突破／延續、LR gate|不當成FORESIGHT-03、不重訓|
|P1-08A|可下載核驗|Run43974884735 / Artifact14280058200，233297830 bytes|核原ZIP及24CSV巢狀來源，不重做狀態研究|
|P1-08B|已存在|PR22，330c87cc62252f8c1ee52756712954d5e0dfed30，價格路徑診斷|不重跑|
|P1-08C～08E|已存在，不能推定前瞻成果|PR23～25，journal、接收器、supervised pilot|重用Registry儲存，不啟動pilot|
|AI-ADAPTIVE-01A|已完成固定比較，未通過增量價值|PR30，Run47065254531；2038預測／203800鄰居／2029共同Brier|只讀原包、程式SHA與逐筆對帳；0新預測／模型|
|MARKET-REGIME系列|部分／原同名包缺件|P1-03/08A可重用|不得宣稱與缺件研究完全一致|
|TRADER-FORESIGHT系列／03模型|BLOCKED|四指定Run只有hash anchor，原係數／scaler／門檻／推論缺件|不重新訓練冒充|
|MARKET-MECHANISM／KEY-DISCOVERY／EV|部分／BLOCKED|AA原包research_catalog有31項去重|缺包不捏造期間、樣本或績效|
|LIVE-DATA01～03|既有PR26～28|行情、排名、分類、MARKET01|不重開系統，不用今日Top50倒推歷史|
|MARKET-DATA-AUTO-04|既有PR29|fb4e10c0a29193f1046b986cc4f9fdaf24078191，SQLite collector及備份|不重做，不部署|
|Swing/BOS/OB/FVG/2B|已存在|market_structure-v2|轉接統一schema／八週期，不改價格規則|
|CHoCH/MSS等未定義名稱|UNKNOWN|無已凍結正式規格|只保留獨立placeholder|
|組合研究|既有政策部分固定confluence|原P1獨立政策保留|三值SINGLE／AND／OR／順序／多尺度，無全域全部成立|
|八週期資料追溯|本次補齊|原24CSV及1H路徑|完整桶、自然週月、逐列來源hash；不插補|
|Market Evidence Ledger|本次語意擴充|重用P1-08C儲存；原嚴格schema只接受三週期／四kind|新增獨立八週期事件／假設／判斷／路徑／結果／覆盤，不改舊payload|
|正式新市場研究|NOT_STARTED|本階段僅必要核心／合成驗收|沒有新績效或前瞻紀錄|

## 新增證據與未完成
新增可核驗資料層、介面、回放成本／狀態、不可覆寫帳本及統計工具的程式證據。
原233MB包、24CSV、Genesis與最新AA結果對帳是來源／可重現性證據，並非新策略優勢。
舊Test反覆使用過，不是全新OOS；保留缺件及負面結果。
後續正式研究必須完成REAL-MARKET-EVIDENCE所有實證要求，不能用合成案例替代成功／失敗市場案例。
