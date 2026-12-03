"""Traditional Chinese research report built only from actual outputs."""
from .model import split_bounds

def fmt(x,d=6):
    return "不可計算" if x is None else f"{x:.{d}f}"

def render(r,audit):
    lines=["# AI-ADAPTIVE-01A｜市場相似性歷史機率研究","",
           "本次為固定規格的真實BTC歷史探索；不是新OOS、交易績效或正期望認證。",
           f"Actions Run：{r['github_run_id']}；Commit：{r['commit']}。",
           f"事前方法 SHA256：{r['method_sha256']}。",
           f"資料封存 SHA256：{r['archive_sha256']}。","",
           "## 完成、未完成與研究去重","",
           "- 已完成：24份原始CSV/ZIP核驗、BTC三週期品質隔離、既有特徵重用、固定A/B/C比較。",
           "- REVISE：缺失MARKET-REGIME、KEY-DISCOVERY、EV-IMPROVEMENT等原始包；去重僅涵蓋可讀來源，沒有宣稱全面完成。",
           "- BLOCKED：FORESIGHT-03原始係數、特徵順序、scaler、門檻與推論紀錄未恢復；沒有重訓替代。",
           "- 未實作：D市場差異性模型、停損止盈尋優、自動下單、帳戶連線或正式排程。","",
           "去重表見 research_catalog.csv/json，逐項列方法、期間、樣本、結果、可沿用及缺項。",
           "舊P1-03/P1-07/P1-08研究只讀文件/程式，不重算舊策略或舊結果。",
           "可讀Chat『開始市場模擬』明示KNN尚未執行；缺失舊ZIP仍可能限制完整去重。","",
           "## 原始市場資料與品質","",
           "|週期|原始棒|工作有效棒|隔離棒|原始缺棒|",
           "|---|---:|---:|---:|---:|"]
    for tf,q in audit["btc_quality"].items():
        lines.append(f"|{tf}|{q['raw_rows']}|{q['clean_rows']}|{q['quarantined']}|{q['raw_missing_bars']}|")
    lines+=["","全部原始24CSV SHA256/bytes與既有鎖定檔相符；原始檔完全未修改。",
            "隔離後的斷點使特徵歷史重新暖機，缺資料不補零、不前填。詳見 quarantined_rows.csv。",
            "OI/Funding缺可靠的歷史可用時間，完全隔離，不以事後封存回填。",
            "收盤邊界是歷史可用性代理，不能當作當時實際接收時間已被證明。","",
            "## 固定比較方法","",
            "每日UTC00:00預測未來24H，讀取當時已收盤1H/4H/1D；不是每小時預測。",
            "直接沿用P1-08A FeatureBook與P1-03 RegimeSource。每週期六項、共18項等權特徵：",
            "MA200距離/ATR、MA200的20棒斜率/ATR、ATR/close、ATR變化比、RVOL20、ER20。",
            "EMA、OB/FVG等候選本次沒有另造引擎，也不稱全部候選均已入模。",
            "A無條件Train類別率；B既有4H MA200狀態內的Train類別率；C K100標準化Euclidean近鄰。",
            "B是舊描述性趨勢狀態的機率化對照，不是原正式策略的交易重現。",
            "Train機率採walk-forward，鄰居標籤終點須嚴格早於查詢時點。",
            "Validation與已開啟Test只用固定、purged Train庫；不加入該兩期標籤、不更新scaler或挑參數。",
            "相似度分組門檻只取Train前序預測距離的三分位；沒有依Test調整信心。","",
            "類別按終端24H報酬：>+0.30%為up、<−0.30%為down，其餘near_flat。",
            "near_flat只是終端報酬帶，不表示盤中必定震盪；此30bps帶不等於實際扣成本PnL。",
            "Brier使用三類平方誤差總和，範圍[0,2]，越低越好；C-A/C-B負值代表改善。","",
            "## 樣本與覆蓋率","",
            "|區間|每日候選|特徵完整|標籤已知|共同比較樣本|非重疊標籤上限|標籤重疊對數|",
            "|---|---:|---:|---:|---:|---:|---:|"]
    for s in r["census"]:
        lines.append(f"|{s['split']}|{s['candidates']}|{s['complete_features']}|{s['known_labels']}|{s['paired_evaluated']}|{s['n_nonoverlapping_labels']}|{s['label_window_overlap_pairs']}|")
    lines+=["","完整區間/原因/上中下類數見 sample_census.json。",
            "每日標籤不共享未來1H棒，但鄰居、特徵窗口與行情狀態仍相關；不得把K100或日數直接視為獨立試驗。",
            "loss_ESS使用最多28個日lag的正ACF序列估算，只是相依診斷，無法證明真正獨立樣本數。",
            "所有有完整事前特徵的時點均嘗試預測；未來資料品質只影響標籤評分，不事後拒絕預測。",
            "每段最後的跨期標籤purge；未知future path不補造。","",
            "## Brier、覆蓋率與增量價值","",
            "|區間|模型|共同n|預測覆蓋率|Brier或差值|95%區塊區間|準確率|loss ESS|",
            "|---|---|---:|---:|---:|---|---:|---:|"]
    for m in r["results"]["metrics"]:
        ci=f"[{fmt(m['low95'])}, {fmt(m['high95'])}]"
        lines.append(f"|{m['split']}|{m['model']}|{m['n_paired_evaluated']}|{fmt(m.get('prediction_coverage'),4)}|{fmt(m['mean_brier'])}|{ci}|{fmt(m.get('accuracy'),4)}|{fmt(m.get('loss_ESS'),1)}|")
    lines+=["","區間為共同28日曆區塊、1,000次、seed808；保留空區塊，非iid顯著性/因果推論。",
            "各模型同一組已知標籤比較，不把預測失敗或缺標籤當成錯誤/零報酬。",
            "細部有效重抽數、非空區塊數與個別模型覆蓋率在 metrics.csv。","",
            "## 機率校準與信心","",
            "|區間|模型|三類平均ECE|","|---|---|---:|"]
    for m in r["results"]["ece"]:lines.append(f"|{m['split']}|{m['model']}|{fmt(m['mean_classwise_ECE'])}|")
    lines+=["","完整固定十等分校準表見 calibration.csv；ECE依固定bin計算，沒有再校準模型。",
            "confidence.csv列事前固定最大機率區間的樣本數、平均信心與正確率。",
            "較高輸出機率是否對應較高正確率，必須直接核對該表，不能把max(p)當作已校準勝率。","",
            "## 相似程度降低時的能力","",
            "|區間|n|距離與預測錯誤Spearman|95%區塊區間|","|---|---:|---:|---|"]
    for m in r["results"]["similarity_dependence"]:
        lines.append(f"|{m['split']}|{m['n']}|{fmt(m['rho_distance_error'])}|[{fmt(m.get('low95'))}, {fmt(m.get('high95'))}]|")
    lines+=["","距離越大越不相似；正相關才與『相似度低時錯誤增加』一致。區間跨零則證據不足。",
            "相似度三組與既有MA/ATR/波動變化的完整固定分組見 regime_slices.csv。",
            "分組為描述性、多重比較未校正；n<30或非空區塊<10標small_sample，不挑最佳組作新規則。","",
            "## MFE／MAE（非交易績效）","",
            "|區間|指標%|n|P10|P25|中位|P75|P90|P95|","|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for e in r["excursions"]:
        lines.append("|"+str(e["split"])+"|"+e["metric"]+"|"+str(e["n"])+"|"+"|".join(fmt(e["q"+str(q)],4) for q in (10,25,50,75,90,95))+"|")
    lines+=["","MFE/MAE為24H最高/最低相對當時收盤價的long-oriented非負百分比，需24根完整有效1H。",
            "未重建棒內先後順序，也不宣稱極值可成交、可提前知道或可作止盈止損。","",
            "## 五個研究問題的回答","",
            "1. 新證據：在已核驗長期BTC資料上，首次於目前可讀來源範圍內完成固定K100的A/B/C共同樣本機率比較、成熟標籤scaler/鄰居稽核、校準、相似度與錯誤關係及28日區塊區間。不是新增獨立市場資料。"]
    lines.append("2. 相似性增量價值："+("通過本輪預先固定的Validation及已開啟Test雙基準Brier/區間條件；仍非全新OOS或交易優勢。"
                   if r["incremental_value_criterion_passed"] else "未通過預先固定的跨Validation/Test雙基準驗收，不能宣稱有可重複增量價值。"))
    test=next(x for x in r["results"]["similarity_dependence"] if x["split"]=="opened_test")
    verdict=("支持距離大時錯誤增加的歷史關聯" if test.get("low95") is not None and test["low95"]>0 else
             "呈現相反方向的歷史關聯" if test.get("high95") is not None and test["high95"]<0 else "未能確立同步下降關係")
    lines.append("3. 相似度降低："+verdict+"；rho="+fmt(test["rho_distance_error"])+"，不推論因果。")
    failures=[x for x in r["results"]["regime_slices"] if x["split"]=="opened_test" and x["feature"]!="similarity_group"
              and x["delta_C_A"]>0 and not x["small_sample"]]
    description="；".join(x["feature"]+"="+x["state"]+"（n="+str(x["n"])+", ΔBrier="+fmt(x["delta_C_A"])+", CI["+fmt(x["low95"])+","+fmt(x["high95"])+"]）" for x in failures)
    lines.append("4. 模型失效環境：已開啟Test中相對A表現較差且樣本門檻足夠的固定描述組："+(description or "沒有足以列示的組別")+"。這些是觀察關聯，不是已確認失效機制。")
    lines.append("5. 是否進入差異性研究："+("可以另行凍結小型差異假說並以新資料驗證，本次不實作D。" if r["incremental_value_criterion_passed"] else
                 "目前不足以支持擴建D或宣稱市場適應能力；僅值得保留小型、事前可否證的失效研究，優先取得新資料/原始模型證據。"))
    lines+=["","## 統計與來源限制","",
            "- 相同歷史資料、Test與市場狀態已反覆用於研究，沒有新的獨立OOS；沒有多模型/參數搜索。",
            "- 原始研究ZIP缺失，全面去重尚未完成；結果須連同此REVISE限制閱讀。",
            "- 不包含衍生品、鏈上資訊、真實spread/depth/成交與歷史收到時間，不宣稱市場機制已被識別。",
            "- 近鄰依賴、Train庫年代與Test環境差異、有限獨立區塊會限制區間解讀。",
            "- 沒有計算新交易EV、SL/TP最佳化或正式策略績效；MFE/MAE是事後描述。",
            f"- 專項安全測試：{r['tests']['run']}項，失敗{r['tests']['failures']}、錯誤{r['tests']['errors']}、跳過{r['tests']['skipped']}。此為合成方法測試，市場結果來自上述真實凍結CSV。",
            "- real_prefix_checks.json另記錄三個真實資料截點的18特徵前綴不變性檢查。",
            "- 每個市場樣本、機率、scaler與100個鄰居均可逐列核驗；SHA256SUMS.json記錄完整輸出hash。",
            "- main、Genesis、原始凍結資料/模型與既有研究結果不變；Draft PR不自動合併。"]
    lines+=["","## 附表：KNN固定信心分組","",
            "|區間|信心下界|信心上界|n|平均信心|正確率|","|---|---:|---:|---:|---:|---:|"]
    for cell in r["results"]["confidence"]:
        if cell["model"]=="C":
            lines.append("|"+cell["split"]+"|"+fmt(cell["confidence_low"],3)+"|"+fmt(cell["confidence_high"],3)+"|"+str(cell["n"])+"|"+fmt(cell["mean_confidence"],4)+"|"+fmt(cell["accuracy"],4)+"|")
    lines+=["","固定bin內的信心與準確率不保證單調，高信心小樣本不能直接升格為可靠勝率。"]
    return "\n".join(lines)+"\n"
