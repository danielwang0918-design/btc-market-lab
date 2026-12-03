# REAL-MARKET-EVIDENCE｜永久研究原則
交易理論、策略、訊號、參數及AI判斷均須以可追溯真實市場資料支持。
禁止捏造行情、成交量、訂單流、清算或績效；禁止以教材、假設路徑、成功案例精選或價格形態證明優勢／機構操盤。
禁止事後改寫原始判斷或以未驗證參數宣稱有效。

正式研究必須提供：
1. 原始來源與完整性核驗。
2. 大樣本統計與對照組。
3. 成功及失敗案例逐筆K線。
4. 未成交、錯過行情、方向正確卻停損案例。
5. 訊號確認時間、當時可取得資訊及原始判斷。
6. 前瞻模擬紀錄與後續覆盤。
7. 限制、反面證據、未通過項目。

缺少真實來源的依賴結論都須UNKNOWN／BLOCKED。完整性門檻也不自動等於經濟或統計優勢。
只做市場分析、歷史回測及模擬交易；不得開發實盤執行。合成驗收不是正式市場研究。
本階段沒有啟動正式前瞻研究，不得把歷史重播時間當成前瞻登錄。

## Market Evidence Ledger
重用P1-08C原子封存／鎖／fsync／拒絕覆寫／SHA鏈，新增獨立八週期語意介面，原登錄規格不變：
headers → events / hypotheses → judgments → paths → outcomes → reviews。
每筆有sequence、registry_id、writer recorded_at、previous_sha256、payload、record_sha256。
事件、假設、原始判斷、價格路徑、結果及覆盤分開；原始判斷和結果不可重寫。
多模型共享market_event_id，各自hypothesis_ref／judgment保留，不算多個獨立市場事件。
mode明確區分synthetic_test、historical_replay、prospective_simulation。
只有合成模式可注入時鐘；真實模式使用寫入者實際UTC時鐘。
歷史decision_at僅為重播as-of，recorded_at仍為現在；前瞻decision_at由寫入者設定，
須在observation_start前原子封存，事件須有recorded_receipt，不能用歷史close proxy冒充實際接收。
checkpoint另行保存；整鏈被替換／刪除的風險仍在，SHA不是外部時間公證。
每個正式研究另須凍結資料、比較組、參數、成本、分段、標籤及多重比較族；不得以Test選參數。
