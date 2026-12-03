# STOP-LOSS-ROOT-05-DATA
只補充資料、驗收覆蓋率，不重新執行原研究或修改策略／止損。

原始研究包取自「開始市場模擬」ROOT-05原回覆，未改寫原包；29351 bytes，
SHA256 09ab482322953a4f07a32828ee1d4e65192b1b2259f56a45ed346efc30278d78。
先行Actions Run47097337670／Artifact15714740447已讀出1230事件、28961去重1H鍵、513月檔及八幣原CSV hash。

沿用PR31 research_core.data／audit的SHA、資料來源／完整性、CSV輸出；原1H seed與lock按固定commit讀取；
沿用60204f9的smoke.get／verify／selftest，沒有重開收集器或研究引擎。
只增加需求清單轉接、官方12欄解碼、微秒時戳、原OHLCV精確比對、成交量守恆及覆蓋率。
原包precheck.py只保存／閱讀，沒有執行其外部ROOT04相依或重建交易。

先驗原24CSV及ROOT05八CSV的SHA、列數與原始24H完整性，再擷取原manifest；
403／451停止同來源新請求；429／網路錯誤最多3次；無代理或其他交易所替換。
月檔404僅允許同Binance Spot官方日檔補所需日期，各自CHECKSUM核驗；保留原404。
所有取回原ZIP／CHECKSUM／HTTP錯誤與嘗試時間留下紀錄，不把缺值填0。
2025起微秒先驗inclusive close，再轉毫秒；錯誤邊界不可截斷成合法時間。
主動買入為官方報告欄位，賣出=總量−買入、delta=買入−賣出，base／quote分開。
任一需求棒不一致／無法核驗，其整事件窗UNKNOWN；不刪異常以通過覆蓋率。
所有資料標retrospective_backfill及真實received_at，不宣稱當時可取得或前瞻登錄。
原始事件窗口終點fill_ms，包含signal之後的棒必須明列，不可回填到原訊號決策時。

Actions手動audit／collect兩階段，沒有新排程；main與PR31不修改、不合併。
交付REPORT_ZH_TW.md、flow_bars.csv、event_volume_windows.csv、event_bar_lineage.csv、
coverage_by_asset.csv、missing_required_bars.csv、unknown_events.csv、
acquisition_log.json／http_responses.json、全部差異與來源／方法SHA、完整ZIP及獨立SHA。
真實資料另逐棒／逐窗重核，合成安全測試不冒充市場研究成果。
