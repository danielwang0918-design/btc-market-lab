"""Read-only ROOT-05 audit. Timestamps describe closed bars, not historical receipt."""
import io
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from research_core.audit import check_zip, download, write_csv, write_json
from research_core.data import H, canonical, sha
from research.stop_loss_root_05_data.collect import event_id, input_plan, read_csv

SPEC = (47117460581, 15725933600, 49042805,
        "1516d0be9661749f5d42d60f4e2a13de85f54610774f2ceaf93da725d68c33bb")
INNER = "d068ba8b218b332be4a6bdc12eaf7bd2f88c5b968494bbfa81a6c6e46ba5ce79"
ORIGINAL = "071a1a85fca6071c21457bb9951704b19e9d78f330e81e0baac05a334f6a12ed"
GAPS = {("DOGE", 1640588400000), ("SOL", 1649826000000), ("ZEC", 1640588400000)}
UNKNOWN = {"DOGE:1640628000000", "SOL:1649858400000", "ZEC:1640631600000"}
QUANTITIES = ("volume_base", "volume_quote", "taker_buy_base", "taker_sell_base",
              "delta_base", "taker_buy_quote", "taker_sell_quote", "delta_quote")


def require(ok, what):
    if not ok:
        raise ValueError("ROOT-05 integrity failure: " + str(what))


def members(z, count):
    check_zip(z)
    manifest = json.loads(z.read("SHA256SUMS.json"))
    require(len(manifest) == count and set(z.namelist()) == set(manifest) | {"SHA256SUMS.json"},
            "manifest inventory")
    for name, digest in manifest.items():
        require(sha(z.read(name)) == digest, name)
    return manifest


def key(row):
    return row["asset"], int(row["open_ms"])


def audit(out: Path) -> tuple[list[dict], list[dict]]:
    _, plan, _, _, hourly = input_plan()
    required = {(asset, t) for (asset, _), hours in hourly.items() for t in hours}
    with TemporaryDirectory() as d:
        outer = download(SPEC, Path(d) / "root05.zip")
    with ZipFile(io.BytesIO(outer)) as z:
        check_zip(z)
        inner = z.read("STOP-LOSS-ROOT-05-DATA_complete.zip")
    require(sha(inner) == INNER, "inner ZIP")
    with ZipFile(io.BytesIO(inner)) as z:
        final_manifest = members(z, 16)
        result = json.loads(z.read("result.json"))
        require(int(result["verification_run_id"]) == SPEC[0] and result["coverage_status"] == "FAIL",
                "upstream identity and coverage gate")
        collection = z.read("original_collection_complete.zip")
    require(sha(collection) == ORIGINAL, "collection ZIP")
    with ZipFile(io.BytesIO(collection)) as z:
        manifest = members(z, 1080)
        for name in ("unknown_events.csv", "missing_required_bars.csv", "coverage_by_asset.csv"):
            require(manifest[name] == final_manifest[name], name)
        seed = z.read("original_frozen_history_v1.zip")
        from research_core.audit import SEED_SHA
        require(sha(seed) == SEED_SHA, "frozen seed")
        Path("seed.zip").write_bytes(seed)
        (out/"original_source_audit.csv").write_bytes(z.read("original_source_audit.csv"))
        events = read_csv(z.read("event_volume_windows.csv"))
        bars = read_csv(z.read("flow_bars.csv"))
        links = read_csv(z.read("event_bar_lineage.csv"))
        missing = read_csv(z.read("missing_required_bars.csv"))
        unknown = read_csv(z.read("unknown_events.csv"))
    indexed = {key(b): b for b in bars}
    original = {event_id(w): w for w in plan}
    require(len(bars) == 28961 and set(indexed) == required, "bar inventory")
    require(len(events) == 1230 and {r["event_id"] for r in events} == set(original),
            "event inventory")
    require(len(missing) == 3 and {key(r) for r in missing} == GAPS
            and all(r["reason"] == "OHLCV_MISMATCH" for r in missing), "missing bars")
    require(len(unknown) == 3 and {r["event_id"] for r in unknown} == UNKNOWN
            and unknown == [r for r in events if r["flow_status"] == "UNKNOWN"], "unknown events")
    for (asset, t), b in indexed.items():
        require(b["symbol"] == asset + "USDT", (asset, t))
        fields = ("o", "h", "l", "c") + QUANTITIES
        if (asset, t) in GAPS:
            require(b["status"] == "UNKNOWN" and b["missing_reason"] == "OHLCV_MISMATCH"
                    and not b["flow_row_sha256"] and not any(b[k] for k in fields), (asset, t))
            continue
        require((b["venue"], b["product"], b["interval"], b["status"], b["observation_origin"])
                == ("Binance", "spot", "1h", "VERIFIED", "retrospective_backfill"), (asset, t))
        us = t >= 1735689600000  # 2025-01-01 UTC
        scale = 1000 if us else 1
        require(b["timestamp_unit"] == ("us" if us else "ms") and int(b["end_ms"]) == t + H
                and int(b["raw_open_time"]) == t * scale
                and int(b["raw_close_time"]) + 1 == (t + H) * scale, (asset, t))
        payload = dict(asset=asset, open_ms=t, end_ms=t + H, **{k: b[k] for k in fields})
        require(sha(canonical(payload)) == b["flow_row_sha256"], (asset, t))
        for unit in ("base", "quote"):
            total, buy, sell, delta = (Decimal(b[k + "_" + unit])
                                       for k in ("volume", "taker_buy", "taker_sell", "delta"))
            require(total > 0 and min(buy, sell) >= 0 and total == buy + sell
                    and delta == buy - sell, (asset, t, unit))

    lineage = {(r["event_id"], int(r["open_ms"])): r for r in links}
    require(len(lineage) == len(links) == 29520, "lineage cardinality")
    annual = defaultdict(Counter)
    rows = []
    for e in events:
        eid = e["event_id"]
        w = original[eid]
        require(all(e[k] == v for k, v in w.items() if k != "flow_status"), eid)
        require(e["window_anchor"] == "fill_ms" and e["historical_received_at"] == "UNKNOWN"
                and e["observation_origin"] == "retrospective_backfill", eid)
        signal, fill = int(e["signal_ms"]), int(e["fill_ms"])
        year = datetime.fromtimestamp(fill / 1000, timezone.utc).year
        count = Counter(events=1, verified_by_signal=0, verified_strict_before_fill=0,
                        verified_at_fill_boundary=0, verified_through_fill=0,
                        post_signal_links=0, verified_post_signal_links=0)
        selected = []
        for t in range(fill - 24 * H, fill, H):
            b = indexed[e["asset"], t]
            link = lineage.pop((eid, t))
            end = t + H
            require(all(link[k] == e[k] for k in ("asset", "signal_ms", "fill_ms"))
                    and int(link["close_exclusive_ms"]) == end
                    and link["known_after_signal"] == str(end > signal)
                    and link["flow_status"] == b["status"]
                    and link["flow_row_sha256"] == b["flow_row_sha256"], (eid, t))
            count["post_signal_links"] += int(end > signal)
            if b["status"] == "VERIFIED":
                selected.append(b)
                count["verified_by_signal"] += int(end <= signal)
                count["verified_post_signal_links"] += int(end > signal)
                count["verified_strict_before_fill"] += int(end < fill)
                count["verified_at_fill_boundary"] += int(end == fill)
                count["verified_through_fill"] += int(end <= fill)
        full = len(selected) == 24
        require(full == (eid not in UNKNOWN) and e["flow_status"] == ("VERIFIED" if full else "UNKNOWN")
                and int(e["expected_bars"]) == 24 and int(e["verified_bars"]) == len(selected)
                and int(e["post_signal_bars"]) == count["post_signal_links"], eid)
        for k in QUANTITIES:
            value = e["pre_entry_24h_" + k]
            if full:
                require(Decimal(value) == sum(Decimal(b[k]) for b in selected), (eid, k))
            else:
                require(value == "", (eid, k))
        count["events_with_post_signal_bars"] = int(count["post_signal_links"] > 0)
        count["full_24_strict"] = int(count["verified_strict_before_fill"] == 24)
        count["full_24_inclusive"] = int(full)
        count["unknown_flow_events"] = int(not full)
        annual[year].update(count)
        rows.append(dict(event_id=eid, asset=e["asset"], signal_ms=signal, fill_ms=fill,
                         fill_year_utc=year, flow_status=e["flow_status"],
                         historical_received_at="UNKNOWN", **count))
    require(not lineage, "orphan links")
    totals = Counter()
    for counts in annual.values():
        totals.update(counts)
    yearly = [dict(fill_year_utc=y, **annual[y]) for y in sorted(annual)]
    write_csv(out / "root05_event_audit.csv", rows)
    write_csv(out / "root05_missing_bars.csv", missing)
    write_csv(out / "root05_unknown_events.csv", unknown)
    write_csv(out / "root05_annual_timing.csv", yearly)
    summary = dict(integrity="PASS", full_flow_coverage="FAIL", run=SPEC[0], artifact=SPEC[1],
                   outer_bytes=len(outer), outer_sha256=SPEC[3], inner_sha256=INNER,
                   collection_sha256=ORIGINAL, final_members=len(final_manifest),
                   collection_members=len(manifest), unique_bars=len(indexed),
                   verified_unique_bars=len(indexed)-len(missing), event_bar_links=len(links),
                   totals=dict(totals), annual=yearly, historical_received_at="UNKNOWN",
                   timing="Counts use close-exclusive UTC within the original fill-anchored window. "
                          "Annual bar counts are event links, not unique bars. Close time cannot "
                          "establish publication, receipt or order-decision time. No outcome inferred.")
    write_json(out / "root05_audit.json", summary)
    print("ROOT05_AUDIT", json.dumps(summary, sort_keys=True), flush=True)
    return events, bars
