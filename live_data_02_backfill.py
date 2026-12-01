"""Read-only frozen-source audit and separately labeled retrospective backfill."""
from __future__ import annotations
import argparse, csv, os, shutil, tempfile
from collections import deque
from decimal import Decimal
from pathlib import Path
import prospective_daily_archive as archive
import prospective_validation as gate
from live_data_02_market import Client, BINANCE, STEP, analyse, binance_fetch, csv_save, finish, save, sha, utc

ARCHIVE_COMMIT="0f424ae4011d433675ac4a0d8a871f938d15e12b"
SEED_SHA="61da24e22287d91e506ef373f2ecb008ff5e168632a99c639fbd96846abb2f2a"
GENESIS_FILE_SHA="c5e80e0ecbeb098c7d8908c7efa0e2ecc6392d0b353dca692a6fbaa9a734bfcd"
KNOWN_START=gate.parse_utc("2026-11-17T00:00:00+00:00")
KNOWN_END=gate.parse_utc("2026-12-01T00:00:00+00:00")

def source_inventory(ad):
    return {str(p.relative_to(ad)):sha(p.read_bytes()) for p in sorted(ad.rglob("*")) if p.is_file()}

def backfill(ad,out):
    client=Client(out)
    manifest={"study":"LIVE-DATA-02-A","run_id":os.environ["GITHUB_RUN_ID"],"commit":os.environ["GITHUB_SHA"],
              "archive_commit":ARCHIVE_COMMIT,"source_verification":"BLOCKED","datasets":[],
              "provenance":"retrospective_backfill","prospective_observation_claim":False,
              "original_archive_written":False,"main_deployed":False}
    before=source_inventory(ad)
    try:
        lock=gate.lock_check(Path("PROSPECTIVE_LOCK_V1.json"),Path("."))
        assert sha((ad/archive.SEED_NAME).read_bytes())==SEED_SHA,"Original ZIP SHA mismatch"
        assert sha((ad/archive.GENESIS_NAME).read_bytes())==GENESIS_FILE_SHA,"Original Genesis file SHA mismatch"
        archive._archive_header(ad,lock)
        genesis=gate.read_json(ad/archive.GENESIS_NAME);gate.verify_record(genesis,lock)
        assert genesis["record_sha256"]==archive.GENESIS_RECORD_SHA256
        assert gate.read_json(ad/archive.LAST_NAME)==genesis,"Source head differs from verified Genesis-only archive"
        with tempfile.TemporaryDirectory(prefix="live-data-02-a-readonly-") as td:
            restored=Path(td)
            reconstruction=archive.reconstruct(ad,restored,lock)
            assert reconstruction["archived_days"]==0
            audits=[];tails={}
            for name,meta in sorted(lock["frozen_data_prefixes"].items()):
                path=restored/name;tail=deque(maxlen=2);count=0
                with path.open(encoding="utf-8-sig",newline="") as fh:
                    for row in csv.DictReader(fh):tail.append(row);count+=1
                assert count==meta["frozen_bars"],name+": original row count mismatch"
                assert int(tail[-1]["open_time"])+STEP[meta["interval"]]==meta["frozen_last_close_exclusive_ms"],name+": cutoff mismatch"
                digest=sha(path.read_bytes())
                assert digest==meta["sha256"] and path.stat().st_size==meta["bytes"]
                audits.append({"file":name,"status":"PASS","actual_sha256":digest,"expected_sha256":meta["sha256"],
                               "actual_bytes":path.stat().st_size,"expected_bytes":meta["bytes"],"rows":count,
                               "last_close_exclusive_utc":utc(meta["frozen_last_close_exclusive_ms"])})
                tails[name]=list(tail)
        assert source_inventory(ad)==before,"Original archive mutated during verification"
        manifest.update(source_verification="PASS",frozen_files=audits,frozen_files_passed=len(audits),
                        seed_sha256=SEED_SHA,genesis_file_sha256=GENESIS_FILE_SHA,
                        genesis_record_sha256=genesis["record_sha256"],genesis_asof_utc=genesis["asof_utc"],
                        protocol_sha256=gate.LOCK_SHA256,genesis_only_reconstruction="PASS",
                        archive_inventory_before=before)
        save(out/"frozen_source_audit.json",manifest.copy())
        for name in (archive.GENESIS_NAME,archive.LAST_NAME,"archive_contract.json"):
            (out/"original_metadata").mkdir(exist_ok=True)
            shutil.copyfile(ad/name,out/"original_metadata"/name)
        shutil.copyfile("PROSPECTIVE_LOCK_V1.json",out/"original_metadata"/"PROSPECTIVE_LOCK_V1.json")
    except Exception as exc:
        manifest["blocked_reason"]=type(exc).__name__+": "+str(exc)
        manifest["source_unchanged"]=source_inventory(ad)==before
        finish(client,manifest)
        raise SystemExit("BLOCKED: original source or frozen protocol verification failed")
    clock=client.clock(BINANCE)
    manifest["binance_clock"]=clock
    if clock["status"]!="PASS":
        manifest["blocked_reason"]="Binance clock could not be verified"
        finish(client,manifest);raise SystemExit("BLOCKED: source clock")
    snapshot=clock["cutoff_ms"];manifest["snapshot_utc"]=utc(snapshot)
    datasets=[];reconciliation=[];overlaps=[]
    for name,meta in sorted(lock["frozen_data_prefixes"].items()):
        symbol=meta["symbol"];interval=meta["interval"];step=STEP[interval]
        start=int(meta["frozen_last_close_exclusive_ms"]);cutoff=snapshot//step*step
        cursor=start-2*step;packed=[];fetch_errors=[]
        for page in range(20):
            if cursor>=cutoff:break
            rr,err=binance_fetch(client,symbol,interval,cutoff,start=cursor,label="backfill_"+str(page))
            if err:fetch_errors.append(err);break
            if not rr:break
            packed.extend(rr)
            next_cursor=max(int(r[0]) for r,m in rr)+step
            if next_cursor<=cursor:
                fetch_errors.append({"error":"Pagination did not advance"});break
            cursor=next_cursor
        else:fetch_errors.append({"error":"Bounded pagination limit reached"})
        raw_map={int(r[0]):r for r,m in packed}
        checks=[]
        for old in tails[name]:
            op=int(old["open_time"]);r=raw_map.get(op);differences=[]
            if r is None:differences.append("missing_overlap")
            else:
                for key,i in (("open",1),("high",2),("low",3),("close",4),("volume",5)):
                    if Decimal(old[key])!=Decimal(str(r[i])):differences.append(key)
                if int(old["close_time"])!=int(r[6]):differences.append("close_time")
            checks.append({"open_time_utc":utc(op),"status":"FAIL" if differences else "PASS","differences":differences,
                           "original":old,"recaptured":r})
        overlap={"file":name,"status":"PASS" if all(x["status"]=="PASS" for x in checks) else "FAIL","checks":checks}
        overlaps.append(overlap)
        rr=[(r,m) for r,m in packed if int(r[0])>=start]
        info,rows=analyse(client,rr,"binance",symbol,interval,cutoff,"retrospective_backfill",
                          expected_start=start,provenance="retrospective_backfill")
        if fetch_errors:info["fetch_errors"]=fetch_errors;info["status"]="FAIL";info["flags"].append("fetch_error")
        info["overlap_status"]=overlap["status"]
        datasets.append(info)
        spans=[("before_known_gap",start,min(KNOWN_START,cutoff)),
               ("confirmed_3472_window",max(start,KNOWN_START),min(cutoff,KNOWN_END)),
               ("after_known_gap",max(start,KNOWN_END),cutoff)]
        for label,lo,hi in spans:
            hi=max(lo,hi);expected=set(range(lo,hi,step))
            actual={r["open_time"] for r in rows if lo<=r["open_time"]<hi}
            reconciliation.append({"file":name,"symbol":symbol,"interval":interval,"segment":label,
                                   "start_inclusive_utc":utc(lo),"end_exclusive_utc":utc(hi),
                                   "expected":len(expected),"actual":len(actual),"missing":len(expected-actual),
                                   "status":"PASS" if expected==actual else "FAIL"})
        save(out/info["csv_file"].replace(".csv",".quality.json"),info)
        print("BACKFILL",name,len(rows),info["status"],"overlap",overlap["status"],flush=True)
    after=source_inventory(ad);assert after==before,"Original archive changed during read-only backfill"
    known=[r for r in reconciliation if r["segment"]=="confirmed_3472_window"]
    total_expected=sum(x["expected"] for x in known);total_actual=sum(x["actual"] for x in known)
    failed=[{"symbol":d["symbol"],"interval":d["interval"],"flags":d["flags"]} for d in datasets if d["status"]!="PASS"]
    if total_expected!=3472 or total_actual!=3472:failed.append({"error":"Known 3472-candle reconciliation failed"})
    overlap_failed=[r["file"] for r in overlaps if r["status"]!="PASS"]
    if overlap_failed:failed.append({"error":"Frozen/source overlap disagreement","files":overlap_failed})
    manifest.update(datasets=datasets,primary_files=len(datasets),primary_candles=sum(d["candles"] for d in datasets),
                    pass_files=sum(d["status"]=="PASS" for d in datasets),failed_items=failed,
                    reconciliation=reconciliation,known_expected=total_expected,known_actual=total_actual,
                    before_gap_actual=sum(x["actual"] for x in reconciliation if x["segment"]=="before_known_gap"),
                    after_gap_actual=sum(x["actual"] for x in reconciliation if x["segment"]=="after_known_gap"),
                    overlap_files_passed=sum(x["status"]=="PASS" for x in overlaps),overlap_failed=overlap_failed,
                    source_unchanged=True,archive_inventory_after=after,
                    note="Backfill observation times are actual API receipt times. No historic daily checkpoint or forward observation was created.")
    csv_save(out/"gap_reconciliation.csv",reconciliation,list(reconciliation[0]))
    save(out/"frozen_overlap_checks.json",overlaps)
    finish(client,manifest)
    if failed:raise SystemExit("Backfill audit has unresolved items; inspect manifest")

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--archive",type=Path,required=True)
    ap.add_argument("--out",type=Path,default=Path("live-data-02-A"))
    args=ap.parse_args();backfill(args.archive,args.out)
