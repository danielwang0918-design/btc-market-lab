"""Manifest-driven supplementation; no strategy, position, signal or stop-loss changes."""
import argparse,csv,io,json,os,time,zipfile,traceback,importlib.util,threading,urllib.error,calendar,shutil
from concurrent.futures import ThreadPoolExecutor
from collections import Counter,defaultdict
from datetime import datetime,timezone
from decimal import Decimal,InvalidOperation
from pathlib import Path
from research_core.data import sha,H,canonical
from research_core.audit import write_json,write_csv,clean_source
ROOT=Path(__file__).resolve().parent
D=Decimal
PINS=json.loads((ROOT/"pins.json").read_bytes())
ASSETS={"BTC","ETH","SOL","BNB","XRP","DOGE","ZEC","NEAR"}
def utc():return datetime.now(timezone.utc).isoformat()
def month(t):return datetime.fromtimestamp(t/1000,timezone.utc).strftime("%Y-%m")
def read_csv(b):return list(csv.DictReader(io.StringIO(b.decode("utf-8-sig"))))
def event_id(r):return r["asset"]+":"+r["signal_ms"]
def input_plan():
    raw=(ROOT/"inputs/STOP-LOSS-ROOT-05-PRECHECK.zip").read_bytes()
    if sha(raw)!=PINS["input_zip_sha256"]:raise ValueError("Input package changed")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        files={n:z.read(n) for n in z.namelist() if not n.endswith("/")}
    if set(files)!=set(PINS["members"]) or any(sha(b)!=PINS["members"][n] for n,b in files.items()):raise ValueError("Original input member changed")
    windows=read_csv(files["stop_loss_root_05/required_windows.csv"])
    manifest=read_csv(files["stop_loss_root_05/download_manifest.csv"])
    audit=read_csv(files["stop_loss_root_05/audit.csv"])
    keys=defaultdict(set);touches=defaultdict(set);events=set()
    if len(windows)!=1230 or len(manifest)!=513 or len(audit)!=8:raise ValueError("Original counts changed")
    for r in windows:
        a=r["asset"];start,end,t,s=map(int,(r["window_start_ms"],r["window_end_exclusive_ms"],r["fill_ms"],r["signal_ms"]))
        if a not in ASSETS or start!=t-24*H or end!=t or any(x%H for x in (start,end,t,s)) or s>t or r["ohlcv_window_valid"]!="True":
            raise ValueError("Original window specification invalid")
        eid=event_id(r)
        if eid in events:raise ValueError("Duplicate original event")
        events.add(eid);months=set()
        for k in range(start,end,H):
            key=(a,month(k));keys[key].add(k);touches[key].add(eid);months.add(month(k))
        if r["months"]!=";".join(sorted(months)):raise ValueError("Original month membership changed")
    if sum(map(len,keys.values()))!=28961 or len(keys)!=513:raise ValueError("Unique requested keys differ")
    seen=set()
    for r in manifest:
        key=(r["asset"],r["month_utc"]);validate_url(r)
        if key in seen or key not in keys or len(keys[key])!=int(r["required_unique_bars"]) or len(touches[key])!=int(r["events_touching_month"]):
            raise ValueError("Manifest does not match original windows")
        seen.add(key)
    return files,windows,manifest,audit,keys

def validate_url(r):
    a,m=r["asset"],r["month_utc"]
    if a not in ASSETS or len(m)!=7 or datetime.strptime(m,"%Y-%m").strftime("%Y-%m")!=m:raise ValueError("Invalid source identity")
    name=a+"USDT-1h-"+m+".zip"
    expected="https://data.binance.vision/data/spot/monthly/klines/"+a+"USDT/1h/"+name
    if r["url"]!=expected or r["checksum_url"]!=expected+".CHECKSUM":raise ValueError("Nonofficial or wrong product URL")
    return True

def original_data(archive,legacy,audit,out):
    import sys
    sys.path.insert(0,str(legacy.resolve()))
    seed=(archive/"forward_archive/frozen_history_v1.zip").read_bytes()
    lock_raw=(legacy/"PROSPECTIVE_LOCK_V1.json").read_bytes()
    if sha(seed)!=PINS["seed_sha256"] or sha(lock_raw)!=PINS["lock_sha256"]:raise ValueError("Pinned seed/lock changed")
    lock=json.loads(lock_raw);original={};quality=[];quarantine=[]
    with zipfile.ZipFile(io.BytesIO(seed)) as z:
        if z.testzip() is not None or len(set(z.namelist()))!=len(z.namelist()):raise ValueError("Original seed ZIP invalid")
        for name,meta in lock["frozen_data_prefixes"].items():
            b=z.read(name)
            if sha(b)!=meta["sha256"] or len(b)!=meta["bytes"]:raise ValueError("Original 24 CSV hash mismatch")
        for a in audit:
            asset=a["asset"];name=asset+"USDT_1h.csv";raw=z.read(name);meta=lock["frozen_data_prefixes"][name]
            if sha(raw)!=a["sha256"] or int(a["rows"])!=meta["frozen_bars"]:raise ValueError("ROOT-05 original differs from PR31 source")
            clean,bad,q=clean_source(raw,meta,name);valid={int(r["open_time"]) for _,r in clean};del clean
            data={}
            for index,r in enumerate(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))),2):
                t=int(r["open_time"])
                if t in data:raise ValueError("Original timestamp duplicate")
                values=tuple(D(r[k]) for k in ("open","high","low","close","volume"))
                data[t]=(values,index,int(r["close_time"]),int(r["exchange_close_time"]),r["is_closed"],t in valid)
            original[asset]=data;quality.append(q);quarantine.extend(bad)
    (out/"original_frozen_history_v1.zip").write_bytes(seed)
    (out/"original_lock.json").write_bytes(lock_raw)
    write_csv(out/"original_source_audit.csv",quality);write_csv(out/"original_source_quarantine.csv",quarantine,
        ["file","csv_row","open_time","reasons","raw_row_json"])
    for r in audit:
        asset=r["asset"];print("ORIGINAL_VERIFIED",asset,r["rows"],r["sha256"],flush=True)
    return original,quality

class Halted(Exception):pass
class Transport:
    def __init__(self,engine,out):
        spec=importlib.util.spec_from_file_location("reused_vision",engine/"research/market_force_05/smoke.py")
        self.module=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.module)
        self.out=out;self.halted=threading.Event();self.lock=threading.Lock();self.rate=threading.Lock();self.last=0.;self.http=[]
        self.module.selftest()
    def fetch(self,url,folder,kind):
        for attempt in range(1,4):
            if self.halted.is_set():raise Halted("403/451 stopped all new requests to this source")
            with self.rate:
                delay=.12-(time.monotonic()-self.last)
                if delay>0:time.sleep(delay)
                if self.halted.is_set():raise Halted("Source halted")
                self.last=time.monotonic()
            rec=dict(url=url,attempt=attempt,started_at=utc(),kind=kind)
            try:
                data=self.module.get(url)
                dest=folder/(kind+".attempt"+str(attempt))
                dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
                rec.update(http_status=200,received_at=utc(),bytes=len(data),sha256=sha(data),
                           raw_path=str(dest.relative_to(self.out)),status="RECEIVED")
                with self.lock:self.http.append(rec)
                return data,rec
            except urllib.error.HTTPError as e:
                body=e.read(10000);dest=folder/(kind+".attempt"+str(attempt)+".error")
                dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(body)
                rec.update(http_status=e.code,received_at=utc(),bytes=len(body),sha256=sha(body),error=str(e),
                           raw_path=str(dest.relative_to(self.out)),status="HTTP_ERROR")
                with self.lock:self.http.append(rec)
                if e.code in (403,451):self.halted.set();raise
                if e.code not in (429,500,502,503,504) or attempt==3:raise
                wait=min(30,max(1,int(e.headers.get("Retry-After","2")))) if e.headers.get("Retry-After","2").isdigit() else 2
                time.sleep(wait)
            except (TimeoutError,urllib.error.URLError) as e:
                rec.update(http_status=None,received_at=utc(),error=repr(e),status="NETWORK_ERROR")
                with self.lock:self.http.append(rec)
                if attempt==3:raise
                time.sleep(attempt)
    def acquire(self,r):
        name=r["url"].rsplit("/",1)[1];folder=self.out/"raw"/r["asset"]/name
        result=dict(r,status="UNKNOWN",retrieved_at=utc(),zip_sha256=None,checksum_sha256=None)
        try:
            checksum,cr=self.fetch(r["checksum_url"],folder,"CHECKSUM")
            data,dr=self.fetch(r["url"],folder,"ZIP")
            h=self.module.verify(data,checksum,name)
            result.update(status="VERIFIED",zip_sha256=h,checksum_sha256=sha(checksum),zip_bytes=len(data),
                zip_path=dr["raw_path"],checksum_path=cr["raw_path"],retrieved_at=dr["received_at"])
        except urllib.error.HTTPError as e:result.update(status="HTTP_ERROR",http_status=e.code,error=str(e))
        except Halted as e:result.update(status="SOURCE_HALTED",error=str(e))
        except Exception as e:result.update(status="FAIL",error=repr(e))
        return result

def parse_row(row,stamp,now_ms):
    if len(row)!=12:raise ValueError("Expected 12 official Spot kline columns")
    scale=1000 if stamp[:7]>="2025-01" else 1
    raw_open,raw_close=int(row[0]),int(row[6])
    if raw_open%(H*scale) or raw_close!=raw_open+H*scale-1 or (raw_close+1)%scale:
        raise ValueError("Timestamp unit/alignment/inclusive close mismatch")
    t=raw_open//scale;end=(raw_close+1)//scale
    if (len(stamp)==10 and datetime.fromtimestamp(t/1000,timezone.utc).strftime("%Y-%m-%d")!=stamp) or month(t)!=stamp[:7] or end>now_ms:raise ValueError("Wrong month or unclosed candle")
    values=tuple(D(row[i]) for i in (1,2,3,4,5,7,9,10))
    if not all(x.is_finite() for x in values):raise ValueError("Nonfinite OHLCV/flow")
    o,h,l,c,v,quote,buy,buyq=values
    if not (0<l<=min(o,c)<=max(o,c)<=h and v>0 and quote>0):raise ValueError("Invalid/nonpositive OHLCV")
    if not 0<=buy<=v or not 0<=buyq<=quote or int(row[8])<0:raise ValueError("Invalid reported taker volume/trade count")
    return dict(open_ms=t,end_ms=end,raw_open_time=row[0],raw_close_time=row[6],timestamp_unit="us" if scale==1000 else "ms",
        o=str(o),h=str(h),l=str(l),c=str(c),volume_base=str(v),volume_quote=str(quote),number_of_trades=row[8],
        taker_buy_base=str(buy),taker_sell_base=str(v-buy),delta_base=str(2*buy-v),
        taker_buy_quote=str(buyq),taker_sell_quote=str(quote-buyq),delta_quote=str(2*buyq-quote))

def compare(original,flow):
    values=tuple(D(flow[k]) for k in ("o","h","l","c","volume_base"))
    differences={k:dict(original=str(a),archive=str(b)) for k,a,b in zip(("open","high","low","close","volume"),original[0],values) if a!=b}
    if original[2]!=flow["end_ms"]-1 or original[3]!=flow["end_ms"]-1:differences["close_time"]=dict(original=original[2],exchange_close=original[3],archive=flow["end_ms"]-1)
    if original[4].lower()!="true" or not original[5]:differences["original_quality"]="QUARANTINED_OR_UNCLOSED"
    return differences

def read_official(result,out,original,now_ms):
    with zipfile.ZipFile(out/result["zip_path"]) as z:
        payload=z.read(z.namelist()[0]);csv_hash=sha(payload)
    rows=list(csv.reader(io.StringIO(payload.decode("utf-8-sig"))))
    if rows and rows[0][0].strip().lower().replace(" ","_")=="open_time":rows=rows[1:];offset=2
    else:offset=1
    seen=set();duplicates=set();good={};issues=[];comparisons=[]
    asset=result["asset"]
    for index,row in enumerate(rows,offset):
        t=None
        try:
            t=int(row[0])//(1000 if result["month_utc"]>="2025-01" else 1)
            if t in seen:duplicates.add(t)
            seen.add(t)
            flow=parse_row(row,result.get("stamp",result["month_utc"]),now_ms)
            flow.update(asset=asset,symbol=asset+"USDT",venue="Binance",product="spot",interval="1h",
                source_url=result["url"],source_zip_sha256=result["zip_sha256"],official_checksum_sha256=result["checksum_sha256"],
                source_csv_sha256=csv_hash,source_csv_row=index,received_at=result["retrieved_at"],
                observation_origin="retrospective_backfill",availability_basis="historical publication/receipt UNKNOWN",
                sell_derivation="reported_total_minus_reported_taker_buy")
            old=original[asset].get(t)
            diff=compare(old,flow) if old is not None else {"original_row":"MISSING"}
            status="MATCH" if not diff else "MISMATCH" if old is not None else "NO_ORIGINAL_ROW"
            comparisons.append(dict(asset=asset,open_ms=t,status=status,source_url=result["url"],source_csv_row=index,
                original_csv_row=old[1] if old else None,differences_json=json.dumps(diff,sort_keys=True)))
            if not diff:good[t]=flow
            else:issues.append(dict(asset=asset,open_ms=t,reason="OHLCV_"+status,source_url=result["url"],source_csv_row=index,detail=json.dumps(diff,sort_keys=True)))
        except (ValueError,InvalidOperation,IndexError) as e:
            issues.append(dict(asset=asset,open_ms=t,reason="OFFICIAL_ROW_INVALID",source_url=result["url"],source_csv_row=index,
                               detail=repr(e)+"; raw="+json.dumps(row)))
    for t in duplicates:
        good.pop(t,None);issues.append(dict(asset=asset,open_ms=t,reason="DUPLICATE_OFFICIAL_TIMESTAMP",source_url=result["url"],source_csv_row=None,detail="All occurrences excluded"))
    expected=calendar.monthrange(int(result["month_utc"][:4]),int(result["month_utc"][5:7]))[1]*24 if result.get("frequency","monthly")=="monthly" else 24
    result.update(csv_sha256=csv_hash,raw_rows=len(rows),expected_calendar_rows=expected,duplicate_timestamps=len(duplicates),
        invalid_or_mismatched_rows=len(issues),matched_rows=len(good),first_open_ms=min(seen) if seen else None,last_open_ms=max(seen) if seen else None,
        gaps_in_returned_range=sum((b-a)//H-1 for a,b in zip(sorted(seen),sorted(seen)[1:]) if b-a>H))
    return good,issues,comparisons

def daily_fallback(r,needed):
    plans=[]
    for day in sorted({datetime.fromtimestamp(t/1000,timezone.utc).strftime("%Y-%m-%d") for t in needed}):
        name=r["asset"]+"USDT-1h-"+day+".zip"
        url="https://data.binance.vision/data/spot/daily/klines/"+r["asset"]+"USDT/1h/"+name
        plans.append(dict(asset=r["asset"],month_utc=r["month_utc"],url=url,checksum_url=url+".CHECKSUM",frequency="daily",
                          fallback_reason="MONTHLY_HTTP_404",parent_monthly_url=r["url"],stamp=day))
    return plans

def collect_sources(manifest,keys,original,transport,out,now_ms):
    results=[];flows={};issues=[];comparisons=[]
    def consume(r):
        results.append(r)
        if r["status"]!="VERIFIED":return
        good,bad,checks=read_official(r,out,original,now_ms);issues.extend(bad);comparisons.extend(checks)
        for t,flow in good.items():
            if t not in keys[(r["asset"],r["month_utc"])]:continue
            key=(r["asset"],t)
            if key in flows:
                flows.pop(key);issues.append(dict(asset=key[0],open_ms=t,reason="DUPLICATE_ACROSS_SOURCES",source_url=r["url"],source_csv_row=None,detail="Excluded"))
            else:flows[key]=flow
    with ThreadPoolExecutor(max_workers=4) as pool:
        for n,r in enumerate(pool.map(transport.acquire,manifest),1):
            consume(r)
            if n%25==0 or n==len(manifest):
                print("ACQUISITION_PROGRESS",n,len(manifest),dict(Counter(x["status"] for x in results)),flush=True)
    fallback=[]
    for r in results:
        if r["status"]=="HTTP_ERROR" and r.get("http_status")==404 and not transport.halted.is_set():
            fallback.extend(daily_fallback(r,keys[(r["asset"],r["month_utc"])]))
    if fallback:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for r in pool.map(transport.acquire,fallback):consume(r)
    write_json(out/"acquisition_log.json",results);write_json(out/"http_responses.json",transport.http)
    write_csv(out/"official_row_issues.csv",issues,["asset","open_ms","reason","source_url","source_csv_row","detail"])
    write_csv(out/"ohlcv_comparison_all_archive_rows.csv",comparisons,
        ["asset","open_ms","status","source_url","source_csv_row","original_csv_row","differences_json"])
    return flows,results,issues,comparisons

def coverage(windows,keys,flows,issues,results,out):
    bykey=defaultdict(set)
    for i in issues:
        if i["open_ms"] is not None:bykey[(i["asset"],i["open_ms"])].add(i["reason"])
    source_for={(r["asset"],r["month_utc"]):r for r in results if r.get("frequency","monthly")=="monthly"}
    missing=[];bars_out=[];links=[];events=[]
    for (asset,m),times in sorted(keys.items()):
        for t in sorted(times):
            key=(asset,t)
            if key in flows:
                row=dict(flows[key],status="VERIFIED")
                row["flow_row_sha256"]=sha(canonical({k:row[k] for k in (
                    "asset","open_ms","end_ms","o","h","l","c","volume_base","volume_quote",
                    "taker_buy_base","taker_sell_base","delta_base","taker_buy_quote","taker_sell_quote","delta_quote")}))
                flows[key]=row;bars_out.append(row)
            else:
                reasons="|".join(sorted(bykey[key])) or "SOURCE_"+source_for[(asset,m)]["status"]
                missing.append(dict(asset=asset,open_ms=t,open_utc=datetime.fromtimestamp(t/1000,timezone.utc).isoformat(),
                                    reason=reasons,monthly_url=source_for[(asset,m)]["url"]))
                bars_out.append(dict(asset=asset,symbol=asset+"USDT",open_ms=t,status="UNKNOWN",missing_reason=reasons))
    for w in windows:
        a=w["asset"];eid=event_id(w);start,end=int(w["window_start_ms"]),int(w["window_end_exclusive_ms"])
        selected=[flows.get((a,t)) for t in range(start,end,H)];known=sum(x is not None for x in selected);ok=known==24
        after_signal=sum(t+H>int(w["signal_ms"]) for t in range(start,end,H))
        r=dict(w,event_id=eid,flow_status="VERIFIED" if ok else "UNKNOWN",expected_bars=24,verified_bars=known,
               coverage_pct=known/24*100,post_signal_bars=after_signal,window_anchor="fill_ms",
               observation_origin="retrospective_backfill",historical_received_at="UNKNOWN")
        for field in ("volume_base","taker_buy_base","taker_sell_base","delta_base","volume_quote","taker_buy_quote","taker_sell_quote","delta_quote"):
            r["pre_entry_24h_"+field]=str(sum((D(x[field]) for x in selected),D(0))) if ok else None
        events.append(r)
        for t,x in zip(range(start,end,H),selected):
            links.append(dict(event_id=eid,asset=a,signal_ms=w["signal_ms"],fill_ms=w["fill_ms"],open_ms=t,
                close_exclusive_ms=t+H,known_after_signal=t+H>int(w["signal_ms"]),flow_status="VERIFIED" if x else "UNKNOWN",
                flow_row_sha256=x["flow_row_sha256"] if x else None))
    per=[]
    for a in sorted(ASSETS):
        local=[r for r in events if r["asset"]==a];required=sum(len(ts) for (asset,m),ts in keys.items() if asset==a)
        got=sum(key[0]==a for key in flows);done=sum(r["flow_status"]=="VERIFIED" for r in local)
        per.append(dict(asset=a,events=len(local),verified_events=done,unknown_events=len(local)-done,
            event_coverage_pct=done/len(local)*100,required_unique_bars=required,verified_unique_bars=got,
            bar_coverage_pct=got/required*100))
    write_csv(out/"flow_bars.csv",bars_out);write_csv(out/"event_volume_windows.csv",events)
    write_csv(out/"event_bar_lineage.csv",links)
    write_csv(out/"missing_required_bars.csv",missing,["asset","open_ms","open_utc","reason","monthly_url"])
    write_csv(out/"coverage_by_asset.csv",per)
    write_csv(out/"unknown_events.csv",[r for r in events if r["flow_status"]!="VERIFIED"],list(events[0]))
    return events,per,missing,links

def reconcile_outputs(out,windows,keys,transport):
    """Real-data acceptance of delivered arithmetic, source SHA and all event-to-bar links."""
    records=read_csv((out/"flow_bars.csv").read_bytes());known={(r["asset"],int(r["open_ms"])):r for r in records if r["status"]=="VERIFIED"}
    if len(records)!=28961 or len({(r["asset"],r["open_ms"]) for r in records})!=len(records):raise ValueError("Output missing/duplicate requested key")
    for r in known.values():
        total,buy,sell,delta=map(D,(r["volume_base"],r["taker_buy_base"],r["taker_sell_base"],r["delta_base"]))
        if buy+sell!=total or buy-sell!=delta:raise ValueError("Delivered volume conservation mismatch")
        q,b,s,d=map(D,(r["volume_quote"],r["taker_buy_quote"],r["taker_sell_quote"],r["delta_quote"]))
        if b+s!=q or b-s!=d:raise ValueError("Delivered quote volume conservation mismatch")
    events=read_csv((out/"event_volume_windows.csv").read_bytes())
    if len(events)!=1230 or {r["event_id"] for r in events}!={event_id(w) for w in windows}:raise ValueError("Changed event identities")
    for w in events:
        need=[known.get((w["asset"],t)) for t in range(int(w["window_start_ms"]),int(w["window_end_exclusive_ms"]),H)]
        complete=all(x is not None for x in need)
        if (w["flow_status"]=="VERIFIED")!=complete:raise ValueError("Wrong event coverage")
        if complete:
            for field in ("taker_buy_base","taker_sell_base","delta_base","taker_buy_quote","taker_sell_quote","delta_quote"):
                if D(w["pre_entry_24h_"+field])!=sum((D(r[field]) for r in need),D(0)):raise ValueError("Wrong delivered 24H sums")
    sources=json.loads((out/"acquisition_log.json").read_bytes());count=0
    for s in sources:
        if s["status"]!="VERIFIED":continue
        raw=(out/s["zip_path"]).read_bytes();checksum=(out/s["checksum_path"]).read_bytes()
        if sha(checksum)!=s["checksum_sha256"] or transport.module.verify(raw,checksum,s["url"].rsplit("/",1)[1])!=s["zip_sha256"]:
            raise ValueError("Delivered official source/checksum changed")
        count+=1
    result=dict(status="PASS",requested_bar_rows=len(records),verified_bar_rows=len(known),event_rows=len(events),
                official_archives_reverified=count,conservation_verified=True,event_aggregates_reconciled=True,
                new_trades=0,new_strategy_runs=0)
    write_json(out/"real_data_acceptance.json",result);return result

def run_tests(out):
    import unittest
    stream=io.StringIO()
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromName("research.stop_loss_root_05_data.test_data"))
    (out/"tests.log").write_text(stream.getvalue());print(stream.getvalue(),flush=True)
    report=dict(tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),
                success=result.wasSuccessful(),synthetic_safety_only=True,legacy_94_rerun=False)
    write_json(out/"tests.json",report)
    if not result.wasSuccessful():raise ValueError("Data safety tests failed")
    return report

def report(out,result,per):
    table="\n".join(f'|{r["asset"]}|{r["verified_events"]}/{r["events"]}|{r["verified_unique_bars"]}/{r["required_unique_bars"]}|{r["event_coverage_pct"]:.2f}%|' for r in per)
    text=f"""# STOP-LOSS-ROOT-05-DATA｜資料交付
**{result['status']}**。本輪只補充資料與驗收覆蓋率，不計算交易績效、不更動策略／停損／事件、不尋優。
Run：{result['run_id']}；Commit：{result['commit']}；實際擷取UTC：{result['collection_started_at']}～{result['collection_finished_at']}。

## 實際覆蓋率
|幣種|完整事件窗|已核驗去重棒|事件覆蓋率|
|---|---:|---:|---:|
{table}

合計：**{result['verified_events']}/1230事件（{result['event_coverage_pct']:.4f}%）**；
**{result['verified_unique_bars']}/28961去重棒（{result['bar_coverage_pct']:.4f}%）**，
29520事件-棒需求。缺失{result['missing_required_bars']}鍵；UNKNOWN事件{1230-result['verified_events']}。
原513月檔已核驗{result['monthly_archives_verified']}；官方日檔備援已核驗{result['daily_fallback_verified']}。
HTTP狀態與錯誤完整保存於http_responses.json；原月檔404不刪除，日檔僅補同Binance Spot所需日期且各有官方CHECKSUM。

## 來源、對帳與雜湊
原交接ZIP SHA256：{PINS['input_zip_sha256']}，29351 bytes，6個原始member逐檔hash核對。
兩份清單與原8幣audit未改寫；核對1230原事件身份、28961唯一鍵、513月檔計數與官方URL。
沿用PR31資料層及歷史核驗來源，原24CSV逐檔SHA／bytes與lock核對，再對照ROOT05原8份CSV hash與列數；
原1H共{result['original_1h_rows']}列，隔離／原始缺棒保留，沒有插補或重訓／重建交易。
原種子SHA256：{PINS['seed_sha256']}。原P1參考封存之核驗沿用PR31 Run47086451835／Artifact15709422318。
原OHLCV對帳涵蓋每個取得的月／日檔原列；全列比對統計：{json.dumps(result['ohlcv_comparison_counts'],ensure_ascii=False)}。
全部差異與原始HTTP、ZIP、CHECKSUM保留，非需求範圍異常也沒有刪除。
源文件可能經交易所修正，任何需求鍵不一致則其事件窗UNKNOWN，不靜默修復。

## 真實主動成交量
taker_buy_base／quote直接來自官方Spot 1H kline欄位；
taker_sell=total-taker_buy，delta=taker_buy-taker_sell。
賣方量是由交易所真實總量與主動買入量的分割相減，非另一條獨立賣方feed，亦非以K線漲跌推估。
保留base與USDT quote原生單位，不把不同幣的base volume相加；本次沒有建立價格方向代理CVD。
2025-01以前按毫秒、之後按微秒；先驗原始1H open／inclusive close完整邊界，再正規化UTC毫秒，禁止截斷錯誤時間。
逐檔ZIP／CHECKSUM／CSV SHA及原列號在acquisition_log.json與flow_bars.csv，每事件原24棒追溯見event_bar_lineage.csv。
完整窗才填入24H合計，不完整者為空值而非0。

## 驗收與限制
專項安全測試{result['tests']['tests']}，失敗{result['tests']['failures']}、錯誤{result['tests']['errors']}；
合成測試不是市場證據，沒有重跑舊94項。交付真實數值另經real_data_acceptance.json逐列守恆／事件合計／官方來源SHA重核。
所有擷取標retrospective_backfill，received_at為此次真實收件時間；歷史發布／當時接收時間UNKNOWN，非前瞻登錄。
窗口依原清單以fill_ms為終點：{result['events_with_post_signal_bars']}個事件含signal_ms之後已收盤棒。
這些資料只可按其實際收盤時點使用，不能回填到原訊號形成時作事前判斷；本次不產生任何策略結論。
失敗及缺項見unknown_events.csv、missing_required_bars.csv、official_row_issues.csv與original_source_quarantine.csv。
本階段未重新驗證ROOT04/05策略績效，原包precheck.py保留但未執行；不將既有前檢敘述當成本輪交易重播。
原始研究資料、Genesis、main與既有策略不改；無交易帳戶、私鑰、付費服務、排程或自動合併。

## 交付
完整ZIP含原交接包、清單、原始種子與lock、取得的官方原始ZIP／CHECKSUM／HTTP錯誤、
逐棒成交量、1230事件窗、追溯、差異、來源／方法SHA、程式及測試。
SHA256SUMS.json覆蓋所有封存檔；完整ZIP另有獨立SHA及封裝重核。
Artifact保留90日，請另存完整ZIP與SHA以作長期保存。本輪完成後停在資料驗收點。
"""
    (out/"REPORT_ZH_TW.md").write_text(text,encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as s:s.write(text)

def package(work,delivery):
    delivery.mkdir(parents=True,exist_ok=True)
    manifest={str(p.relative_to(work)):sha(p.read_bytes()) for p in sorted(work.rglob("*")) if p.is_file() and p.name!="SHA256SUMS.json"}
    write_json(work/"SHA256SUMS.json",manifest)
    bundle=delivery/"STOP-LOSS-ROOT-05-DATA_complete.zip"
    with zipfile.ZipFile(bundle,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in sorted(work.rglob("*")):
            if p.is_file():z.write(p,p.relative_to(work))
    with zipfile.ZipFile(bundle) as z:
        if set(z.namelist())!=set(manifest)|{"SHA256SUMS.json"} or any(sha(z.read(n))!=h for n,h in manifest.items()):
            raise ValueError("Final bundle hash/contents mismatch")
    h=sha(bundle.read_bytes());(delivery/(bundle.name+".sha256")).write_text(h+"  "+bundle.name+"\n")
    for name in ("REPORT_ZH_TW.md","result.json","tests.json","tests.log","real_data_acceptance.json","coverage_by_asset.csv",
                 "missing_required_bars.csv","unknown_events.csv","failure.json","SHA256SUMS.json"):
        if (work/name).exists():shutil.copyfile(work/name,delivery/name)
    write_json(delivery/"bundle_integrity.json",dict(status="PASS",files_verified=len(manifest),zip_bytes=bundle.stat().st_size,zip_sha256=h))
    print("COMPLETE_BUNDLE",json.dumps(dict(bytes=bundle.stat().st_size,sha256=h,files_verified=len(manifest))),flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument("--archive",type=Path,required=True);p.add_argument("--legacy",type=Path,required=True)
    p.add_argument("--engine",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();work=a.out/"work";delivery=a.out/"delivery";work.mkdir(parents=True,exist_ok=False)
    started=utc();status=None
    try:
        tests=run_tests(work)
        files,windows,manifest,source_audit,keys=input_plan()
        (work/"inputs").mkdir()
        for name,b in files.items():
            target=work/"inputs"/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(b)
        shutil.copyfile(ROOT/"inputs/STOP-LOSS-ROOT-05-PRECHECK.zip",work/"inputs/STOP-LOSS-ROOT-05-PRECHECK.zip")
        original,quality=original_data(a.archive,a.legacy,source_audit,work)
        for w in windows:
            for t in range(int(w["window_start_ms"]),int(w["window_end_exclusive_ms"]),H):
                old=original[w["asset"]].get(t)
                if old is None or not old[5] or old[2]!=t+H-1 or old[3]!=t+H-1 or old[4].lower()!="true":
                    raise ValueError("Required original OHLCV is invalid/missing; stop before fetching")
        code={p.name:sha(p.read_bytes()) for p in ROOT.glob("*.py")}
        freeze=dict(pins=PINS,code_sha256=code,method_sha256=sha((ROOT/"pins.json").read_bytes()),
                    frozen_in_commit=os.environ.get("GITHUB_SHA"),frozen_before_api_at=utc(),source_gate="PASS",
                    synthetic_tests_only=tests,real_market_strategy_runs=0)
        write_json(work/"pre_fetch_gate.json",freeze)
        print("PRE_FETCH_GATE",json.dumps(freeze),flush=True)
        transport=Transport(a.engine,work)
        now_ms=int(datetime.now(timezone.utc).timestamp()*1000)
        flows,sources,issues,comparisons=collect_sources(manifest,keys,original,transport,work,now_ms)
        events,per,missing,links=coverage(windows,keys,flows,issues,sources,work)
        real=reconcile_outputs(work,windows,keys,transport)
        done=sum(r["flow_status"]=="VERIFIED" for r in events);verified=len(flows)
        status="PASS" if done==1230 and verified==28961 else "BLOCKED" if transport.halted.is_set() or any(r["status"] in ("HTTP_ERROR","SOURCE_HALTED","UNKNOWN") for r in sources) else "FAIL"
        result=dict(status=status,run_id=os.environ.get("GITHUB_RUN_ID"),commit=os.environ.get("GITHUB_SHA"),tests=tests,
            collection_started_at=started,collection_finished_at=utc(),input_zip_sha256=PINS["input_zip_sha256"],
            method_sha256=sha((ROOT/"pins.json").read_bytes()),source_gate="PASS",original_1h_rows=sum(r["raw_rows"] for r in quality),
            verified_events=done,event_coverage_pct=done/1230*100,verified_unique_bars=verified,bar_coverage_pct=verified/28961*100,
            event_bar_requirements=len(links),missing_required_bars=len(missing),
            monthly_archives_verified=sum(r["status"]=="VERIFIED" and r.get("frequency","monthly")=="monthly" for r in sources),
            daily_fallback_verified=sum(r["status"]=="VERIFIED" and r.get("frequency")=="daily" for r in sources),
            source_statuses=dict(Counter(r["status"] for r in sources)),http_statuses=dict(Counter(str(r.get("http_status")) for r in transport.http)),
            ohlcv_comparison_counts=dict(Counter(r["status"] for r in comparisons)),
            events_with_post_signal_bars=sum(r["post_signal_bars"]>0 for r in events),real_data_acceptance=real,
            source_halted=transport.halted.is_set(),data_mode="retrospective_backfill",historical_publication_available_at="UNKNOWN",
            strategy_runs=0,stop_changes=0,parameter_searches=0,main_modified=False,auto_merge=False)
        write_json(work/"result.json",result);report(work,result,per)
        source=work/"source";source.mkdir()
        shutil.copytree(ROOT,source/"research/stop_loss_root_05_data",ignore=shutil.ignore_patterns("__pycache__","inputs"))
        for name in ("__init__.py","data.py","audit.py"):
            dest=source/"research_core"/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT.parents[1]/"research_core"/name,dest)
        shutil.copyfile(a.engine/"research/market_force_05/smoke.py",source/"reused_vision_smoke.py")
        write_json(source/"reused_code_sha256.json",dict(core_commit=PINS["core_commit"],engine_commit=PINS["engine_commit"],
            core={n:sha((ROOT.parents[1]/"research_core"/n).read_bytes()) for n in ("data.py","audit.py")},
            vision_smoke_sha256=sha((a.engine/"research/market_force_05/smoke.py").read_bytes())))
        print("DATA_ACCEPTANCE",json.dumps(result,ensure_ascii=False),flush=True)
        print("ASSET_COVERAGE",json.dumps(per,ensure_ascii=False),flush=True)
    except Exception as e:
        write_json(work/"failure.json",dict(status="FAIL",error=repr(e),traceback=traceback.format_exc(),strategy_runs=0))
        raise
    finally:package(work,delivery)
    if status!="PASS":raise SystemExit(1)

if __name__=="__main__":main()
