"""Verify existing immutable inputs before any prediction or future-return computation."""
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parent
H = 3600000
DAY = 24 * H
FRAMES = {"1h": H, "4h": 4 * H, "1d": DAY}
SOURCES = [
    (46693950643,15513315999,"29a51973fa86c060e5ce90c455f597b24a0561048419699ab276538de5fcbcc6"),
    (46775405766,15552918759,"9e0cab89295b1399f3447458b5bcf5c52ad086c210d17162280995933272df4d"),
    (46789859544,15561567093,"036930e409c53c87876902858ffb71c92227d1a2d7ebb20af30151805c5a50f3"),
    (46792661179,15562621789,"2eeae050ed9de415e3ec88320344b410a16de71c68c4ec55b268492f78813cd3"),
]
REPO = "danielwang0918-design/btc-market-lab"

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def write_json(path, value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")

def write_csv(path, rows, fields=None):
    fields = fields or list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w",newline="",encoding="utf-8") as out:
        writer=csv.DictWriter(out,fieldnames=fields,extrasaction="ignore",lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

def load_protocol():
    return json.loads((ROOT/"protocol.json").read_bytes())

def clean_rows(raw, frame, cutoff):
    """Do not repair raw rows; retain every quarantine reason and reset at resulting gaps."""
    step=FRAMES[frame]
    rows=list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    required={"symbol","interval","open_time","close_time","is_closed","source","open","high","low","close","volume"}
    if not rows or not required.issubset(rows[0]):
        raise ValueError("source schema incomplete")
    clean=[];issues=[];prior=None;seen=set();raw_missing=0
    for index,row in enumerate(rows):
        reasons=[]
        try:
            t=int(row["open_time"]);end=int(row["close_time"])
            if row["symbol"]!="BTCUSDT" or row["interval"]!=frame or row["source"]!="Binance Spot REST API":
                reasons.append("SOURCE_IDENTITY")
            if row["is_closed"]!="true":reasons.append("UNCLOSED")
            if t%step or end!=t+step-1 or t+step>cutoff:reasons.append("TIMESTAMP")
            if t in seen or prior is not None and t<=prior:reasons.append("DUPLICATE_OR_ORDER")
            if prior is not None and t>prior+step:raw_missing+=(t-prior)//step-1
            prior=t;seen.add(t)
            o,h,l,c,v=[Decimal(row[k]) for k in ("open","high","low","close","volume")]
            if not all(x.is_finite() for x in (o,h,l,c,v)):
                reasons.append("NONFINITE")
            elif not (l>0 and v>=0 and l<=min(o,c)<=max(o,c)<=h):
                reasons.append("OHLCV")
            elif v==0:reasons.append("ZERO_VOLUME")
        except (ValueError,InvalidOperation):
            reasons.append("PARSE")
        if reasons:
            issues.append(dict(frame=frame,row_index=index,open_time=row.get("open_time"),reasons="|".join(reasons)))
        else:clean.append(row)
    # Duplicates/order/source identity are structural failures, never silently choose one row.
    if any(any(code in i["reasons"] for code in ("DUPLICATE_OR_ORDER","SOURCE_IDENTITY","PARSE")) for i in issues):
        raise ValueError("structurally untrustworthy source")
    return clean,issues,dict(raw_rows=len(rows),clean_rows=len(clean),quarantined=len(issues),
                            raw_missing_bars=raw_missing,first_open_ms=int(rows[0]["open_time"]),
                            last_open_ms=int(rows[-1]["open_time"]))

def scan_evidence(out):
    """Only the specified immutable artifact bytes; no model fitting or account calls."""
    inventory=[];candidates=[]
    saved=out/"prior_artifacts";saved.mkdir()
    for run,aid,expected in SOURCES:
        data=subprocess.check_output(["gh","api",f"repos/{REPO}/actions/artifacts/{aid}/zip"])
        actual=sha(data)
        if actual!=expected:raise ValueError("prior artifact SHA mismatch")
        (saved/f"{run}.zip").write_bytes(data)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if len(z.infolist())>3000 or sum(i.file_size for i in z.infolist())>500_000_000:
                raise ValueError("unbounded prior artifact")
            if z.testzip() is not None:raise ValueError("prior artifact CRC mismatch")
            names=z.namelist()
            # Also inspect names inside ZIP members without extracting to the filesystem.
            for n in names:
                if re.search(r"foresight.?03|freeze|model|coeff|standardiz|inference|predict",n,re.I):
                    candidates.append(dict(run_id=run,path=n,sha256=sha(z.read(n))))
            selected={}
            for n in names:
                if n.endswith(("anchor.json","capture.json","acquisition_log.json")):
                    raw=z.read(n)
                    selected[n]=dict(sha256=sha(raw),value=json.loads(raw))
            inventory.append(dict(run_id=run,artifact_id=aid,sha256=actual,files=names,metadata=selected))
    write_json(out/"prior_evidence_inventory.json",inventory)
    state=dict(status="BLOCKED",expected_model_sha256="b2c38e1cd462c6d3168a31e250058671cc00530b792a53836c836b0e89b5e462",
               hash_anchor_is_not_model=True,candidates=candidates,
               missing=["TRADER-FORESIGHT-03_freeze.zip","FORESIGHT-03-v1 coefficients/intercept",
                        "feature order and formulas","scaler center/scale","decision thresholds","historical inference ledger"],
               searched="pinned reference tree and four requested artifact member inventories; accessible chat attachments empty",
               replacement_or_retraining_performed=False)
    if candidates:
        state["status"]="REVISE_CANDIDATE_REQUIRES_ORIGINAL_PROVENANCE"
    write_json(out/"model_recovery.json",state)
    return state

def audit(archive, legacy, out, *, inspect_prior=True):
    protocol=load_protocol()
    raw=(archive/protocol["archive_path"]).read_bytes()
    if sha(raw)!=protocol["archive_sha256"]:raise ValueError("frozen archive SHA256 mismatch")
    lock_raw=(legacy/"PROSPECTIVE_LOCK_V1.json").read_bytes()
    if sha(lock_raw)!=protocol["lock_sha256"]:raise ValueError("original lock SHA256 mismatch")
    lock=json.loads(lock_raw)
    source=[];quality={};quarantine=[];frames={}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if len(set(z.namelist()))!=len(z.namelist()) or z.testzip() is not None:
            raise ValueError("archive names/CRC")
        for name,meta in lock["frozen_data_prefixes"].items():
            payload=z.read(name)
            if sha(payload)!=meta["sha256"] or len(payload)!=meta["bytes"]:
                raise ValueError("original CSV changed: "+name)
            source.append(dict(file=name,sha256=sha(payload),bytes=len(payload),expected_rows=meta["frozen_bars"]))
            if name.startswith("BTCUSDT_"):
                frame=meta["interval"]
                frames[frame],bad,quality[frame]=clean_rows(payload,frame,meta["frozen_last_close_exclusive_ms"])
                if quality[frame]["raw_rows"]!=meta["frozen_bars"]:
                    raise ValueError("frozen row count mismatch")
                quarantine.extend(bad)
    if len(source)!=24 or set(frames)!=set(FRAMES):raise ValueError("missing frozen sources")
    write_csv(out/"data_sources.csv",source)
    write_csv(out/"quarantined_rows.csv",quarantine,["frame","row_index","open_time","reasons"])
    model=scan_evidence(out) if inspect_prior else {"status":"NOT_RUN"}
    code={p.name:sha(p.read_bytes()) for p in sorted(legacy.glob("*.py"))}
    result=dict(status="PASS",archive_sha256=sha(raw),lock_sha256=sha(lock_raw),source_files_verified=len(source),
                btc_quality=quality,quarantined_rows=len(quarantine),source_code_sha256=code,
                method_sha256=sha((ROOT/"protocol.json").read_bytes()),
                study_code_sha256={p.name:sha(p.read_bytes()) for p in sorted(ROOT.glob("*.py"))},
                original_model_status=model["status"],derivatives_excluded=True,
                source_receipt_limitation="Closed-bar availability proxy only; original historical publication/receipt times unverified.",
                github_run_id=os.environ.get("GITHUB_RUN_ID"),commit=os.environ.get("GITHUB_SHA"))
    write_json(out/"audit_manifest.json",result)
    print("AUDIT",json.dumps({k:result[k] for k in ("status","archive_sha256","method_sha256","source_files_verified","btc_quality","original_model_status")},ensure_ascii=False),flush=True)
    return frames,result
