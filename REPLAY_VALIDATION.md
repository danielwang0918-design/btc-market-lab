# AI-RESEARCH-CORE-01｜回放驗收
第一階段只執行必要新核心單元／合成整合與既有真實包對帳，不重跑舊94項，不以合成結果宣稱市場有效。

重用P1-05 fill/net_per_unit/exit_price，費每邊10bps、滑價每邊5bps。
訊號確認且available_at後才進場，使用原1H路徑；同根Stop-first，跳過stop用更差open。
只有離線單位部位／事件，沒有帳戶、網路或下單adapter。
next_open／limit_touch皆明示研究假設，觸價不保證真實成交；限價模擬保守套用滑價。
限價入場與TP順序不能辨別時UNKNOWN。目標為預定固定R價位或事前確認結構，結構known_at不可晚於確認。
targets明訂價格及部位比例、總和1，可單一或TP1／TP2分批，entryTTL與hold期限分開。

原stop不可放寬。分批後net BE依已付費、已實現損益、剩餘部位、已知Funding計算下一棒stop；
gap及未來Funding仍可能淨虧損，沒有保本保證。
追蹤只用已收盤high/low，下一棒才生效，不以本棒high回推本棒stop。
MFE／MAE退出棒極值先後不明保留上下界，不把整根極值冒稱持倉期間已發生。
Funding分開：spot不適用；衍生品未知為null，保留ex-funding數字，不補0。
本階段只用合成明確cash-per-unit驗Funding算式，不使用未核驗歷史單位。
方向正確卻停損只在預定horizon與完整成熟路徑事後計算，絕不改決策。
保留CANCELLED、EXPIRED_NOT_FILLED、UNKNOWN及缺失／未成熟；UNKNOWN不是零或虧損。
早停閾值預定，stop／TP原因和淨損益分開。

統計提供Expectancy、PF、勝／淨虧損率、stop／TP1／TP2、早停／浮盈後停損、成交率、
事件期望值及MFE／MAE界限。獨立有效N留UNKNOWN，不能用模型列數替代。
PF無虧損留null及原因；未知不進已知績效分母。
重用AA固定28日calendar block、1000次、seed808 Bootstrap；共同event／anchor／label_end／split配對，
跨分段標籤purge。Holm包含完整預定比較族，缺p值仍占族大小；不以Test選參數。
MDD／連虧只由合法cashflow序列計，不把重疊事件R偽裝組合NAV；時間區塊也不是獨立性證明。

測試含UTC週月／閏年／DST、缺棒／未收盤／來源隔離、confirmed Pivot／prefix不重繪、
新週期轉接、OR／AND／順序／共享事件、Stop-first／費滑價／gap／分批淨BE／追蹤因果、
限價順序未知／Funding／未知分母、配對／校正、帳本不可重寫／竄改／截斷／未來／假前瞻時鐘。
實際數量以tests.json為準；失敗令Run失敗，保存failure.json與部分完整包。
沒有新正式市場案例或前瞻紀錄，REAL-MARKET-EVIDENCE正式研究完整性仍BLOCKED。
