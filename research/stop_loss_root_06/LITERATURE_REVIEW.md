# 停損風險與機率研究

## 停損政策、價格連鎖與訂單簿

### 1. Kaminski 與 Lo（2014）〈When Do Stop-Loss Rules Stop Losses?〉

[期刊 DOI 10.1016/j.finmar.2013.07.001](https://doi.org/10.1016/j.finmar.2013.07.001) · [MIT 書目與摘要](https://dspace.mit.edu/entities/publication/bb69ca4b-0cdc-487f-831d-63b2e84fafee) · [2013 年 6 月 28 日作者稿全文鏡像](https://www.smallake.kr/wp-content/uploads/2017/02/When_Do_Stop-Loss_Rules_Stop_Losses.pdf)

核對期刊摘要及作者稿的理論、實證資料與表格（PDF 第 3–4、25、35 頁）。作者用 1993-01-05 至 2011-11-07 美國 S&P 股指及十年期政府債券期貨日資料，研究組合累積虧損達門檻後降低股票曝險的政策，與原買入持有組合比較期望報酬及波動。

在原資產報酬獨立同分布且平均報酬較高時，退出該資產會損失期望報酬。報酬有正向持續性時，某些政策才可能產生正的報酬差。實證結果依觀察間隔而變。這是組合切換政策，無法直接估算一筆加密貨幣交易先碰哪一條邊界。

**本專案延伸**　在原始邊界不變下檢驗動能有無預測力，並獨立檢查預期淨 R。較低的 SL 機率本身不足以推出正淨 R。

### 2. Osler（2005）〈Stop-Loss Orders and Price Cascades in Currency Markets〉

[期刊 DOI 10.1016/j.jimonfin.2004.12.002](https://doi.org/10.1016/j.jimonfin.2004.12.002) · [紐約聯準銀行 Staff Report 150 作者稿](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)

核對期刊書目及作者稿的資料、事件比較與反應時間（PDF 第 3、7–8、17–18 頁）。作者使用 1996 年 1 月至 1998 年 4 月紐約交易時段的美元兌德國馬克、日圓及英鎊分鐘報價，並參考另一時段（1999–2000 年）單一銀行的 9,655 筆委託所呈現的聚集位置。以重抽樣比較匯率穿越整數價位及在附近反轉後的變動。

在停損單易聚集處，匯率走勢較快，反應較停利聚集處強而持久，主要證據落在小時尺度。報價與委託資料時段不同，無法逐筆連結同時觸發的停損，亦無法辨識 Binance 參與者意圖。

**本專案延伸**　只把原始紀錄可驗證的掃蕩時間、價位及後續已收盤走勢當作候選特徵。單憑影線或穿越前高低，不能證實停損連鎖、清算或操縱。

### 3. Cont、Kukanov 與 Stoikov（2014）〈The Price Impact of Order Book Events〉

[期刊 DOI 10.1093/jjfinec/nbt003](https://doi.org/10.1093/jjfinec/nbt003) · [作者稿全文](https://arxiv.org/pdf/1011.6402)

核對期刊摘要及作者稿的報價欄位、模型與迴歸（PDF 第 1、6、8、12–13 頁）。作者使用 2010 年 4 月從 S&P 500 抽取的 50 檔美股 TAQ 成交與報價。以最佳買賣價及各側掛量的逐次變化加總訂單流失衡（OFI），涵蓋掛單、撤單與成交對隊列的淨影響，解釋同一短區間的中間價變化。

價格變化與 OFI 大致呈線性，價格衝擊係數隨市場深度增加而降低。單月美股的同時段關係，無法證明進場前資訊能預測加密貨幣進場後的 SL。

**本專案延伸**　Binance 1H 封存只支援成交量失衡。以同一幣種原生單位的總量減官方主動買入量得主動賣出量，再用買賣量差除以總量。總量為零或必要欄位未核驗時，比率為 UNKNOWN。缺少逐次最佳報價及掛量，無法重建該文 OFI。以共同事件的 D 對 C 比較，檢驗的是主動成交資訊的增量。


## 4. Koutmos 與 Wei（2023）— Nowcasting Bitcoin’s Crash Risk with Order Imbalance

*Review of Quantitative Finance and Accounting*。[DOI 10.1007/s11156-023-01148-1](https://doi.org/10.1007/s11156-023-01148-1) · [公開全文](https://pmc.ncbi.nlm.nih.gov/articles/PMC10040314/)。已核對式 1、表 3、表 5 與結論。

- **原始資料與標籤**　2013-04-01 至 2023-01-15，Bitstamp BTC 逐筆資料聚合為日資料，另納入鏈上變數。作者將日報酬低於或等於樣本均值減一個標準差定為崩跌，3,577 日中有 318 日符合。
- **原始方法與結果**　將主動買量 B 與主動賣量 S 換算為 (B−S)/(B+S)，以當期、落後項等變數比較二元 Logit 與廣義極值迴歸。買方占優時，同日崩跌機率較低。加入落後項後擬合度僅小幅上升，兩種模型的即時估計誤差相近。
- **限制與本案延伸**　完整當日成交與當日高低價在日內進場時尚不可知。樣本統計量定義的日崩跌也無法還原逐筆交易的停損先後。ROOT-06 可在相同事件上比較 D 與 C，只使用進場前完整且時間可核驗的成交量。分母為零時失衡值無法定義。這個比例不含新增與撤銷限價委託，不能稱為完整訂單簿失衡。

## 5. Wen、Bouri、Xu 與 Zhao（2022）— Intraday Return Predictability in the Cryptocurrency Markets: Momentum, Reversal, or Both

*The North American Journal of Economics and Finance* 62，101733。[DOI 10.1016/j.najef.2022.101733](https://doi.org/10.1016/j.najef.2022.101733) · [出版社原文預覽](https://www.sciencedirect.com/science/article/pii/S1062940822000833)。僅核對出版社公開摘要、引言與方法節錄。未取得完整表格，無法逐項核對成本與多重檢定。

- **原始資料與方法**　BTC 2013-03-03 至 2020-05-31 的小時報酬。以同日較早時段報酬預測較晚時段報酬，分樣本內外評估，另以半小時資料及 ETH、LTC、XRP 檢查穩健性。
- **原始結果**　延續與反轉均有出現，關係隨價格跳躍、聯準會議息公告、流動性及疫情期間改變。
- **限制與本案延伸**　固定時段末的方向無法判明途中是否先觸發停損。ROOT-06 將進場前動能列入 B 組，保留實際出場標籤，檢查不同時段的誤差與校準。不得套用作者的時段選擇，或將投資人行為的解釋當成機構意圖證據。

## 6. Sadaqat 與 Butt（2023）— Stop-Loss Rules and Momentum Payoffs in Cryptocurrencies

*Journal of Behavioral and Experimental Finance* 39，100833。[DOI 10.1016/j.jbef.2023.100833](https://doi.org/10.1016/j.jbef.2023.100833) · [玻利維亞中央銀行數位圖書館收錄的期刊全文](https://bibliotecadigital.bcb.gob.bo/xmlui/bitstream/handle/123456789/1933/Stop-loss-rules-and-momentum-payoffs-in_2023_Journal-of-Behavioral-and-Exper.pdf?sequence=49)。已核對資料篩選、式 9–11 及主要結果。

- **原始資料與方法**　CoinMarketCap，2015-01 至 2022-06，共 147 個幣種，包含已停止交易的幣種。月報酬在第 1 與第 99 百分位縮尾。以先前 11 個月的相對表現分組，做多贏家、做空輸家，對單幣設月內 30% 不利變動界線，與其他動能組合比較。
- **原始結果**　作者報告加入停損後，樣本組合的平均報酬與 Sharpe 比率高於所比較的多種動能組合。
- **限制與本案延伸**　月度橫斷面組合、縮尾與損失上限會改變尾端報酬，也無法驗證原始交易跳空或滑價後的成交。ROOT-06 不採用該門檻、不縮尾淨 R、不推斷放寬停損會改善期望值。保留原停損與止盈，先驗證事件機率與訓練期條件平均淨 R 的組合能否解釋後期結果。


## 方法文獻與本案的推論邊界

下列七篇均有同儕審查期刊版本。文中「應用」是本案如何使用方法的說明。核對範圍列在各篇之下，未重做作者的實驗。

### 首次觸及價格邊界

**Perelló、Gutiérrez-Roig 與 Masoliver（2011）**，*Scaling properties and universality of first-passage-time probabilities in financial markets*，Physical Review E。[DOI 10.1103/PhysRevE.84.066110](https://doi.org/10.1103/PhysRevE.84.066110) · [作者稿](https://arxiv.org/pdf/1107.1174)。核對期刊摘要、作者稿資料與尺度分析。

作者使用六種外匯或股指期貨不同期間的逐筆成交，估計給定時間內首次跨越一個報酬門檻的經驗機率。以報酬標準差調整尺度後，多個市場和時間尺度的曲線近似重合。高頻期貨的單邊結果無法直接給出加密現貨 SL 與 TP 的先後機率。

**應用**　同時保留原始停損距離及其相對進場前 ATR 的比值。以 ATR 替代標準差是待驗證的延伸。1H 內兩個邊界皆觸及時，依原協定記錄先停損，另標示無法由 OHLC 確認實際先後。

### 競爭風險

**Austin、Lee 與 Fine（2016）**，*Introduction to the Analysis of Survival Data in the Presence of Competing Risks*，Circulation。[DOI 10.1161/CIRCULATIONAHA.115.017719](https://doi.org/10.1161/CIRCULATIONAHA.115.017719) · [作者摘要](https://pubmed.ncbi.nlm.nih.gov/26858290/)。核對原摘要與書目，全文存取受限。

作者以心衰竭住院患者不同死因為例，區分原因別瞬時風險與累積發生機率。把競爭事件當成一般設限後，用 1 減 Kaplan–Meier 存活率會高估指定原因的發生機率。醫療案例無法提供金融市場的係數或先驗比例。

**應用**　同筆交易的 SL 先到與 TP 先到互斥。完整觀察至固定持倉上限仍未觸界，才有到期結果。此三分類估計期限內的終局機率，無法給出逐小時首次觸界分布。若未來研究時間分布，可另行估計兩種累積發生函數，期限前剩餘機率歸入到期。

### 存活分析與觀察中斷

**Kaplan 與 Meier（1958）**，*Nonparametric Estimation from Incomplete Observations*，Journal of the American Statistical Association。[DOI 10.1080/01621459.1958.10501452](https://doi.org/10.1080/01621459.1958.10501452) · [期刊原文](https://web.stanford.edu/~lutian/coursepdf/KMpaper.pdf)。核對乘積極限估計、失訪假設與算例。

作者用完整及中途失訪的壽命觀測推導非參數存活率估計，並以數值例說明如何依當時仍在觀察的個體數更新估計。失訪與壽命獨立的假設需要檢查。

**應用**　行情中斷可能與波動、上市或下市有關。若中斷導致終局無法辨識，保留 UNKNOWN 與最後可觀察時間。進場前訂單流缺失屬於特徵缺失，須與進場後路徑中斷分開計數。共同完整樣本的結論只涵蓋此子集。

### 金融機率校準

**Tasche（2013）**，*The art of probability-of-default curve calibration*，Journal of Credit Risk。[DOI 10.21314/JCR.2013.169](https://doi.org/10.21314/JCR.2013.169) · [期刊摘要](https://www.risk.net/journal-of-credit-risk/2310092/the-art-of-probability-of-default-curve-calibration) · [作者稿](https://arxiv.org/pdf/1212.3716)。核對期刊摘要及作者稿評級資料與校準方法。

研究以公開信用評級及違約資料，比較整體違約率改變時如何調整各評級的機率。直接等比例縮放違約機率缺乏穩健理論依據，縮放似然比的方法在作者的測試資料表現較好。這是二元信用風險，與三種交易結果及市場時期變化有別。

**應用**　分期比較各類預測機率和事件頻率，保留分箱樣本數及空箱。預測排名可用仍可能產生錯誤的絕對機率。本階段不以測試期比例重校模型。

### 嚴格適當評分規則

**Gneiting 與 Raftery（2007）**，*Strictly Proper Scoring Rules, Prediction, and Estimation*，Journal of the American Statistical Association。[DOI 10.1198/016214506000001437](https://doi.org/10.1198/016214506000001437) · [期刊原文](https://sites.stat.washington.edu/raftery/Research/PDF/Gneiting2007jasa.pdf)。核對分類預測的理論結果與二次、對數評分例。

研究對機率分布與觀察結果推導評分規則。在嚴格適當的規則下，報出真實分布可唯一取得最佳期望分數。這是期望上的性質，有限樣本中的分數改善無法單獨證明校準良好或交易獲利。

**應用**　以損失表示時，單筆對數損失為 −ln p(實際類別)，三類 Brier 損失為 Σₖ(pₖ−1{結果=k})²。兩者均越低越好。共同事件逐筆相減，保留時間相依性後估計區間。另繪校準圖，檢查高信心錯誤與稀少終局。類別機率準確也無法保證訓練期各類平均淨 R 在後期穩定。

### 金融時間序列洩漏

**Nuñez Perez 等（2026）**，*Leakage-Controlled Horizon-Specific Model Selection for Daily Equity Forecasting: An Automated Multi-Model Pipeline*，Forecasting。[DOI 10.3390/forecast8020034](https://doi.org/10.3390/forecast8020034) · [期刊原文](https://www.mdpi.com/2571-9394/8/2/34)。核對研究設計、資料、摘要與結果說明。

作者研究 MT、DELL、S&P 500 至 2026-02-03 的日資料，按時間切分、移除跨界的多日目標、只用訓練資料估計轉換，並比較簡單基準與多種模型。單日價格水準的高擬合度主要反映價格持續性，報酬預測仍弱。研究只涵蓋少量標的及固定預測期。

**應用**　各幣種共用時間邊界，排除跨界或尚未成熟的標籤，凍結前處理。以進場時刻做預測時，不得把訊號後才出現的資料倒填成訊號時已知。已反覆使用的歷史切分只能提供探索性證據。

### 重疊報酬與不確定性

**Hjalmarsson（2011）**，*New Methods for Inference in Long-Horizon Regressions*，Journal of Financial and Quantitative Analysis。[DOI 10.1017/S0022109011000135](https://doi.org/10.1017/S0022109011000135) · [較早工作稿](https://www.federalreserve.gov/Pubs/ifdp/2006/853/ifdp853r.pdf)。核對期刊摘要及較早稿的理論與應用概述。

作者推導固定長期重疊報酬迴歸的推論修正，應用於股票報酬後，預測證據通常未隨期間拉長而增強。特定迴歸下的平方根修正不能直接套到不等持倉期、跨幣種的分類損失。

**應用**　分開處理跨切分洩漏及同一切分內的相依性。按共同日曆時間區塊重抽全部幣種及配對模型是本案設計。區塊數和事件數都不能直接當成有效獨立樣本數。區塊過少、相依性超過區塊長度或市場分布改變，都限制信賴區間的解讀。
