"""LIVE-DATA-02: bounded public-data acquisition, no strategy or order operations."""
from __future__ import annotations
import argparse, csv, hashlib, io, json, os, re, time
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib import error, parse, request

STEP={"1h":3600000,"4h":14400000,"1d":86400000}
BINANCE="https://data-api.binance.vision"
OKX="https://www.okx.com"
FIELDS=["exchange","market","symbol","interval","open_time","open_time_utc","close_time",
        "close_time_utc","open","high","low","close","volume","quote_volume","trade_count",
        "is_closed","source_url","source_response_sha256","captured_at_utc","provenance"]
STABLE=set("USDT USDC FDUSD TUSD BUSD DAI USDP PAX USDD USDE USD1 USDG USDF XUSD U PYUSD RLUSD GUSD FRAX LUSD SUSD USDS USDN UST USTC VAI USDD USDT0 AEUR EURI EURC EURS EUROC EURCV USR USDU USDO USDCV USDQ USAT USX USDZ CASH MUSD".split())
FIAT=set("EUR GBP AUD BRL TRY RUB UAH NGN ZAR ARS PLN RON IDRT BIDR BKRW".split())
LEVERAGED_ASSETS=set("SOXLB SOXSB KORUB MUUB MVLLB SNXXB INTWB TQQQB SQQQB UVXYB TMFB SKDDB SKUUB".split())
YIELD_RECEIPTS=set("RWUSD BFUSD LDUSDT".split())
POLICY={"version":"LIVE-DATA-02-universe-v2","quote_asset":"USDT","status":"TRADING",
        "spot_required":True,"rank_by":"24h quoteVolume Decimal descending; symbol tie-break",
        "top_n":50,"core_symbols":["BTCUSDT","ETHUSDT"],
        "core_policy":"Union top 50 with eligible BTC/ETH, without displacing ranked symbols",
        "stablecoin_definition":"Fiat-pegged and synthetic-dollar tokens, including yield-bearing pegs and historical depegged stablecoins; commodity tokens are separate non-fiat assets",
        "stable_assets":sorted(STABLE),"fiat_assets":sorted(FIAT),
        "leveraged_assets":sorted(LEVERAGED_ASSETS),"excluded_yield_receipts":sorted(YIELD_RECEIPTS),
        "scope_note":"Nonleveraged tokenized equities and commodity tokens remain eligible when TRADING spot; excluded yield receipts are not described as stablecoins",
        "leveraged_rule":"Explicit leveraged/inverse ETF wrapper list plus known-base UP/DOWN/BULL/BEAR or numeric 2/3/5 L/S suffix",
        "classification_sources":["https://www.binance.com/en/altcoins/stablecoin",
        "https://www.binance.com/en/support/announcement/detail/54de0a1147d04cf382707002a30901fd",
        "https://www.binance.com/en/support/announcement/detail/9806b3a10d50423aa9c3d18f2b358600",
        "https://www.adgm.com/globalassets/market-disclosure/content/disclosure/disclosure-on-outstanding-certificates-as-of-30-oct-2026_11_01_2026_16-05-02.pdf",
        "https://www.binance.com/en/how-to-buy/direxion-semiconductor-bear-3x-etf-tokenized-bstocks",
        "https://www.binance.com/en/support/announcement/detail/1dfe10f0e0fb4e7ab0eb8874e9fdab0e"],
        "limitations":"Explicit versioned taxonomy, not an exchange-provided stablecoin flag; new asset classifications must be reviewed before later runs.",
        "no_retrospective_universe_claim":True}
def now_ms(): return time.time_ns()//1000000
def utc(ms=None):
    return datetime.fromtimestamp((now_ms() if ms is None else ms)/1000,timezone.utc).isoformat()
def sha(raw): return hashlib.sha256(raw).hexdigest()
def save(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,sort_keys=True,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def csv_save(path,rows,fields):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("w",encoding="utf-8",newline="") as fh:
        w=csv.DictWriter(fh,fieldnames=fields,extrasaction="ignore")
        w.writeheader();w.writerows(rows)
class Client:
    def __init__(self,out):
        self.out=out;self.calls=[];(out/"raw").mkdir(parents=True,exist_ok=True)
    def get(self,base,path,params=None,label="request"):
        assert base in (BINANCE,OKX) and path.startswith(("/api/v3/","/api/v5/"))
        url=base+path+("?"+parse.urlencode(params) if params else "")
        obj=None
        for attempt in range(3):
            start=now_ms();raw=b"";status=None;headers={};failure=None
            try:
                req=request.Request(url,headers={"User-Agent":"BTC-Market-Lab-LIVE-DATA-02/1.0","Accept":"application/json"})
                with request.urlopen(req,timeout=25) as res:
                    status=res.status;headers=dict(res.headers.items());raw=res.read(32_000_001)
                    if len(raw)>32_000_000: raise ValueError("Response exceeds 32 MB")
            except error.HTTPError as exc:
                status=exc.code;headers=dict(exc.headers.items());raw=exc.read(1000000);failure=str(exc)
            except Exception as exc: failure=type(exc).__name__+": "+str(exc)
            end=now_ms()
            rid=f"{len(self.calls)+1:04d}_{label}"
            dest=self.out/"raw"/(rid+".body");dest.write_bytes(raw)
            meta={"id":rid,"method":"GET","url":url,"http_status":status,"attempt":attempt+1,
                  "requested_ms":start,"received_ms":end,"requested_at_utc":utc(start),
                  "received_at_utc":utc(end),"elapsed_ms":end-start,"headers":headers,
                  "body_bytes":len(raw),"body_sha256":sha(raw),"body_file":str(dest.relative_to(self.out)),
                  "error":failure,"response_excerpt":raw[:400].decode("utf-8",errors="replace")}
            if status==200 and failure is None:
                try: obj=json.loads(raw)
                except Exception as exc: meta["error"]="JSON: "+str(exc)
            self.calls.append(meta);save(self.out/"raw"/(rid+".meta.json"),meta)
            if status==200 and obj is not None:
                time.sleep(0.15);return obj,meta
            if status in (418,429) or (status is not None and status>=500) or status is None:
                if attempt<2:
                    retry=headers.get("Retry-After","")
                    time.sleep(min(60,int(retry)) if str(retry).isdigit() else 2**(attempt+1))
                    continue
            break
        time.sleep(0.15)
        return None,meta
    def clock(self,base):
        obj,m=self.get(base,"/api/v3/time" if base==BINANCE else "/api/v5/public/time",label="binance_time" if base==BINANCE else "okx_time")
        try:
            if base==BINANCE: t=int(obj["serverTime"])
            else:
                assert obj["code"]=="0";t=int(obj["data"][0]["ts"])
            skew=t-(m["requested_ms"]+m["received_ms"])//2
            assert abs(skew)<=60000,"Server clock differs from runner by over 60 seconds"
            return {"status":"PASS","server_ms":t,"cutoff_ms":min(t,m["requested_ms"]),
                    "server_utc":utc(t),"skew_ms":skew,"response_id":m["id"]}
        except Exception as exc: return {"status":"FAIL","error":str(exc),"response_id":m["id"]}
def pack_binance(rows,meta): return [(r,meta) for r in rows]
def binance_fetch(client,symbol,interval,cutoff,start=None,limit=1000,label="latest"):
    params={"symbol":symbol,"interval":interval,"endTime":cutoff-1,"limit":limit}
    if start is not None: params["startTime"]=start
    obj,m=client.get(BINANCE,"/api/v3/klines",params,label=f"binance_{label}_{symbol}_{interval}")
    if not isinstance(obj,list): return [],{"error":"Unsuccessful Binance candles","response_id":m["id"]}
    return pack_binance(obj,m),None
def analyse(client,packed,exchange,symbol,interval,cutoff,folder,expected_start=None,
            earliest=None,provenance="retrospective_research_snapshot",cap=1000):
    step=STEP[interval];errors=[];dupes=[];kept={};zero=[];unclosed=[]
    for idx,(r,m) in enumerate(packed):
        try:
            op=int(r[0]);end=op+step
            assert op%step==0,"Non-UTC-aligned open time"
            if exchange=="binance":
                assert len(r)>=12 and int(r[6])==end-1,"Unexpected close timestamp/schema"
                quote=str(r[7]);trades=str(r[8])
            else:
                assert len(r)>=9,"Unexpected OKX schema"
                quote=str(r[7]);trades=""
            if end>cutoff or (exchange=="okx" and str(r[8])!="1"):
                unclosed.append(op);continue
            vals=[Decimal(str(x)) for x in [*r[1:6],quote]]
            assert all(x.is_finite() for x in vals),"Nonfinite OHLCV"
            o,h,l,c,v,q=vals
            assert min(o,h,l,c)>0 and v>=0 and q>=0 and l<=min(o,c)<=max(o,c)<=h,"Invalid OHLCV"
            if op in kept:
                dupes.append(op);continue
            row={"exchange":exchange,"market":"spot","symbol":symbol,"interval":interval,
                 "open_time":op,"open_time_utc":utc(op),"close_time":end-1,"close_time_utc":utc(end-1),
                 "open":str(r[1]),"high":str(r[2]),"low":str(r[3]),"close":str(r[4]),
                 "volume":str(r[5]),"quote_volume":quote,"trade_count":trades,"is_closed":True,
                 "source_url":m["url"],"source_response_sha256":m["body_sha256"],
                 "captured_at_utc":m["received_at_utc"],"provenance":provenance}
            kept[op]=row
            if v==0:zero.append(op)
        except Exception as exc:
            errors.append({"row_index":idx,"error":str(exc),"response_id":m["id"],"row":r})
    rows=[kept[t] for t in sorted(kept)]
    if expected_start is None and len(rows)>cap: rows=rows[-cap:]
    opens={r["open_time"] for r in rows}
    start=expected_start if expected_start is not None else cutoff-cap*step
    if earliest is not None:start=max(start,earliest)
    wanted=set(range(start,cutoff,step))
    missing=sorted(wanted-opens)
    internal=sorted(set(range(min(opens),max(opens)+step,step))-opens) if opens else []
    latest=max(opens)+step if opens else None
    shortage=len(rows)<cap and expected_start is None
    hist=("earliest_available_history_confirmed" if shortage and earliest is not None and min(opens or {0})==earliest
          else "short_history_unverified" if shortage else "target_count_reached")
    flags=[]
    if errors:flags.append("invalid_rows")
    if dupes:flags.append("duplicates")
    if missing:flags.append("missing_expected_candles")
    if latest!=cutoff:flags.append("stale_or_empty")
    if hist=="short_history_unverified":flags.append(hist)
    path=client.out/folder/(symbol+"_"+interval+".csv")
    csv_save(path,rows,FIELDS)
    meta={"exchange":exchange,"symbol":symbol,"interval":interval,"status":"FAIL" if flags else "PASS",
          "flags":flags,"csv_file":str(path.relative_to(client.out)),"csv_bytes":path.stat().st_size,
          "csv_sha256":sha(path.read_bytes()),"candles":len(rows),"raw_rows":len(packed),
          "target_max":cap if expected_start is None else len(wanted),"expected_available":len(wanted),
          "coverage":len(opens&wanted)/len(wanted) if wanted else None,
          "capacity_coverage":len(rows)/cap if expected_start is None else None,"history_status":hist,
          "earliest_available_open_utc":utc(earliest) if earliest is not None else None,
          "first_open_utc":utc(min(opens)) if opens else None,
          "latest_close_exclusive_utc":utc(latest) if latest else None,"cutoff_utc":utc(cutoff),
          "freshness_lag_ms":cutoff-latest if latest else None,"missing_count":len(missing),
          "missing_open_times":missing,"internal_gap_count":len(internal),"internal_missing_open_times":internal,
          "duplicate_open_times":dupes,"invalid_rows":errors,"zero_volume_count":len(zero),
          "zero_volume_open_times":zero,"unclosed_excluded":unclosed,"provenance":provenance,
          "response_ids":sorted({m["id"] for _,m in packed})}
    save(path.with_suffix(".quality.json"),meta)
    return meta,rows

def finish(client,manifest):
    manifest["finished_at_utc"]=utc();manifest["request_count"]=len(client.calls)
    manifest["http_status_counts"]=dict(Counter(str(x["http_status"]) for x in client.calls))
    manifest["http_errors"]=[x for x in client.calls if x["http_status"]!=200 or x["error"]]
    save(client.out/"http_requests.json",client.calls)
    save(client.out/"manifest.json",manifest)
    for m in client.calls: assert sha((client.out/m["body_file"]).read_bytes())==m["body_sha256"]
    for d in manifest.get("datasets",[])+manifest.get("backup_datasets",[]):
        assert sha((client.out/d["csv_file"]).read_bytes())==d["csv_sha256"]
    files=sorted(p for p in client.out.rglob("*") if p.is_file() and p.name!="SHA256SUMS")
    (client.out/"SHA256SUMS").write_text("".join(sha(p.read_bytes())+"  "+str(p.relative_to(client.out))+"\n" for p in files))
    compact={k:v for k,v in manifest.items() if k not in ("datasets","backup_datasets","http_errors")}
    keys=("symbol","interval","status","candles","expected_available","coverage","capacity_coverage",
          "history_status","first_open_utc","latest_close_exclusive_utc","missing_count","internal_gap_count",
          "zero_volume_count","csv_file","csv_sha256","provenance","flags","invalid_rows","missing_open_times")
    compact["datasets"]=[{k:d.get(k) for k in keys} for d in manifest.get("datasets",[])]
    compact["backup_datasets"]=[{k:d.get(k) for k in keys} for d in manifest.get("backup_datasets",[])]
    compact["http_errors"]=[{k:m.get(k) for k in ("url","http_status","error","body_sha256")} for m in manifest["http_errors"]]
    compact["manifest_sha256"]=sha((client.out/"manifest.json").read_bytes())
    compact["sha256sums_sha256"]=sha((client.out/"SHA256SUMS").read_bytes())
    print("LIVE_DATA_02_RESULT_BEGIN");print(json.dumps(compact,sort_keys=True));print("LIVE_DATA_02_RESULT_END")
    return compact

def okx_history(client,symbol,interval,cutoff):
    packed=[];after=cutoff
    for page in range(5):
        obj,m=client.get(OKX,"/api/v5/market/history-candles",
             {"instId":symbol[:-4]+"-USDT","bar":{"1h":"1H","4h":"4H","1d":"1Dutc"}[interval],
              "after":after,"limit":300},label=f"okx_{symbol}_{interval}_{page}")
        if not isinstance(obj,dict) or obj.get("code")!="0":
            return packed,{"error":"OKX API unavailable for instrument","response_id":m["id"]}
        rr=obj.get("data",[])
        if not rr:break
        packed.extend((r,m) for r in rr)
        oldest=min(int(r[0]) for r in rr)
        if oldest>=after:return packed,{"error":"OKX pagination did not advance"}
        after=oldest
        if len(packed)>=1000 or len(rr)<300:break
    return packed,None

def market(out):
    client=Client(out);save(out/"universe_policy.json",POLICY)
    ex,exm=client.get(BINANCE,"/api/v3/exchangeInfo",label="exchangeInfo")
    ticker,tm=client.get(BINANCE,"/api/v3/ticker/24hr",{"type":"FULL"},label="ticker24h")
    clock=client.clock(BINANCE)
    assert isinstance(ex,dict) and isinstance(ex.get("symbols"),list) and isinstance(ticker,list) and clock["status"]=="PASS","Universe source unavailable"
    snapshot=clock["cutoff_ms"]
    tick={r["symbol"]:r for r in ticker};assets={r["baseAsset"] for r in ex["symbols"]}
    universe=[];eligible=[]
    for sym in ex["symbols"]:
        if sym["quoteAsset"]!="USDT":continue
        symbol=sym["symbol"];base=sym["baseAsset"];reasons=[]
        tradeable=sym["status"]=="TRADING" and sym.get("isSpotTradingAllowed") is True
        if not tradeable:reasons.append("not_TRADING_spot")
        if base.upper() in STABLE:reasons.append("stablecoin")
        if base in FIAT:reasons.append("fiat")
        if base in YIELD_RECEIPTS:reasons.append("stable_value_yield_receipt")
        if base in LEVERAGED_ASSETS or re.search(r"(?:2|3|5)[LS]$",base) or any(base.endswith(s) and base[:-len(s)] in assets for s in ("UP","DOWN","BULL","BEAR")):
            reasons.append("leveraged_token")
        t=tick.get(symbol);volume=None
        try:
            assert t is not None,"missing ticker"
            volume=Decimal(t["quoteVolume"])
            assert volume.is_finite() and volume>0,"nonpositive quote volume"
            assert abs(snapshot-int(t["closeTime"]))<=300000,"stale ticker"
            assert int(t["openTime"])<int(t["closeTime"]),"invalid ticker window"
        except Exception as exc:reasons.append(str(exc))
        row={"symbol":symbol,"base_asset":base,"quote_asset":"USDT","status":sym["status"],
             "is_spot_trading_allowed":sym.get("isSpotTradingAllowed"),"tradeable":tradeable,
             "quote_volume_24h":str(volume) if volume is not None else "",
             "ticker_open_time":t.get("openTime") if t else None,"ticker_close_time":t.get("closeTime") if t else None,
             "eligible":not reasons,"exclusion_reasons":";".join(reasons),"rank":None,"selected":False,"core":symbol in POLICY["core_symbols"]}
        universe.append(row)
        if not reasons:eligible.append(row)
    eligible.sort(key=lambda x:(-Decimal(x["quote_volume_24h"]),x["symbol"]))
    for rank,row in enumerate(eligible,1):row["rank"]=rank
    selected=eligible[:50]
    for core in POLICY["core_symbols"]:
        match=next((r for r in eligible if r["symbol"]==core),None)
        assert match is not None,core+" core not eligible"
        if match not in selected:selected.append(match)
    for row in selected:row["selected"]=True
    fields=list(universe[0])
    csv_save(out/"all_usdt_pairs.csv",universe,fields)
    csv_save(out/"all_tradeable_usdt_spot.csv",[r for r in universe if r["tradeable"]],fields)
    csv_save(out/"ranking_all_eligible.csv",eligible,fields)
    csv_save(out/"ranking_selected.csv",selected,fields)
    csv_save(out/"excluded_pairs.csv",[r for r in universe if not r["eligible"]],fields)
    save(out/"universe_snapshot.json",{"exchange_info_request":exm["id"],"ticker_request":tm["id"],
         "snapshot_utc":utc(snapshot),"all_usdt_pairs":universe,"selected":selected})
    datasets=[];rechecks=[]
    for asset in selected:
        for interval,step in STEP.items():
            cutoff=snapshot//step*step
            packed,err=binance_fetch(client,asset["symbol"],interval,cutoff)
            earliest=None
            if packed and len(packed)<1000:
                first,firsterr=binance_fetch(client,asset["symbol"],interval,cutoff,start=0,limit=1,label="earliest")
                if first:earliest=int(first[0][0][0])
            info,rows=analyse(client,packed,"binance",asset["symbol"],interval,cutoff,"binance",earliest=earliest)
            if err:info["fetch_error"]=err;info["status"]="FAIL"
            datasets.append(info)
            if info["status"]!="PASS":
                bad=set(info["missing_open_times"])
                for invalid in info["invalid_rows"]:
                    try:bad.add(int(invalid["row"][0]))
                    except (ValueError,TypeError,IndexError):pass
                if bad:
                    lo=min(bad);hi=max(bad)+step
                    # A bounded same-source recheck is separate evidence, never a
                    # fabricated fill or a silent replacement of the first response.
                    if (hi-lo)//step<=1000:
                        retry,retryerr=binance_fetch(client,asset["symbol"],interval,hi,start=lo,label="anomaly_recheck")
                        retry_info,_=analyse(client,retry,"binance",asset["symbol"],interval,hi,
                                             "source_rechecks",expected_start=lo)
                        rechecks.append({"symbol":asset["symbol"],"interval":interval,
                                         "target_bad_open_times":sorted(bad),"quality":retry_info,"fetch_error":retryerr})
            print("CAPTURE",asset["symbol"],interval,info["candles"],info["status"],flush=True)
    backup=[];okclock=client.clock(OKX)
    okinstruments,okmeta=client.get(OKX,"/api/v5/public/instruments",{"instType":"SPOT"},label="okx_spot_instruments")
    known={r["instId"]:r for r in (okinstruments.get("data",[]) if isinstance(okinstruments,dict) else [])}
    targets={(c,i) for c in POLICY["core_symbols"] for i in STEP}
    targets.update((d["symbol"],d["interval"]) for d in datasets if d["status"]!="PASS")
    backup_unavailable=[]
    for symbol,interval in sorted(targets):
        inst=known.get(symbol[:-4]+"-USDT")
        if okclock["status"]!="PASS" or not inst or inst.get("state")!="live":
            backup_unavailable.append({"symbol":symbol,"interval":interval,"reason":"OKX clock or live spot instrument unavailable"});continue
        cutoff=min(snapshot,okclock["cutoff_ms"])//STEP[interval]*STEP[interval]
        packed,err=okx_history(client,symbol,interval,cutoff)
        earliest=None
        if inst.get("listTime") and str(inst["listTime"]).isdigit():
            earliest=int(inst["listTime"])//STEP[interval]*STEP[interval]
        info,rows=analyse(client,packed,"okx",symbol,interval,cutoff,"okx_independent",earliest=earliest)
        if err:info["fetch_error"]=err;info["status"]="FAIL"
        backup.append(info)
    fields2=["symbol","interval","status","candles","expected_available","coverage","capacity_coverage",
             "history_status","latest_close_exclusive_utc","freshness_lag_ms","missing_count","internal_gap_count",
             "zero_volume_count","csv_file","csv_sha256"]
    csv_save(out/"coverage.csv",datasets,fields2)
    hard=[{"symbol":d["symbol"],"interval":d["interval"],"flags":d["flags"]} for d in datasets if d["status"]!="PASS"]
    manifest={"study":"LIVE-DATA-02-B","run_id":os.environ["GITHUB_RUN_ID"],"commit":os.environ["GITHUB_SHA"],
       "snapshot_utc":utc(snapshot),"binance_clock":clock,"okx_clock":okclock,
       "policy_sha256":sha((out/"universe_policy.json").read_bytes()),
       "universe_usdt_count":len(universe),"tradeable_usdt_count":sum(r["tradeable"] for r in universe),
       "eligible_count":len(eligible),"selected_count":len(selected),"ranking":selected,
       "excluded_tradeable":[r for r in universe if r["tradeable"] and not r["eligible"]],
       "datasets":datasets,"backup_datasets":backup,"backup_unavailable":backup_unavailable,
       "source_anomaly_rechecks":rechecks,
       "primary_candles":sum(d["candles"] for d in datasets),"primary_files":len(datasets),
       "pass_files":sum(d["status"]=="PASS" for d in datasets),"failed_items":hard,
       "short_history":[{"symbol":d["symbol"],"interval":d["interval"],"candles":d["candles"],"history_status":d["history_status"]} for d in datasets if d["candles"]<1000],
       "zero_volume_total":sum(d["zero_volume_count"] for d in datasets),
       "source_separation":"OKX never merged into Binance; backup core BTC/ETH and any failed primary series only",
       "purpose":"Historical research data only; selection observed now, not historical point-in-time universe",
       "original_archive_written":False,"main_deployed":False}
    finish(client,manifest)
    if hard:raise SystemExit("Some primary datasets failed quality checks; inspect manifest")

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--out",type=Path,default=Path("live-data-02-B"))
    args=ap.parse_args();market(args.out)
