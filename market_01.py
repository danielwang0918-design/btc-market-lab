"""MARKET-01 descriptive statistics from quality-accepted closed candles only."""
from __future__ import annotations
import argparse,csv,json,math,os,platform
from collections import Counter
from pathlib import Path
import numpy as np
import talib
from live_data_03 import readcsv,save,csv_save,sha,utc,STEP,write_inventory

METHODOLOGY={
 "version":"MARKET-01-v1","library":"TA-Lib 0.6.8; default compatibility; unstable periods 0",
 "ema":"EMA20/50/200; alpha=2/(n+1); SMA seed at n bars; fewer than n = null",
 "wilder":"RSI14 and ATR14 first available at 15 bars; ADX14 at 28 bars; TA-Lib Wilder smoothing",
 "trend":"bullish if close>EMA20>EMA50>EMA200; bearish if close<EMA20<EMA50<EMA200; otherwise mixed; EMA200 unavailable => not_computable",
 "rvol":"Latest closed quote_volume / arithmetic mean of the previous 20 closed quote_volume bars, excluding the latest; base-volume RVOL also saved; need 21 bars and positive denominator",
 "returns":"Close-to-close simple price change over exactly 24h and 7d at each interval cutoff; 1H uses 24/168 lags, 4H 6/42, 1D 1/7; no ticker return used",
 "relative_strength":"Asset simple return percent minus BTC simple return percent over the same exact timestamps; unit percentage points; not RSI",
 "correlation":"Pearson correlation of timestamp-aligned log close returns over a complete trailing 30 calendar days; 720 1H,180 4H,30 1D returns; require every timestamp and nonzero variance",
 "breadth":"Equal-weight pure-crypto top50 only; counts and percentages over both 50 and computable denominator; macro/wrapped separate; no 24h volume weighting",
 "selection":"Current observed universe; not a historical point-in-time backtest; rankings preserved with observation timestamps",
 "corporate_actions":"Raw unadjusted macro prices; all SNDKB timeframes quarantined due known 8-for-1 split and source gaps; no fabricated adjustment",
 "minimums":{"ema20":20,"ema50":50,"ema200":200,"rsi14":15,"adx14":28,"atr14":15,"rvol20":21},
 "sources":["https://pypi.org/project/TA-Lib/0.6.8/",
            "https://ta-lib.github.io/ta-lib-python/func_groups/momentum_indicators.html",
            "https://ta-lib.github.io/ta-lib-python/func_groups/overlap_studies.html",
            "https://www.tradingview.com/support/solutions/43000635874-how-do-we-calculate-relative-volume-and-relative-volume-at-time/"],
 "edge_claim":False}
INDICATORS=("ema20","ema50","ema200","rsi14","adx14","atr14")
def values(rows):
    return {k:np.asarray([float(r[k]) for r in rows],dtype=np.float64) for k in ("close","high","low","volume","quote_volume")}
def arrays(v):
    c,h,l=v["close"],v["high"],v["low"]
    return {"ema20":talib.EMA(c,20),"ema50":talib.EMA(c,50),"ema200":talib.EMA(c,200),
            "rsi14":talib.RSI(c,14),"adx14":talib.ADX(h,l,c,14),"atr14":talib.ATR(h,l,c,14)}
def clean(v):
    return float(v) if v is not None and math.isfinite(float(v)) else None
def reference_checks(v,out):
    c,h,l=v["close"],v["high"],v["low"];n=len(c)
    for period in (20,50,200):
        if n<period:continue
        e=float(np.mean(c[:period]))
        for x in c[period:]:e=e+(2/(period+1))*(x-e)
        assert math.isclose(e,out["ema"+str(period)][-1],rel_tol=1e-10,abs_tol=1e-9),"Independent EMA differs"
    if n>=15:
        delta=np.diff(c);gain=np.maximum(delta,0);loss=np.maximum(-delta,0)
        g=float(np.mean(gain[:14]));d=float(np.mean(loss[:14]))
        for x,y in zip(gain[14:],loss[14:]):g=(g*13+x)/14;d=(d*13+y)/14
        r=100*g/(g+d) if g+d else 0.
        assert math.isclose(r,out["rsi14"][-1],rel_tol=1e-9,abs_tol=1e-8),"Independent RSI differs"
        tr=np.maximum(h[1:]-l[1:],np.maximum(abs(h[1:]-c[:-1]),abs(l[1:]-c[:-1])))
        a=float(np.mean(tr[:14]))
        for t in tr[14:]:a=(a*13+t)/14
        assert math.isclose(a,out["atr14"][-1],rel_tol=1e-9,abs_tol=1e-8),"Independent ATR differs"
    if n>=35:
        stop=n//2
        prefix=arrays({k:x[:stop] for k,x in v.items()})
        for key in INDICATORS:
            assert np.allclose(prefix[key],out[key][:stop],rtol=1e-12,atol=1e-10,equal_nan=True),"Prefix/future-invariance failed"
    for key in ("rsi14","adx14"):
        finite=out[key][np.isfinite(out[key])]
        assert np.all((finite>=-1e-9)&(finite<=100+1e-9))
def quality_rows(root,state):
    accepted={};rejected={}
    for d in state["datasets"]:
        p=root/d["csv_file"];assert sha(p.read_bytes())==d["csv_sha256"],"Analysis CSV SHA mismatch"
        rows=readcsv(p);step=STEP[d["interval"]];ops=[int(r["open_time"]) for r in rows]
        assert ops==sorted(set(ops)) and all(int(r["close_time"])+1<=state["snapshot_ms"] for r in rows),"Future/duplicate/unsorted input"
        if d["status"]=="PASS" and d["symbol"]!="SNDKBUSDT":
            assert all(b-a==step for a,b in zip(ops,ops[1:])),"Accepted data has gaps"
            assert ops[-1]+step==state["snapshot_ms"]//step*step,"Stale accepted input"
            accepted[(d["symbol"],d["interval"])]=rows
        else:rejected[(d["symbol"],d["interval"])]=d
    return accepted,rejected
def change(rows,lag):
    if len(rows)<=lag:return None
    return 100*(float(rows[-1]["close"])/float(rows[-1-lag]["close"])-1)
def pair_stats(rows,btc,interval):
    step=STEP[interval];ans={};causes={}
    for label,hours in (("24h",24),("7d",168)):
        lag=hours*3600000//step
        ra=change(rows,lag);rb=change(btc,lag) if btc else None
        matched=bool(rows and btc and int(rows[-1]["open_time"])==int(btc[-1]["open_time"]) and len(rows)>lag and len(btc)>lag and rows[-1-lag]["open_time"]==btc[-1-lag]["open_time"])
        ans["return_"+label+"_pct"]=ra
        ans["rs_"+label+"_pp"]=ra-rb if ra is not None and rb is not None and matched else None
        if ra is None:causes["return_"+label+"_pct"]="insufficient_"+str(lag+1)+"_bars"
        if ans["rs_"+label+"_pp"] is None:causes["rs_"+label+"_pp"]="insufficient_or_unaligned_BTC_window"
    n=30*86400000//step
    ans["corr_btc_30d"]=None;ans["corr_observations"]=0;ans["corr_required_returns"]=n
    if len(rows)>=n+1 and btc and len(btc)>=n+1:
        ar=rows[-n-1:];br=btc[-n-1:]
        if [r["open_time"] for r in ar]==[r["open_time"] for r in br]:
            x=np.diff(np.log([float(r["close"]) for r in ar]));y=np.diff(np.log([float(r["close"]) for r in br]))
            ans["corr_observations"]=len(x)
            if np.std(x)>0 and np.std(y)>0:ans["corr_btc_30d"]=clean(np.corrcoef(x,y)[0,1])
            else:causes["corr_btc_30d"]="zero_return_variance"
        else:causes["corr_btc_30d"]="unaligned_timestamps"
    else:causes["corr_btc_30d"]="insufficient_"+str(n+1)+"_bars_for_30d"
    return ans,causes
def analyze(root):
    state=json.loads((root/"state.json").read_text());save(root/"market_01_methodology.json",METHODOLOGY)
    accepted,rejected=quality_rows(root,state)
    rank={r["symbol"]:r for r in state["ranking"]};results=[];validation_count=0
    for d in state["datasets"]:
        symbol,interval=d["symbol"],d["interval"]
        base={"symbol":symbol,"interval":interval,"category":d["category"],"pure_selected":d["pure_selected"],
              "pure_rank":rank.get(symbol,{}).get("pure_rank"),"quote_volume_24h":rank.get(symbol,{}).get("quote_volume_24h"),
              "snapshot_utc":state["snapshot_utc"],"quality_status":d["status"],"input_sha256":d["csv_sha256"],
              "candles":d["candles"],"last_close_exclusive_utc":d["latest_close_exclusive_utc"],
              "close":None,"trend":"not_computable",**{k:None for k in INDICATORS},
              "volume":None,"quote_volume":None,"average_quote_volume_previous20":None,
              "rvol20":None,"rvol20_base":None,"atr14_pct":None,
              "return_24h_pct":None,"return_7d_pct":None,"rs_24h_pp":None,"rs_7d_pp":None,
              "corr_btc_30d":None,"corr_observations":0,"corr_required_returns":30*86400000//STEP[interval],
              "rs_24h_rank":None,"rs_7d_rank":None,"not_computable":{}}
        causes=base["not_computable"]
        rows=accepted.get((symbol,interval))
        if rows is None:
            reason="known_split_unadjusted_series" if symbol=="SNDKBUSDT" else "quality_rejected"
            causes.update({k:reason for k in [*INDICATORS,"trend","rvol20","rvol20_base","return_24h_pct","return_7d_pct","rs_24h_pp","rs_7d_pp","corr_btc_30d"]})
        else:
            v=values(rows);ind=arrays(v);reference_checks(v,ind);validation_count+=1
            base.update({k:clean(x[-1]) for k,x in ind.items()})
            base.update(close=float(v["close"][-1]),volume=float(v["volume"][-1]),quote_volume=float(v["quote_volume"][-1]))
            for k in INDICATORS:
                if base[k] is None:causes[k]="insufficient_"+str(METHODOLOGY["minimums"][k])+"_bars"
            if base["ema200"] is None:causes["trend"]="insufficient_200_bars"
            elif base["close"]>base["ema20"]>base["ema50"]>base["ema200"]:base["trend"]="bullish"
            elif base["close"]<base["ema20"]<base["ema50"]<base["ema200"]:base["trend"]="bearish"
            else:base["trend"]="mixed"
            if base["atr14"] is not None:base["atr14_pct"]=100*base["atr14"]/base["close"]
            if len(rows)>=21:
                q=float(np.mean(v["quote_volume"][-21:-1]));vol=float(np.mean(v["volume"][-21:-1]))
                base["average_quote_volume_previous20"]=q
                base["rvol20"]=base["quote_volume"]/q if q>0 else None
                base["rvol20_base"]=base["volume"]/vol if vol>0 else None
                if q<=0:causes["rvol20"]="zero_previous_average"
                if vol<=0:causes["rvol20_base"]="zero_previous_average"
            else:causes.update(rvol20="insufficient_21_bars",rvol20_base="insufficient_21_bars")
            pair,why=pair_stats(rows,accepted.get(("BTCUSDT",interval)),interval);base.update(pair);causes.update(why)
        results.append(base)
    for interval in STEP:
        for label in ("24h","7d"):
            ranked=sorted([r for r in results if r["pure_selected"] and r["interval"]==interval and r["rs_"+label+"_pp"] is not None],key=lambda r:(-r["rs_"+label+"_pp"],r["symbol"]))
            for i,r in enumerate(ranked,1):r["rs_"+label+"_rank"]=i
    breadth=[]
    for group,select in (("pure_crypto_top50",lambda r:r["pure_selected"]),
                         ("macro_watch",lambda r:r["category"] in ("tokenized_equity","commodity")),
                         ("wrapped_observation",lambda r:r["category"]=="wrapped")):
        for interval in STEP:
            rr=[r for r in results if r["interval"]==interval and select(r)]
            counts=Counter(r["trend"] for r in rr);n=len(rr);valid=n-counts["not_computable"]
            breadth.append({"group":group,"interval":interval,"total":n,"computable":valid,
                            "bullish":counts["bullish"],"bearish":counts["bearish"],"mixed":counts["mixed"],
                            "not_computable":counts["not_computable"],
                            "bullish_pct_all":100*counts["bullish"]/n if n else None,
                            "bearish_pct_all":100*counts["bearish"]/n if n else None,
                            "bullish_pct_computable":100*counts["bullish"]/valid if valid else None,
                            "bearish_pct_computable":100*counts["bearish"]/valid if valid else None})
    fields=list(results[0]);csvresults=[dict(r,not_computable=json.dumps(r["not_computable"],ensure_ascii=False,sort_keys=True)) for r in results]
    csv_save(root/"market_01_statistics.csv",csvresults,fields)
    csv_save(root/"market_01_breadth.csv",breadth,list(breadth[0]))
    missing=[{"symbol":r["symbol"],"interval":r["interval"],"category":r["category"],"candles":r["candles"],"reasons":r["not_computable"]} for r in results if r["not_computable"]]
    save(root/"market_01_not_computable.json",missing)
    summary={"study":"MARKET-01","snapshot_utc":state["snapshot_utc"],"run_id":state["run_id"],"commit":state["commit"],
             "talib_version":talib.__version__,"talib_c_version":str(talib.__ta_version__),
             "numpy_version":np.__version__,"python":platform.python_version(),
             "methodology_sha256":sha((root/"market_01_methodology.json").read_bytes()),
             "input_state_sha256":sha((root/"state.json").read_bytes()),"statistics":results,"breadth":breadth,
             "series_numerical_and_causality_checks_passed":validation_count,"not_computable":missing,
             "edge_claim":False,"future_information_used":False,"analysis_kind":"descriptive_current_market_snapshot"}
    save(root/"market_01_statistics.json",summary)
    report(root,state,summary)
    summary["statistics_csv_sha256"]=sha((root/"market_01_statistics.csv").read_bytes())
    summary["statistics_json_sha256"]=sha((root/"market_01_statistics.json").read_bytes())
    summary["report_sha256"]=sha((root/"MARKET-01_繁體中文研究報告.md").read_bytes())
    write_inventory(root)
    pure1h=[r for r in results if r["pure_selected"] and r["interval"]=="1h"]
    compact={k:v for k,v in summary.items() if k not in ("statistics","not_computable")}
    compact["leaders_24h"]=sorted(pure1h,key=lambda r:r["rs_24h_pp"] if r["rs_24h_pp"] is not None else -1e99,reverse=True)[:10]
    compact["leaders_7d"]=sorted(pure1h,key=lambda r:r["rs_7d_pp"] if r["rs_7d_pp"] is not None else -1e99,reverse=True)[:10]
    compact["laggards_24h"]=sorted(pure1h,key=lambda r:r["rs_24h_pp"] if r["rs_24h_pp"] is not None else 1e99)[:5]
    compact["btc_eth"]=[r for r in results if r["symbol"] in ("BTCUSDT","ETHUSDT")]
    compact["missing"]=[{k:r[k] for k in ("symbol","interval","candles","reasons")} for r in missing]
    print("MARKET_01_RESULT_BEGIN");print(json.dumps(compact,sort_keys=True));print("MARKET_01_RESULT_END")
def report(root,state,summary):
    rows=summary["statistics"];pure=[r for r in rows if r["pure_selected"] and r["interval"]=="1h"]
    def num(x,n=3):return "不可計算" if x is None else f"{x:.{n}f}"
    def table(rr,cols):
        return "| "+" | ".join(x[0] for x in cols)+" |\n| "+" | ".join("---" for _ in cols)+" |\n"+"\n".join("| "+" | ".join(str(fn(r)) for _,fn in cols)+" |" for r in rr)
    text=["# MARKET-01｜真實市場統計研究報告",
          f"資料快照：{state['snapshot_utc']}。GitHub Actions Run {state['run_id']}；程式 commit {state['commit']}。",
          "這是已收盤公開現貨 K 線的描述統計。技術指標尚未驗證具備交易優勢；沒有執行交易策略或下單。",
          "## 資產分類與資料來源",
          f"原始 50 個交易對、150 份 CSV 與所有 raw／異常證據已原封保留在 original_50/；原 artifact ZIP SHA256：{state['baseline_zip_sha256']}。",
          "分類數量："+json.dumps(state["original_class_counts"],ensure_ascii=False)+"。純加密池只含原生加密資產及迷因幣；包裝型資產另觀察。股票代幣及黃金另列總體市場觀察組，均不混入純加密廣度。",
          "「原生加密資產」包含鏈原生幣與應用／治理代幣；PUMP 為平台代幣。分類是版本化研究標籤。全部分類規則、引用來源及待核對項目見 classification_policy.json 與 universe_classified.csv。",
          f"Binance 主來源 data-api.binance.vision；OKX 獨立備援。純加密池品質通過 {state['pure_pass_files']}/150 份。HTTP 狀態："+json.dumps(state["http_status_counts"])+"。",
          "## 全市場多空趨勢比例",
          "多頭＝收盤價 > EMA20 > EMA50 > EMA200；空頭＝反向排列；其餘為混合。EMA200 不足時不分類。比例同時提供全體及可計算分母，避免把短歷史當成空頭或中性。",
          table([r for r in summary["breadth"] if r["group"]=="pure_crypto_top50"],[
              ("週期",lambda r:r["interval"]),("多頭",lambda r:r["bullish"]),("空頭",lambda r:r["bearish"]),
              ("混合",lambda r:r["mixed"]),("不可計算",lambda r:r["not_computable"]),
              ("多頭／50 %",lambda r:num(r["bullish_pct_all"],2)),("空頭／50 %",lambda r:num(r["bearish_pct_all"],2)),
              ("可計算數",lambda r:r["computable"])]),
          "## BTC、ETH 核心觀察",
          table([r for r in rows if r["symbol"] in ("BTCUSDT","ETHUSDT")],[
              ("交易對",lambda r:r["symbol"]),("週期",lambda r:r["interval"]),("趨勢",lambda r:r["trend"]),
              ("收盤",lambda r:num(r["close"])),("EMA20",lambda r:num(r["ema20"])),
              ("EMA50",lambda r:num(r["ema50"])),("EMA200",lambda r:num(r["ema200"])),
              ("RSI14",lambda r:num(r["rsi14"])),("ADX14",lambda r:num(r["adx14"])),
              ("ATR14 %",lambda r:num(r["atr14_pct"])),("RVOL20",lambda r:num(r["rvol20"]))]),
          "## 純加密成交額前 50 與相對強弱",
          "24H、7D 為本次 1H 最新完整收盤至恰好 24／168 根之前收盤的漲跌；相對強弱為同時間資產漲跌減 BTC 漲跌，單位百分點。相關性為完整最近 30 日 720 個對齊 1H 對數報酬的 Pearson 係數，歷史不足則留空。",
          table(sorted(pure,key=lambda r:r["pure_rank"]),[
              ("成交額排名",lambda r:r["pure_rank"]),("交易對",lambda r:r["symbol"]),
              ("分類",lambda r:r["category"]),("24H %",lambda r:num(r["return_24h_pct"])),
              ("7D %",lambda r:num(r["return_7d_pct"])),("24H 對 BTC 百分點",lambda r:num(r["rs_24h_pp"])),
              ("7D 對 BTC 百分點",lambda r:num(r["rs_7d_pp"])),("BTC 30D 相關",lambda r:num(r["corr_btc_30d"])),
              ("1H 趨勢",lambda r:r["trend"]),("RVOL20",lambda r:num(r["rvol20"]))]),
          "## 總體市場與包裝型觀察組",
          table([r for r in rows if r["interval"]=="1h" and not r["pure_selected"]],[
              ("交易對",lambda r:r["symbol"]),("分類",lambda r:r["category"]),("品質",lambda r:r["quality_status"]),
              ("1H 趨勢",lambda r:r["trend"]),("24H %",lambda r:num(r["return_24h_pct"])),
              ("7D %",lambda r:num(r["return_7d_pct"]))]),
          "SNDKB 於 2026-11-20 00:30–14:30 UTC 因 8-for-1 股票分割停牌，原始縮短 K 線及缺口完整保留。所有 SNDKB 週期均不計算 MARKET-01 指標，包含結構通過但未做公司行動調整的 1D；未用其他來源補入或生成停牌價格。其餘股票與黃金為原始價格觀察，不代表完整傳統市場或公司行動調整指數。",
          "## 無法計算與品質缺項",
          table(summary["not_computable"],[("交易對",lambda r:r["symbol"]),("週期",lambda r:r["interval"]),
              ("根數",lambda r:r["candles"]),("原因",lambda r:json.dumps(r["reasons"],ensure_ascii=False,sort_keys=True))]),
          "## 計算與交接方式",
          "EMA 使用 TA-Lib 的 SMA 起始值及 alpha=2/(n+1)；RSI14、ATR14、ADX14 使用 Wilder 定義與函式庫預設種子。最低資料量依各指標分別判斷，不以其他週期代替。ATR%＝ATR14／收盤價×100。ADX 表示趨勢強度，不提供多空方向。",
          "RVOL20＝本根已收盤 quote_volume／前 20 根已收盤 quote_volume 平均；分母排除本根。另提供 base volume RVOL。原始 24H quoteVolume 是排名快照資料，與由收盤價計算的 24H 報酬分開。",
          "完整 CSV：market_01_statistics.csv；JSON：market_01_statistics.json；廣度：market_01_breadth.csv；不可計算清單：market_01_not_computable.json。欄位缺值以 CSV 空欄、JSON null 表示，not_computable 說明原因。純加密、宏觀、包裝型以 category 與 pure_selected 區分。",
          f"通過獨立 EMA／RSI／ATR 數值比對、ADX 範圍與真實資料前綴不變性檢核的序列數：{summary['series_numerical_and_causality_checks_passed']}。輸出逐檔 SHA256 見 SHA256SUMS，輸入 CSV SHA256 保留在每列。",
          "現時前 50 名具有當期選樣限制；此報告沒有聲稱歷史選樣無偏，沒有估算未來獲利，也沒有把指標描述視為經驗驗證的交易優勢。"]
    (root/"MARKET-01_繁體中文研究報告.md").write_text("\n\n".join(text)+"\n",encoding="utf-8")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--data",type=Path,required=True)
    analyze(p.parse_args().data)
