"""Hyperliquid context snapshots. No exchange timestamp is inferred from receive time."""
from .common import number, value_hash

def requests():
    return [("POST", "https://api.hyperliquid.xyz/info", {"type": "metaAndAssetCtxs"}, "context")]

def parse(payload, p, received, tag):
    if not isinstance(payload, list) or len(payload) != 2:
        raise ValueError("Hyperliquid metadata/context shape")
    universe, contexts = payload[0]["universe"], payload[1]
    if len(universe) != len(contexts):
        raise ValueError("metadata/context index mismatch")
    matches = [i for i, m in enumerate(universe) if m["name"] == "BTC"]
    if len(matches) != 1:
        raise ValueError("BTC identity missing or ambiguous")
    ctx = contexts[matches[0]]
    identity = value_hash(ctx)
    records, issues = [], [("OBSERVATION_TIME_MISSING", {"source": "metaAndAssetCtxs has no exchange timestamp"}),
                           ("UNITS_PENDING", {"fields": ["openInterest", "funding"], "research_admission": "blocked"})]
    for field, metric in (("openInterest", "open_interest"), ("funding", "funding"),
                          ("premium", "premium"), ("markPx", "mark_price")):
        if field not in ctx or ctx[field] is None:
            issues.append(("MISSING_FIELD", {"field": field}))
            continue
        value = number(ctx[field], positive=metric == "mark_price", nonnegative=metric == "open_interest")
        native = dict(metric=metric, value=value, native_unit=p["native_units"][metric],
                      exchange_observed_ms=None, container_timestamp_ms=None,
                      observation_status="exchange_observation_time_missing")
        records.append(dict(_table="derivative_snapshots",
                            record_id=value_hash([p["source_id"], metric, "untimed_context", identity]),
                            payload_sha256=value_hash(native), **native, received_ms=received,
                            available_at_ms=received, provenance="snapshot_received_now_observation_time_unknown"))
    return records, issues
