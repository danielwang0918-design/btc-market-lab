# AI-RESEARCH-CORE-01｜資料稽核
本階段驗資料來源及聚合，不執行新策略。實際數量、SHA、排除紀錄由Actions交付，metadata與合成測試不代替CSV核驗。

## 固定來源
- Run43974884735／Artifact14280058200：233297830 bytes，SHA256
  6f7120ca7c3866a2126afab4745cb8440f7562a45dc96ffb142a8fdd030e2380。
  驗原bytes、CRC、重複member，保存巢狀24CSV完全匹配凍結SHA的路徑。
- 原歷史commit0f424ae4011d433675ac4a0d8a871f938d15e12b，
  frozen_history_v1.zip SHA256 61da24e22287d91e506ef373f2ecb008ff5e168632a99c639fbd96846abb2f2a。
- PROSPECTIVE_LOCK_V1.json SHA256 42c0d049a8f277934b2908767869e1c6830009c47f346463140c9abac7549dbf。
  原24CSV逐檔bytes／SHA／列數／symbol／週期／來源。
- Genesis沿用verify_record驗canonical record SHA、與lock一致性：
  f96c42b9e1d3dc1224cdf01d0f05ec54be90a4e6cc60e9d535770be9321249f0。
  原檔Git blob SHA1 ddccdf3088e389c14e164058621dd4d729ec76d0；原檔SHA256另外輸出，不混稱record hash。
- 最新AA Run47065254531／Artifact15699142175：6318567 bytes，SHA256
  c85d66327a732944a1c0b3991809b44ab2a323db48cc620260f54cf8fea2dcf8。
  原verify.py核38檔／2038預測／203800鄰居／2029共同Brier，不執行研究。

## 八週期資料層
BTC ETH SOL BNB XRP DOGE ZEC NEAR，全部從原有效1H聚合1H／2H／4H／8H／12H／1D／1W／1M。
Bar保留venue、product、OHLCV（base volume）、UTC open/end_exclusive、available_at／basis、data_mode與source_refs。
每列有原檔SHA／實際CSV行號；bar_hash只含當時價格／時間內容，未來追加不改既有ID。
訊號source_data_hash是截至確認的連續價格prefix；原CSV封存SHA另存追溯。

輸入時間須aware並轉UTC；固定小時以UTC00對齊，日00、週一00、自然月1日00。
1M大小寫敏感，1m為分鐘而拒絕。測閏年、跨年與DST，UTC桶不隨夏令時間改變。
要求有序唯一、已收盤、正價格、有限OHLCV、合法high/low、正成交量；零量／異常逐列隔離、原檔保留。
重複／順序歧義直接FAIL，不任選一列。大桶必須有全部連續1H；整桶缺失／邊界不足／未收盤另列。
不插補、不用未來資料修缺棒；原生4H／1D只讀核驗，不混合新序列。
缺資料是UNKNOWN而非策略不成立。原資料截至2026-11-16附近，非最新行情；新鮮度按真實稽核時鐘輸出。

## 訂單流與衍生品
只讀AA原包內四個來源Artifact，存實際CSV欄位、首末原列、列數、SHA及原擷取receipt。
無新API呼叫；舊HTTP200／451／404不宣稱當前連線狀況，不規避403／451。
原24CSV若無taker欄位，絕不以漲跌K線成交量冒充CVD。
官方kline可能含taker buy base/quote；total−buy為計算的taker sell，非獨立直接賣方feed。
CVD需另凍結累積reset，本階段不計算。OI／Funding／Mark即使有短期原始資料，當時可取得時間／單位未明則隔離。
Liquidation歷史UNKNOWN；basis未計算；不得跨交易所直接替換Binance模型輸入，缺值不填0。
官方[Binance public-data README](https://github.com/binance/binance-public-data/blob/master/README.md)
列kline欄位及2025起Spot微秒時間尺度；原尺度保留，不直接當毫秒join。
UTC aware見[Python datetime](https://docs.python.org/3/library/datetime.html)。
文件不是歷史發布時間證明；衍生品正式特徵層保持BLOCKED。

## 輸出與保存
original_24_csv_audit.csv、reference_archive_csv_lineage.json、quarantined_raw_rows.csv、
derived_64_series_coverage.csv、excluded_aggregate_buckets.csv、orderflow_derivatives_audit.json、data_audit.json及SHA256SUMS.json。
完整ZIP包含原233MB封存、24CSV種子、Genesis與最新研究包；Artifact90日不是永久備份。
建議另存兩處唯讀儲存與獨立checkpoint；本次不啟用付費或定時服務。
