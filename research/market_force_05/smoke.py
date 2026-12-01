"""MARKET-FORCE-05: public archive smoke test only; no credentials or trading."""
import datetime as dt
import hashlib
import io
import json
import pathlib
import re
import urllib.error
import urllib.request
import zipfile

BASE = "https://data.binance.vision/data/futures/um/"
OUT = pathlib.Path("research/market_force_05/evidence")
OUT.mkdir(parents=True, exist_ok=True)

def plan():
    rows = []
    for asset in ("BTCUSDT", "ETHUSDT"):
        for kind in ("klines", "markPriceKlines", "fundingRate", "metrics"):
            stamp = "2026-10-20" if kind == "metrics" else "2026-10"
            period = "daily" if kind == "metrics" else "monthly"
            interval = kind in ("klines", "markPriceKlines")
            name = f"{asset}-{'1h' if interval else kind}-{stamp}.zip"
            url = BASE + f"{period}/{kind}/{asset}/" + ("1h/" if interval else "") + name
            rows.append(dict(asset=asset, kind=kind, stamp=stamp, url=url, checksum_url=url+".CHECKSUM"))
    assert len(rows) == 8 and len({r["url"] for r in rows}) == 8
    return rows

def get(url):
    with urllib.request.urlopen(url, timeout=20) as r:
        if r.status != 200:
            raise ValueError(f"HTTP {r.status}")
        data = r.read(100_000_001)
        if len(data) > 100_000_000:
            raise ValueError("response exceeds cap")
        return data

def verify(data, checksum, name):
    fields = checksum.decode("ascii").strip().split()
    if len(fields) != 2 or not re.fullmatch("[a-fA-F0-9]{64}", fields[0]) or fields[1].lstrip("*") != name:
        raise ValueError("checksum format or filename mismatch")
    digest = hashlib.sha256(data).hexdigest()
    if digest != fields[0].lower():
        raise ValueError("SHA256 mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        members = z.infolist()
        if len(members) != 1 or members[0].is_dir() or members[0].filename != name[:-4]+".csv":
            raise ValueError("unexpected archive member")
        if members[0].file_size > 100_000_000 or z.testzip() is not None:
            raise ValueError("archive size or CRC failure")
    return digest

def selftest():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("test.csv", "a,b\n1,2\n")
    data = b.getvalue()
    digest = hashlib.sha256(data).hexdigest()
    assert verify(data, (digest+"  test.zip\n").encode(), "test.zip") == digest
    try:
        verify(data, ("0"*64+"  test.zip\n").encode(), "test.zip")
    except ValueError:
        pass
    else:
        raise AssertionError("bad checksum accepted")

def main():
    selftest()
    rows = []
    for row in plan():
        rec = dict(row, retrieved_utc=dt.datetime.now(dt.timezone.utc).isoformat())
        name = row["url"].rsplit("/",1)[1]
        try:
            checksum = get(row["checksum_url"])
            data = get(row["url"])
            digest = verify(data, checksum, name)
            dest = OUT / "raw" / row["asset"] / row["kind"]
            dest.mkdir(parents=True, exist_ok=True)
            (dest/name).write_bytes(data)
            (dest/(name+".CHECKSUM")).write_bytes(checksum)
            rec.update(status="bytes_verified_schema_pending", sha256=digest, bytes=len(data))
        except urllib.error.HTTPError as exc:
            rec.update(status="http_error", http_status=exc.code, error=str(exc))
        except Exception as exc:
            rec.update(status="blocked", error=repr(exc))
        rows.append(rec)
        (OUT/"acquisition_log.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
        print(json.dumps(rec), flush=True)
    verified = sum(r["status"] == "bytes_verified_schema_pending" for r in rows)
    summary = dict(planned=8, verified=verified, schema_verified=False, performance_run=False,
                   status="BYTES_VERIFIED_SCHEMA_PENDING" if verified == 8 else "BLOCKED")
    (OUT/"summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary), flush=True)
    return 0 if verified == 8 else 1

if __name__ == "__main__":
    raise SystemExit(main())
