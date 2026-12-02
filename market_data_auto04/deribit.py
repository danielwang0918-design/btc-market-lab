"""Deribit BTC inverse perpetual and index; OI effective timestamp remains unknown."""
from .common import number, timestamp, value_hash

def requests():
    return [("GET", "https://www.deribit.com/api/v2/public/get_index_price?index_name=btc_usd", None, "index"),
            ("GET", "https://www.deribit.com/api/v2/public/ticker?instrument_name=BTC-PERPETUAL", None, "ticker")]

def parse(payload, p, received, tag):
    if payload.get("error"):
        raise ValueError("Deribit API error: " + str(payload["error"]))
    result = payload["result"]
    container = payload.get("usOut")
    if container is not None:
        container = timestamp(int(number(container, nonnegative=True)) // 1000)
        if container > received + 2000:
            raise ValueError("future Deribit response container timestamp")
    observed = None
    if tag == "ticker":
        if result.get("instrument_name") != "BTC-PERPETUAL":
            raise ValueError("unexpected Deribit instrument")
        observed = timestamp(result["timestamp"])
        if observed > received + 2000:
            raise ValueError("future Deribit ticker timestamp")
        fields = [("open_interest", "open_interest"), ("funding_8h", "funding_8h"),
                  ("current_funding", "current_funding"), ("mark_price", "mark_price"),
                  ("index_price", "index_price")]
    else:
        fields = [("index_price", "index_price")]
    records, issues = [], []
    identity = value_hash(result)
    for field, metric in fields:
        if field not in result or result[field] is None:
            issues.append(("MISSING_FIELD", {"field": field}))
            continue
        value = number(result[field], positive=metric in ("mark_price", "index_price"),
                       nonnegative=metric == "open_interest")
        effective = None if metric == "open_interest" else observed
        status = ("effective_time_missing_delayed_8h" if metric == "open_interest" else
                  "exchange_observed" if effective is not None else "exchange_observation_time_missing")
        native = dict(metric=metric, value=value, native_unit=p["native_units"][metric],
                      exchange_observed_ms=effective, container_timestamp_ms=container,
                      observation_status=status)
        key = observed if effective is not None else ["untimed", identity]
        records.append(dict(_table="derivative_snapshots",
                            record_id=value_hash([p["source_id"], tag, metric, key]),
                            payload_sha256=value_hash({k: v for k, v in native.items() if k != "container_timestamp_ms"}), **native, received_ms=received,
                            available_at_ms=max(received, effective or received),
                            provenance="snapshot_received_now"))
        if effective is None:
            issues.append(("OBSERVATION_TIME_MISSING", {"metric": metric, "status": status}))
    if tag == "ticker":
        issues.append(("OI_DELAYED_8H", {"source": "official ticker documentation",
                                        "effective_timestamp": None, "not_a_current_OI_measurement": True}))
    return records, issues
