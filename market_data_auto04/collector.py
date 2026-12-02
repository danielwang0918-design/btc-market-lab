"""Orchestrates isolated source parsers; raw evidence commits before normalization."""
import json
from . import kraken, hyperliquid, deribit
from .sources import live_gate

MODULES = {"kraken": kraken, "hyperliquid": hyperliquid, "deribit": deribit}

def normalize(store, run, p, raw_id, receipt, tag):
    if receipt.get("error") or receipt.get("status") != 200:
        return {"inserted": 0, "duplicates": 0, "status": "http_failed"}
    try:
        payload = json.loads(receipt["body"], parse_float=str)
        records, issues = MODULES[p["exchange"]].parse(payload, p, receipt["received_ms"], tag)
        result = store.ingest(p, raw_id, records)
    except (ValueError, KeyError, TypeError, IndexError, __import__("sqlite3").IntegrityError) as exc:
        store.issue(run, "NORMALIZATION_REJECTED", {"type": type(exc).__name__, "detail": str(exc)},
                    p["source_id"], raw_id, severity="error")
        return {"inserted": 0, "duplicates": 0, "status": "rejected"}
    for code, detail in issues:
        store.issue(run, code, detail, p["source_id"], raw_id)
    result["status"] = "quarantined" if (p["research_permission"] != "approved" or not p["units_verified"]) else "accepted"
    return result

def collect(store, run, p, transport):
    store.register(p)
    reason = live_gate(p)
    if reason:
        store.issue(run, reason, {"collection_permission": p["collection_permission"],
                                 "artifact_permission": p["artifact_permission"],
                                 "research_permission": p["research_permission"],
                                 "requests_sent": 0}, p["source_id"])
        return {"source": p["exchange"], "status": "skipped", "reason": reason, "requests_sent": 0}
    results = []
    for method, url, payload, tag in MODULES[p["exchange"]].requests():
        response = transport.get(run, p, method, url, payload)
        if response is None:
            break
        receipt, raw_id = response
        item = normalize(store, run, p, raw_id, receipt, tag)
        item.update(raw_id=raw_id, http_status=receipt["status"],
                    received_ms=receipt["received_ms"], tag=tag)
        results.append(item)
        if store.blocked(p["source_id"]):
            break
    return {"source": p["exchange"], "status": "completed", "responses": results}
