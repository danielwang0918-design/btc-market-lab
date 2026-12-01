"""Acquire remaining frozen pilot archives, preserving checksums and explicit gaps."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta, datetime, timezone
import json
from pathlib import Path
import urllib.error
import time
from smoke import BASE, plan, get, verify, selftest

OUT = Path("research/market_force_05/batch_evidence")
OUT.mkdir(parents=True, exist_ok=True)

def build_plan():
    rows = []
    for asset in ("BTCUSDT", "ETHUSDT"):
        for i in range(42):
            stamp = (date(2026,10,20)+timedelta(days=i)).isoformat()
            kinds = ["metrics"] + (["klines","markPriceKlines"] if stamp >= "2026-11-01" else [])
            for kind in kinds:
                interval = kind != "metrics"
                name = f"{asset}-{'1h' if interval else kind}-{stamp}.zip"
                url = BASE + f"daily/{kind}/{asset}/" + ("1h/" if interval else "") + name
                rows.append(dict(asset=asset,kind=kind,stamp=stamp,url=url,checksum_url=url+".CHECKSUM"))
    existing = {x["url"] for x in plan()}
    rows = [x for x in rows if x["url"] not in existing]
    assert len(rows)==202 and len({r["url"] for r in rows})==202
    return rows

def acquire(row):
    rec = dict(row, retrieved_utc=datetime.now(timezone.utc).isoformat())
    name = row["url"].rsplit("/",1)[1]
    for attempt in range(3):
        rec["attempts"] = attempt+1
        try:
            checksum = get(row["checksum_url"])
            data = get(row["url"])
            digest = verify(data, checksum, name)
            dest = OUT/"raw"/row["asset"]/row["kind"]
            dest.mkdir(parents=True,exist_ok=True)
            (dest/name).write_bytes(data)
            (dest/(name+".CHECKSUM")).write_bytes(checksum)
            rec.update(status="bytes_verified_schema_pending",sha256=digest,bytes=len(data))
            break
        except urllib.error.HTTPError as e:
            rec.update(status="http_error",http_status=e.code,error=str(e))
            if e.code not in (429,500,502,503,504): break
        except (TimeoutError,urllib.error.URLError) as e:
            rec.update(status="network_error",error=repr(e))
        except Exception as e:
            rec.update(status="verification_error",error=repr(e))
            break
        if attempt < 2: time.sleep(2**attempt)
    if rec["status"] == "bytes_verified_schema_pending":
        rec.pop("error",None); rec.pop("http_status",None)
    return rec

def main():
    selftest()
    rows = build_plan()
    (OUT/"plan.json").write_text(json.dumps(rows,indent=2))
    results = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for rec in pool.map(acquire,rows):
            results.append(rec)
            (OUT/"acquisition_log.json").write_text(json.dumps(results,indent=2))
            print(json.dumps(rec),flush=True)
    good = sum(r["status"]=="bytes_verified_schema_pending" for r in results)
    summary = dict(planned=len(rows),verified=good,failed=len(rows)-good,
        deferred=[dict(asset=a,kind="fundingRate",stamp="2026-11",reason="monthly release not confirmed") for a in ("BTCUSDT","ETHUSDT")],
        schema_verified=False,performance_run=False,
        status="BYTES_VERIFIED_SCHEMA_PENDING" if good==len(rows) else "PARTIAL_OR_BLOCKED")
    (OUT/"summary.json").write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary),flush=True)
    return 0 if good==len(rows) else 1

if __name__ == "__main__":
    raise SystemExit(main())
