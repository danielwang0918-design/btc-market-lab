"""Read-only integrity/coverage audit. No strategy run or market performance computation."""
import csv,io,json,os,subprocess,zipfile
from collections import Counter,defaultdict
from decimal import Decimal,InvalidOperation
from pathlib import Path
from datetime import datetime,timezone
from .data import *
REPO="danielwang0918-design/btc-market-lab"
REFERENCE=(43974884735,14280058200,233297830,"6f7120ca7c3866a2126afab4745cb8440f7562a45dc96ffb142a8fdd030e2380")
LATEST=(47065254531,15699142175,6318567,"c85d66327a732944a1c0b3991809b44ab2a323db48cc620260f54cf8fea2dcf8")
SEED_SHA="61da24e22287d91e506ef373f2ecb008ff5e168632a99c639fbd96846abb2f2a"
LOCK_SHA="42c0d049a8f277934b2908767869e1c6830009c47f346463140c9abac7549dbf"
GENESIS_SHA="f96c42b9e1d3dc1224cdf01d0f05ec54be90a4e6cc60e9d535770be9321249f0"

def write_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")

def write_csv(path,rows,fields=None):
    path.parent.mkdir(parents=True,exist_ok=True)
    fields=fields or list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w",newline="",encoding="utf-8") as s:
        w=csv.DictWriter(s,fieldnames=fields,lineterminator="\n");w.writeheader();w.writerows(rows)

def download(spec,destination):
    run,aid,size,expected=spec
    with destination.open("wb") as out:
        subprocess.run(["gh","api",f"repos/{REPO}/actions/artifacts/{aid}/zip"],stdout=out,check=True,timeout=240)
    raw=destination.read_bytes()
    if len(raw)!=size or sha(raw)!=expected:raise ValueError("Pinned artifact bytes/SHA mismatch")
    return raw

def check_zip(z):
    if len(set(z.namelist()))!=len(z.namelist()) or z.testzip() is not None:raise ValueError("Duplicate ZIP entries or CRC failure")
    if len(z.infolist())>10000 or sum(i.file_size for i in z.infolist())>2_000_000_000:raise ValueError("Unbounded ZIP")

def locate_originals(raw,lock):
    found={};seen=set()
    def scan(payload,chain,depth):
        if depth>8:raise ValueError("Excessive nested archive depth")
        h=sha(payload)
        if h in seen:return
        seen.add(h)
        with zipfile.ZipFile(io.BytesIO(payload)) as z:
            check_zip(z)
            for name in z.namelist():
                base=Path(name).name
                if base in lock["frozen_data_prefixes"] and base not in found:
                    content=z.read(name);meta=lock["frozen_data_prefixes"][base]
                    if sha(content)==meta["sha256"] and len(content)==meta["bytes"]:
                        found[base]=dict(path="!/".join(chain+[name]),sha256=sha(content),bytes=len(content))
            if len(found)==24:return
            for name in z.namelist():
                if name.endswith(".zip"):
                    scan(z.read(name),chain+[name],depth+1)
                    if len(found)==24:return
    scan(raw,[str(REFERENCE[1])+".zip"],0)
    if len(found)!=24:raise ValueError("Original reference archive does not contain all pinned CSVs")
    return found

def clean_source(payload,meta,file_name):
    import market_structure as legacy
    rows=list(csv.DictReader(io.StringIO(payload.decode("utf-8-sig"))))
    required={"symbol","interval","open_time","close_time","is_closed","source","open","high","low","close","volume"}
    if len(rows)!=meta["frozen_bars"] or not rows or not required<=rows[0].keys():raise ValueError("Frozen count/schema mismatch")
    integrity=legacy.inspect_candle_integrity(rows,meta["interval"],meta["frozen_last_close_exclusive_ms"])
    if any(e["kind"] in ("duplicate_open_time","out_of_order_open_time","invalid_timestamp") for e in integrity["errors"]):
        raise ValueError("Ambiguous original row identity")
    timestamp_issues=defaultdict(list)
    for e in integrity["errors"]:timestamp_issues[e["row_index"]].append(e["kind"])
    clean=[];bad=[]
    for i,r in enumerate(rows):
        reasons=list(timestamp_issues[i])
        if r["symbol"]!=meta["symbol"] or r["interval"]!=meta["interval"] or r["source"]!="Binance Spot REST API":raise ValueError("Source identity mismatch")
        if r["is_closed"]!="true":reasons.append("UNCLOSED")
        try:
            t=int(r["open_time"]);end=int(r["close_time"])+1
            if end>meta["frozen_last_close_exclusive_ms"]:reasons.append("FUTURE_OF_FROZEN_CUTOFF")
            values=[Decimal(r[k]) for k in ("open","high","low","close","volume")]
            o,h,l,c,v=values
            if not all(x.is_finite() for x in values):reasons.append("NONFINITE")
            elif not (0<l<=min(o,c)<=max(o,c)<=h and v>=0):reasons.append("OHLCV")
            elif v==0:reasons.append("ZERO_VOLUME")
        except (ValueError,InvalidOperation):reasons.append("PARSE")
        if reasons:bad.append(dict(file=file_name,csv_row=i+2,open_time=r["open_time"],reasons="|".join(reasons),raw_row_json=canonical(r).decode()))
        else:
            clean.append((i+2,r))
    return clean,bad,dict(file=file_name,symbol=meta["symbol"],timeframe=frame(meta["interval"]),sha256=sha(payload),bytes=len(payload),
        raw_rows=len(rows),valid_rows=len(clean),quarantined_rows=len(bad),raw_missing_bars=integrity["missing_candle_count"],
        first_open_ms=int(rows[0]["open_time"]),last_close_exclusive_ms=int(rows[-1]["close_time"])+1,
        header_json=canonical(list(rows[0])).decode(),taker_fields_present=any("taker" in k.lower() for k in rows[0]))

def compact_row(b):
    row=b.row();grouped={}
    for name,h,index in b.source_refs:grouped.setdefault((name,h),[]).append(index)
    row["source_refs_json"]=canonical([dict(file=n,sha256=h,csv_rows=indices) for (n,h),indices in grouped.items()]).decode()
    return row

def historical_layer(archive,legacy,out,reference_raw,now):
    lock_raw=(legacy/"PROSPECTIVE_LOCK_V1.json").read_bytes()
    if sha(lock_raw)!=LOCK_SHA:raise ValueError("Frozen lock changed")
    lock=json.loads(lock_raw)
    if set(lock["symbols"])!=set(SYMBOLS) or len(lock["frozen_data_prefixes"])!=24:raise ValueError("Unexpected frozen universe")
    seed=(archive/"forward_archive/frozen_history_v1.zip").read_bytes()
    genesis=(archive/"forward_archive/genesis.json").read_bytes()
    from prospective_validation import verify_record,git_blob_sha
    if sha(seed)!=SEED_SHA:raise ValueError("Seed changed")
    g=json.loads(genesis);verify_record(g,lock)
    if g["record_sha256"]!=GENESIS_SHA or git_blob_sha(archive/"forward_archive/genesis.json")!="ddccdf3088e389c14e164058621dd4d729ec76d0":
        raise ValueError("Genesis record or original file changed")
    for name,meta in lock["frozen_data_prefixes"].items():
        if g["files"][name]["full_sha256"]!=meta["sha256"] or g["files"][name]["full_bytes"]!=meta["bytes"]:
            raise ValueError("Genesis differs from frozen lock")
    nested=locate_originals(reference_raw,lock);write_json(out/"reference_archive_csv_lineage.json",nested)
    source=[];quarantine=[];coverage=[];bucket_issues=[]
    with zipfile.ZipFile(io.BytesIO(seed)) as z:
        check_zip(z)
        for name,meta in lock["frozen_data_prefixes"].items():
            payload=z.read(name)
            if sha(payload)!=meta["sha256"] or len(payload)!=meta["bytes"]:raise ValueError("Original CSV changed")
            clean,bad,quality=clean_source(payload,meta,name);source.append(quality);quarantine.extend(bad)
            if meta["interval"]!="1h":continue
            bars1=[]
            for index,r in clean:
                t=int(r["open_time"]);end=int(r["close_time"])+1
                bars1.append(Bar(meta["symbol"],"1H",t,end,*[Decimal(r[k]) for k in ("open","high","low","close","volume")],
                                 end,((name,meta["sha256"],index),)))
            for tf in FRAMES:
                result,issues=aggregate(bars1,tf,meta["frozen_last_close_exclusive_ms"]);bucket_issues.extend(issues)
                path=out/"data"/(meta["symbol"]+"_"+tf+".csv")
                fields=list(compact_row(result[0])) if result else ["symbol","timeframe","open_ms","end_ms","o","h","l","c","v","source_refs_json"]
                write_csv(path,(compact_row(b) for b in result),fields)
                a=bars1[0].open_ms;b=meta["frozen_last_close_exclusive_ms"];start,end=bounds(a,tf)
                if start<a:start=end
                possible=0
                while start<b:
                    _,end=bounds(start,tf)
                    if end<=b:possible+=1
                    start=end
                coverage.append(dict(symbol=meta["symbol"],timeframe=tf,bars=len(result),complete_buckets_possible=possible,
                    coverage_pct=100*len(result)/possible if possible else None,excluded_buckets=len(issues),
                    first_open_utc=iso(result[0].open_ms) if result else None,last_close_exclusive_utc=iso(result[-1].end_ms) if result else None,
                    frozen_cutoff_utc=iso(b),age_hours_at_audit=(now-result[-1].end_ms)/H if result else None,
                    source_csv=name,source_sha256=meta["sha256"],csv_sha256=sha(path.read_bytes()),
                    availability_basis="historical_close_proxy; receipt timestamps unknown"))
                print("DATA_LAYER",meta["symbol"],tf,len(result),len(issues),flush=True)
    write_csv(out/"original_24_csv_audit.csv",source);write_csv(out/"quarantined_raw_rows.csv",quarantine,
        ["file","csv_row","open_time","reasons","raw_row_json"])
    write_csv(out/"derived_64_series_coverage.csv",coverage)
    write_csv(out/"excluded_aggregate_buckets.csv",bucket_issues,
        ["symbol","timeframe","open_ms","end_ms","reason","expected_hours","observed_hours","missing_hours"])
    result=dict(status="PASS",original_reference_run=REFERENCE[0],original_reference_artifact=REFERENCE[1],
        original_reference_bytes=len(reference_raw),original_reference_sha256=sha(reference_raw),nested_original_csvs_verified=len(nested),
        seed_sha256=sha(seed),genesis_file_sha256=sha(genesis),genesis_record_sha256=g["record_sha256"],lock_sha256=sha(lock_raw),source_files_verified=len(source),
        original_raw_rows=sum(r["raw_rows"] for r in source),raw_1h_rows=sum(r["raw_rows"] for r in source if r["timeframe"]=="1H"),
        quarantine_rows=len(quarantine),derived_series=len(coverage),derived_bars=sum(r["bars"] for r in coverage),
        independently_countable_market_samples=None,real_strategy_runs=0,real_market_performance_computed=False,
        native_4h_1d="Verified/read-only; derived research series always from original 1H. No silent splicing.",
        missing_data_means="UNKNOWN evidence availability; never a failed strategy hypothesis",current_market_ready=False)
    write_json(out/"data_audit.json",result)
    return result,coverage

def orderflow_audit(latest_raw,out):
    """Inspect already collected official archives. No new exchange calls or inferred CVD."""
    from research.ai_adaptive_01a.audit import SOURCES
    observations=[];receipts=[];artifact_rows=[]
    def scan(payload,chain,depth=0):
        if depth>3:return
        with zipfile.ZipFile(io.BytesIO(payload)) as z:
            check_zip(z)
            for name in z.namelist():
                path="!/".join(chain+[name])
                if name.endswith(".zip"):scan(z.read(name),chain+[name],depth+1)
                elif name.endswith(".csv"):
                    content=z.read(name);records=list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))
                    if not records:continue
                    header=records[0] if not records[0][0].lstrip("-").isdigit() else None
                    body=records[1:] if header else records
                    if not body:continue
                    low=path.lower()
                    family="funding" if "funding" in low else "metrics" if "metrics" in low else "mark" if "mark" in low else "spot_klines" if "spot" in low else "futures_klines" if "kline" in low else "UNKNOWN"
                    observations.append(dict(path=path,family=family,rows=len(body),fields=len(body[0]),header=header,
                        first_raw_row=body[0],last_raw_row=body[-1],sha256=sha(content),historical_publication_time="UNKNOWN"))
                elif name.endswith(".json") and any(x in name.lower() for x in ("capture","acquisition","anchor","manifest")):
                    content=z.read(name)
                    receipts.append(dict(path=path,sha256=sha(content),value=json.loads(content)))
    with zipfile.ZipFile(io.BytesIO(latest_raw)) as z:
        for run,aid,h in SOURCES:
            name=f"prior_artifacts/{run}.zip";raw=z.read(name)
            if sha(raw)!=h:raise ValueError("Previously verified source artifact changed")
            artifact_rows.append(dict(run=run,artifact=aid,sha256=h,bytes=len(raw)));scan(raw,[name])
    counts=Counter();files=Counter()
    for r in observations:counts[r["family"]]+=r["rows"];files[r["family"]]+=1
    report=dict(status="AUDIT_ONLY",prior_artifacts=artifact_rows,files_by_family=dict(files),rows_by_family=dict(counts),
        fields=observations,receipts=receipts,
        limitations=["No new API calls: HTTP results are archived collection receipts, not current connectivity.",
            "Frozen 24 OHLCV CSV headers are checked separately. Candle direction volume is never taker flow.",
            "Official spot timestamps since 2025 may be microseconds; raw units preserved, no automatic millisecond join.",
            "Taker sell = total minus taker buy is a computed conservation value, not an independent seller feed.",
            "CVD would be computed from verified aggressor volumes with declared reset; not computed in this stage.",
            "OI/funding/mark raw historical rows do not establish historical publication/receipt availability.",
            "Historical liquidation coverage unverified: UNKNOWN. Spot/futures basis not computed or used.",
            "Native venue/product/units stay separate. No cross-exchange replacement of Binance model inputs."],
        formal_derivative_feature_layer="BLOCKED: historically available timestamp/units review incomplete",
        real_cvd_computed=False,new_derivative_features=False)
    write_json(out/"orderflow_derivatives_audit.json",report)
    return dict(status=report["status"],files_by_family=dict(files),rows_by_family=dict(counts),
                historical_availability="UNKNOWN",formal_feature_layer="BLOCKED")
