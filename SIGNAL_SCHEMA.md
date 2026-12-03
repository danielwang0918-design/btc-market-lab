# AI-RESEARCH-CORE-01｜訊號及組合介面
|欄位|定義|
|---|---|
|signal_id|原事件ID、參數SHA、因果價格prefix SHA產生的穩定ID|
|symbol／timeframe|八幣／八週期UTC，不混交易所／商品|
|kind／direction|原detector分類；Swing high/low仍為結構方向，不擅改交易多空|
|formed_at|形態所指原棒open；不代表當時已可知道|
|confirmed_at|原detector確認棒inclusive close ms|
|available_at|輸入與確認棒全部可用時間，至少confirmed_at+1|
|reference_price|原參考價，沒有為null|
|zone_low／zone_high|原區域，沒有為null|
|invalidation_price|未定正式失效政策為null，交易研究需另凍結，不虛構|
|evidence|原逐棒角色／時間／OHLCV，不能晚於確認|
|detector_version|market-structure-v2及adapter版本|
|parameters_hash|left/right、OB lookback、2B窗口canonical SHA|
|source_data_hash|截至確認的連續價格prefix，沒有未來棒|
|raw_source_refs_at_confirmation|來源CSV SHA／行號；完整依賴由data及prefix追溯|
|legacy_event_id|原事件映射|

Swing／BOS／OB／FVG／2B完全呼叫原market_structure._analyze_interval。
內部價格判斷不限制週期；轉接先驗原生UTC／收盤／連續性，不把時間改成人工索引或改舊常數。
確認Pivot須等right bars，缺口重置；OB/FVG是價格幾何，不代表機構操盤或交易優勢。
預留UNKNOWN獨立介面：CHoCH、MSS、Displacement、Liquidity Sweep、EQH、EQL、Breaker Block、
Premium/Discount、OTE、Po3、Harmonic、Elliott。尚無正式凍結規格，不自創偵測器。

## 組合
leaf明訂symbol／frame／direction／TTL／as-of／coverage；完整無訊號FALSE、缺資料UNKNOWN。
OR有真實TRUE即TRUE，AND有完整FALSE即FALSE，其餘UNKNOWN並保留原因。
SINGLE／AND／OR／SEQUENCE可組任意數量及多尺度；沒有全域所有工具同時成立限制。
SEQUENCE要求確認及可用時間遞增且在預定跨度內，同時觸發不冒稱先後。
同市場事件共享market_event_id，各模型保留不同列，不算多個獨立樣本。
hypothesis必須預定entry、stop、take_profit、invalidation、fill、holding_horizon、
comparison_family、Train/Validation/Test、資料SHA及計算前凍結時間。
方法凍結時間不冒稱歷史前瞻登錄；未知訊號、規則或資料不產生正式交易結論。
