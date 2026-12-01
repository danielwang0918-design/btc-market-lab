"""Bounded LIVE-DATA-03 capture. Immutable old evidence, versioned universe, separate exchanges."""
from __future__ import annotations
import argparse,csv,json,os,shutil,sys,zipfile
from collections import Counter
from decimal import Decimal
from pathlib import Path
from live_data_02_market import (Client,BINANCE,OKX,STEP,STABLE,FIAT,LEVERAGED_ASSETS,YIELD_RECEIPTS,
                                analyse,binance_fetch,okx_history,sha,save,csv_save,utc)
BASELINE_SHA="d5c6e8405a85c9817965c56b1407975d6fbcbf11257523513668585db818e3b5"
BASELINE_MANIFEST="2169945adedf14ae40f2804ed67d34fd54bfd470d6b2e349cb62d326fc1bc3f7"
POLICY=json.loads(Path(__file__).with_name("LIVE_DATA_03_CLASSIFICATION.json").read_text())
PURE=set(POLICY["pure_pool_categories"])
MACRO=set(POLICY["macro_categories"])
def category(base):
    if base in STABLE:return "stablecoin"
    if base in FIAT:return "fiat"
    if base in YIELD_RECEIPTS:return "yield_receipt"
    if base in POLICY["stocks"]:return "tokenized_equity"
    if base in POLICY["commodities"]:return "commodity"
    if base in POLICY["wrapped"]:return "wrapped"
    if base in POLICY["meme"]:return "meme"
    if base.endswith("B") and base not in POLICY["crypto_b_exceptions"]:return "classification_review"
    return "native_crypto"
def readcsv(p):return list(csv.DictReader(p.open(encoding="utf-8-sig",newline="")))
def normpack(rows):
    out=[]
    for r in rows:
        raw=[int(r["open_time"]),r["open"],r["high"],r["low"],r["close"],r["volume"],
             int(r["close_time"]),r["quote_volume"],r["trade_count"],"0","0","0"]
        meta={"id":"prior_"+r["source_response_sha256"][:12],"url":r["source_url"],
              "body_sha256":r["source_response_sha256"],"received_at_utc":r["captured_at_utc"]}
        out.append((raw,meta))
    return out
def fingerprint(raw):return (int(raw[0]),*(Decimal(str(raw[i])) for i in range(1,6)),int(raw[6]),Decimal(str(raw[7])))
def file_inventory(root):
    return {str(p.relative_to(root)):sha(p.read_bytes()) for p in sorted(root.rglob("*")) if p.is_file() and p.name!="SHA256SUMS"}
def write_inventory(root):
    values=file_inventory(root)
    (root/"SHA256SUMS").write_text("".join(v+"  "+k+"\n" for k,v in values.items()))
    return values
def baseline(zip_path,out):
    assert sha(zip_path.read_bytes())==BASELINE_SHA,"Baseline ZIP SHA256 mismatch"
    dest=out/"original_50"
    with zipfile.ZipFile(zip_path) as z:
        for n in z.namelist():
            assert not Path(n).is_absolute() and ".." not in Path(n).parts,"Unsafe ZIP member"
        z.extractall(dest)
    assert sha((dest/"manifest.json").read_bytes())==BASELINE_MANIFEST,"Baseline manifest changed"
    for line in (dest/"SHA256SUMS").read_text().splitlines():
        digest,name=line.split("  ",1)
        assert sha((dest/name).read_bytes())==digest,"Original evidence SHA mismatch: "+name
    shutil.copyfile(zip_path,out/"LIVE-DATA-02-original.zip")
    m=json.loads((dest/"manifest.json").read_text())
    assert len(m["ranking"])==50 and len(m["datasets"])==150
    return dest,m,file_inventory(dest)
def capture(out,baseline_zip,previous=None):
    out.mkdir(parents=True,exist_ok=False)
    oldroot,oldmanifest,oldinventory=baseline(baseline_zip,out)
    client=Client(out)
    save(out/"classification_policy.json",POLICY)
    original=[dict(r,category=category(r["base_asset"])) for r in oldmanifest["ranking"]]
    csv_save(out/"original_50_classification.csv",original,list(original[0]))
    state=json.loads((previous/"state.json").read_text()) if previous else None
    if previous:
        if (previous/"historical_raw").is_dir():
            shutil.copytree(previous/"historical_raw",out/"historical_raw")
        sources=[previous]
        peer=previous.parent/"current"
        if previous.name=="resume_check" and peer!=previous and (peer/"state.json").is_file():
            sources.append(peer)
        for source in sources:
            source_state=json.loads((source/"state.json").read_text())
            archive_path=out/"historical_raw"/str(source_state["snapshot_ms"])
            if (source/"raw").is_dir() and not archive_path.exists():
                archive_path.parent.mkdir(exist_ok=True)
                shutil.copytree(source/"raw",archive_path)
    prevroot=previous if previous else oldroot
    prevdatasets=state["datasets"] if state else oldmanifest["datasets"]
    oldds={(d["symbol"],d["interval"]):d for d in prevdatasets if d["exchange"]=="binance" or "exchange" not in d}
    ex,exm=client.get(BINANCE,"/api/v3/exchangeInfo",label="exchangeInfo")
    ticks,tm=client.get(BINANCE,"/api/v3/ticker/24hr",{"type":"FULL"},label="ticker24h")
    clock=client.clock(BINANCE)
    assert isinstance(ex,dict) and isinstance(ticks,list) and clock["status"]=="PASS","Universe/clock source unavailable"
    snapshot=clock["cutoff_ms"];tick={r["symbol"]:r for r in ticks};assets={r["baseAsset"] for r in ex["symbols"]}
    universe=[]
    import re
    for s in ex["symbols"]:
        if s["quoteAsset"]!="USDT":continue
        symbol=s["symbol"];base=s["baseAsset"];cat=category(base);t=tick.get(symbol,{})
        reasons=[];tradeable=s["status"]=="TRADING" and s.get("isSpotTradingAllowed") is True
        if not tradeable:reasons.append("not_TRADING_spot")
        if cat not in PURE:reasons.append(cat)
        if base in LEVERAGED_ASSETS or re.search(r"(?:2|3|5)[LS]$",base) or any(base.endswith(x) and base[:-len(x)] in assets for x in ("UP","DOWN","BULL","BEAR")):reasons.append("leveraged_token")
        try:
            v=Decimal(t["quoteVolume"]);assert v.is_finite() and v>0,"nonpositive_quote_volume"
            assert abs(snapshot-int(t["closeTime"]))<=300000,"stale_ticker"
            assert int(t["openTime"])<int(t["closeTime"]),"bad_ticker_window"
        except Exception as exc:
            v=Decimal(0);reasons.append(str(exc))
        universe.append({"symbol":symbol,"base_asset":base,"category":cat,"status":s["status"],
                         "tradeable":tradeable,"quote_volume_24h":str(v),"ticker_open_ms":t.get("openTime"),
                         "ticker_close_ms":t.get("closeTime"),"eligible_pure":not reasons,
                         "exclusions":";".join(reasons),"pure_rank":None,"selected":False,
                         "snapshot_utc":utc(snapshot)})
    ranked=sorted([r for r in universe if r["eligible_pure"]],key=lambda r:(-Decimal(r["quote_volume_24h"]),r["symbol"]))
    assert len(ranked)>=50
    for i,r in enumerate(ranked,1):r["pure_rank"]=i
    selected=ranked[:50]
    assert {"BTCUSDT","ETHUSDT"}<={r["symbol"] for r in selected},"Core BTC/ETH not in pure top 50"
    for r in selected:r["selected"]=True
    fields=list(universe[0])
    csv_save(out/"universe_classified.csv",universe,fields)
    csv_save(out/"pure_crypto_ranking.csv",selected,fields)
    macro=[r for r in universe if r["category"] in MACRO and r["tradeable"]]
    csv_save(out/"macro_watchlist.csv",[dict(r,actively_tracked=r["symbol"] in {x["symbol"] for x in original}) for r in macro],fields+["actively_tracked"])
    prev_universe=state["ranking"] if state else [
        dict(r,category=category(r["base_asset"])) for r in readcsv(oldroot/"ranking_all_eligible.csv")
        if category(r["base_asset"]) in PURE][:50]
    prevsymbols={r["symbol"] for r in prev_universe};selectedsymbols={r["symbol"] for r in selected}
    transitions={"prior_snapshot_utc":state["snapshot_utc"] if state else oldmanifest["snapshot_utc"],
                 "snapshot_utc":utc(snapshot),"entered":sorted(selectedsymbols-prevsymbols),
                 "exited":sorted(prevsymbols-selectedsymbols),
                 "retained":sorted(prevsymbols&selectedsymbols),
                 "prior_ranking":prev_universe,"current_ranking":selected}
    save(out/"rank_transitions.json",transitions)
    history=out/"ranking_history"
    if previous and (previous/"ranking_history").is_dir():shutil.copytree(previous/"ranking_history",history)
    history.mkdir(exist_ok=True)
    if not previous:save(history/"LIVE-DATA-02-pure-classification.json",{"snapshot_utc":oldmanifest["snapshot_utc"],"ranking":prev_universe})
    save(history/(str(snapshot)+".json"),transitions)
    # All original 50 stay observed, even after exiting the pure pool.
    tracked=selectedsymbols|{r["symbol"] for r in original}
    if state:tracked.update(state["tracked_symbols"])
    uindex={r["symbol"]:r for r in universe}
    datasets=[];increment=[];overlap_errors=[]
    for symbol in sorted(tracked):
        for interval,step in STEP.items():
            cutoff=snapshot//step*step;prior=oldds.get((symbol,interval))
            before=[];old_rows=[]
            if prior:
                p=prevroot/prior["csv_file"]
                assert sha(p.read_bytes())==prior["csv_sha256"],"Prior accepted CSV changed"
                old_rows=readcsv(p);before=normpack(old_rows)
            mode="incremental" if before else "historical_bootstrap"
            start=max(0,int(before[-1][0][0])-step) if before else None
            fresh,err=binance_fetch(client,symbol,interval,cutoff,start=start,label=mode)
            if fresh and len(fresh)==1000 and before and int(fresh[-1][0][0])+step<cutoff:
                cursor=int(fresh[-1][0][0])+step
                for page in range(20):
                    rr,e=binance_fetch(client,symbol,interval,cutoff,start=cursor,label="increment_page_"+str(page))
                    if e:err=e;break
                    if not rr:break
                    fresh.extend(rr);nxt=int(rr[-1][0][0])+step
                    if nxt<=cursor:err={"error":"pagination_not_advancing"};break
                    cursor=nxt
                    if cursor>=cutoff:break
            packed={int(r[0]):(r,m) for r,m in before}
            overlap=0;added=0;new_duplicates=[];seen=set()
            for r,m in fresh:
                op=int(r[0])
                if op in seen:new_duplicates.append(op)
                seen.add(op)
                if op in packed:
                    overlap+=1
                    if fingerprint(r)!=fingerprint(packed[op][0]):
                        overlap_errors.append({"symbol":symbol,"interval":interval,"open_time":op,"prior":packed[op][0],"received":r,"response_id":m["id"]})
                    continue
                packed[op]=(r,m);added+=1
            earliest=None
            if not before and fresh and len(fresh)<1000:
                first,e=binance_fetch(client,symbol,interval,cutoff,start=0,limit=1,label="earliest")
                if first:earliest=int(first[0][0][0])
            elif before:
                earliest=prior.get("earliest_available_open_utc")
                if earliest:earliest=int(__import__("datetime").datetime.fromisoformat(earliest).timestamp()*1000)
            expected_start=int(before[0][0][0]) if before else None
            info,rows=analyse(client,[packed[k] for k in sorted(packed)],"binance",symbol,interval,cutoff,
                              "binance",expected_start=expected_start,earliest=earliest,
                              provenance="observed_incremental" if before else "retrospective_bootstrap")
            if old_rows:
                provenance_by_open={int(r["open_time"]):r["provenance"] for r in old_rows}
                for row in rows:
                    if row["open_time"] in provenance_by_open:row["provenance"]=provenance_by_open[row["open_time"]]
                csv_save(out/info["csv_file"],rows,__import__("live_data_02_market").FIELDS)
                info["csv_sha256"]=sha((out/info["csv_file"]).read_bytes())
                info["csv_bytes"]=(out/info["csv_file"]).stat().st_size
                info["prior_row_provenance_preserved"]=True
            if err:info["flags"].append("fetch_error");info["fetch_error"]=err
            if new_duplicates:info["flags"].append("duplicate_API_rows");info["duplicate_api_open_times"]=new_duplicates
            if any(e["symbol"]==symbol and e["interval"]==interval for e in overlap_errors):info["flags"].append("overlap_changed")
            if prior and prior["status"]!="PASS":
                info["flags"].append("unresolved_prior_quality_failure")
                info["prior_quality_flags"]=prior["flags"]
            info["status"]="FAIL" if info["flags"] else "PASS"
            new_valid=[r for r in rows if int(r["open_time"]) not in {int(x[0][0]) for x in before}]
            delta_path=out/"delta"/(symbol+"_"+interval+".csv")
            csv_save(delta_path,new_valid,list(rows[0]) if rows else __import__("live_data_02_market").FIELDS)
            info["delta_file"]=str(delta_path.relative_to(out))
            info["delta_sha256"]=sha(delta_path.read_bytes())
            info["delta_valid_rows"]=len(new_valid)
            info.update(category=uindex.get(symbol,{}).get("category",category(symbol[:-4])),
                        pure_selected=symbol in selectedsymbols,capture_mode=mode)
            save((out/info["csv_file"]).with_suffix(".quality.json"),info)
            datasets.append(info)
            increment.append({"symbol":symbol,"interval":interval,"mode":mode,"prior_rows":len(before),
                              "new_rows":added,"overlap_rows":overlap,"result_rows":len(rows),"status":info["status"],
                              "requested_start_ms":start,"closed_cutoff_utc":utc(cutoff)})
            print("CAPTURE03",symbol,interval,len(rows),info["status"],mode,"new",added,flush=True)
    backup=[];okclock=client.clock(OKX)
    oldbackup={(d["symbol"],d["interval"]):d for d in (state["backup_datasets"] if state else oldmanifest["backup_datasets"])}
    if okclock["status"]=="PASS":
        for symbol in ("BTCUSDT","ETHUSDT"):
            for interval,step in STEP.items():
                cutoff=min(snapshot,okclock["cutoff_ms"])//step*step
                prior=oldbackup.get((symbol,interval));prior_rows=[]
                if prior:
                    pp=prevroot/prior["csv_file"];assert sha(pp.read_bytes())==prior["csv_sha256"]
                    prior_rows=readcsv(pp)
                older={}
                for row in prior_rows:
                    rr=[int(row["open_time"]),row["open"],row["high"],row["low"],row["close"],
                        row["volume"],row["volume"],row["quote_volume"],"1"]
                    older[rr[0]]=(rr,{"id":"prior_okx_"+row["source_response_sha256"][:12],
                        "url":row["source_url"],"body_sha256":row["source_response_sha256"],
                        "received_at_utc":row["captured_at_utc"]})
                start=int(prior_rows[-1]["open_time"])-step if prior_rows else None
                after=cutoff;rr=[];e=None;overlap_bad=False;seen=set()
                for page in range(20):
                    params={"instId":symbol[:-4]+"-USDT","bar":{"1h":"1H","4h":"4H","1d":"1Dutc"}[interval],
                            "after":after,"limit":300}
                    if start is not None:params["before"]=start-1
                    obj,meta=client.get(OKX,"/api/v5/market/history-candles",params,label=f"okx_increment_{symbol}_{interval}_{page}")
                    if not isinstance(obj,dict) or obj.get("code")!="0":e={"error":"OKX response failure"};break
                    page_rows=obj.get("data",[])
                    if not page_rows:break
                    rr.extend((r,meta) for r in page_rows)
                    nxt=min(int(r[0]) for r in page_rows)
                    if nxt>=after:e={"error":"OKX pagination did not advance"};break
                    after=nxt
                    if len(page_rows)<300 or (start is not None and nxt<=start) or (start is None and len(rr)>=1000):break
                for row,meta in rr:
                    op=int(row[0])
                    if op in seen:e={"error":"Duplicate OKX API rows"}
                    seen.add(op)
                    if op in older:
                        a=older[op][0]
                        if tuple(Decimal(str(x)) for x in row[1:6]+[row[7]])!=tuple(Decimal(str(x)) for x in a[1:6]+[a[7]]):overlap_bad=True
                    else:older[op]=(row,meta)
                info,rows=analyse(client,[older[k] for k in sorted(older)],"okx",symbol,interval,cutoff,"okx_independent",
                                  expected_start=int(prior_rows[0]["open_time"]) if prior_rows else None)
                if e:info["fetch_error"]=e;info["flags"].append("fetch_error")
                if overlap_bad:info["flags"].append("overlap_changed")
                info["status"]="FAIL" if info["flags"] else "PASS"
                save((out/info["csv_file"]).with_suffix(".quality.json"),info)
                backup.append(info)
    assert oldinventory==file_inventory(oldroot),"Original 50 evidence modified"
    body_hashes={sha(p.read_bytes()) for p in out.rglob("*.body")}
    source_links=0
    for d in datasets+backup:
        for row in readcsv(out/d["csv_file"]):
            assert row["source_response_sha256"] in body_hashes,"Row references missing raw source evidence"
            source_links+=1
    save(out/"increment_audit.json",increment)
    save(out/"overlap_errors.json",overlap_errors)
    csv_save(out/"quality_coverage.csv",datasets,["symbol","interval","category","pure_selected","status","candles",
             "coverage","freshness_lag_ms","missing_count","internal_gap_count","zero_volume_count","csv_file","csv_sha256"])
    save(out/"http_requests.json",client.calls)
    manifest={"study":"LIVE-DATA-03","run_id":os.environ["GITHUB_RUN_ID"],"commit":os.environ["GITHUB_SHA"],
              "snapshot_utc":utc(snapshot),"snapshot_ms":snapshot,"binance_clock":clock,"okx_clock":okclock,
              "baseline_artifact_id":15481331574,"baseline_zip_sha256":BASELINE_SHA,"baseline_manifest_sha256":BASELINE_MANIFEST,
              "original_50_preserved":True,"original_50_files":len(oldmanifest["datasets"]),
              "original_class_counts":dict(Counter(r["category"] for r in original)),
              "policy_sha256":sha((out/"classification_policy.json").read_bytes()),
              "all_usdt_count":len(universe),"tradeable_usdt_count":sum(r["tradeable"] for r in universe),
              "eligible_pure_count":len(ranked),"ranking":selected,"tracked_symbols":sorted(tracked),
              "datasets":datasets,"backup_datasets":backup,
              "ranking_history_count":len(list(history.glob("*.json"))),"rank_transitions":transitions,
              "request_count":len(client.calls),"http_status_counts":dict(Counter(str(m["http_status"]) for m in client.calls)),
              "http_errors":[m for m in client.calls if m["http_status"]!=200 or m["error"]],
              "source_links_verified":source_links,"overlap_error_count":len(overlap_errors),"previous_snapshot_utc":state["snapshot_utc"] if state else oldmanifest["snapshot_utc"],
              "increment_new_rows":sum(r["new_rows"] for r in increment if r["mode"]=="incremental"),
              "bootstrap_rows":sum(r["new_rows"] for r in increment if r["mode"]=="historical_bootstrap"),
              "pure_pass_files":sum(d["status"]=="PASS" and d["pure_selected"] for d in datasets),
              "pure_candles":sum(d["candles"] for d in datasets if d["pure_selected"]),
              "failed_items":[{"symbol":d["symbol"],"interval":d["interval"],"flags":d["flags"]} for d in datasets if d["status"]!="PASS"],
              "classification_review":[r for r in universe if r["tradeable"] and r["category"]=="classification_review"],
              "main_deployed":False,"orders_or_strategy_operations":False,
              "previous_state_manifest_sha256":sha((previous/"state.json").read_bytes()) if previous else None}
    save(out/"state.json",manifest)
    for m in client.calls:assert sha((out/m["body_file"]).read_bytes())==m["body_sha256"]
    write_inventory(out)
    result={k:v for k,v in manifest.items() if k not in ("datasets","backup_datasets","http_errors","rank_transitions")}
    result["dataset_counts"]=[{k:d.get(k) for k in ("symbol","interval","category","pure_selected","status","candles","missing_count","csv_sha256","flags")} for d in datasets]
    result["backup_status"]=[{k:d.get(k) for k in ("symbol","interval","status","candles")} for d in backup]
    result["state_sha256"]=sha((out/"state.json").read_bytes())
    print("LIVE_DATA_03_CAPTURE_BEGIN");print(json.dumps(result,sort_keys=True));print("LIVE_DATA_03_CAPTURE_END")
    # Known failures remain explicit. Pure-pool acceptance is independent of the preserved macro anomalies.
    if any(d["pure_selected"] and d["status"]!="PASS" for d in datasets):raise SystemExit("Pure crypto quality failures")
    if any(d["status"]!="PASS" for d in backup) or len(backup)!=6:raise SystemExit("Independent OKX backup failed")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--baseline",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True);p.add_argument("--previous",type=Path)
    a=p.parse_args();capture(a.out,a.baseline,a.previous)
