"""Adapt unchanged legacy detectors; no new trading interpretation."""
import hashlib, json
from .data import canonical,digest,segments

PARAMETERS={"left_bars":2,"right_bars":2,"ob_lookback":10,"two_b_return_bars":3}
UNSPECIFIED=("CHoCH","MSS","Displacement","Liquidity Sweep","EQH","EQL","Breaker Block",
             "Premium/Discount","OTE","Po3","Harmonic","Elliott")
VERSION="research-core-signal-adapter-v1"

def detect(bars,asof,parameters=None):
    import market_structure as legacy
    p=dict(PARAMETERS if parameters is None else parameters)
    if set(p)!=set(PARAMETERS) or any(type(v) is not int or v<1 for v in p.values()):
        raise ValueError("Explicit positive detector parameters required")
    ph=digest(p);out=[]
    for group in segments(bars,asof):
        rows=[];prefix={};available={};lineage={};chain="0"*64
        for b in group:
            row=dict(symbol=b.symbol,interval=b.timeframe,open_time=b.open_ms,close_time=b.end_ms-1,is_closed=True,
                     open=str(b.o),high=str(b.h),low=str(b.l),close=str(b.c),volume=str(b.v),
                     source=b.venue+" "+b.product,open_time_utc="",close_time_utc="")
            rows.append(row);chain=hashlib.sha256(bytes.fromhex(chain)+bytes.fromhex(b.content_hash)).hexdigest()
            prefix[b.end_ms-1]=chain
            available[b.end_ms-1]=max(b.available_at,available.get(group[len(rows)-2].end_ms-1,0) if len(rows)>1 else 0)
            lineage[b.end_ms-1]=b.source_refs
        events=legacy._analyze_interval(rows,p["left_bars"],p["right_bars"],p["ob_lookback"],p["two_b_return_bars"])
        for e in events:
            confirmed=e["confirmed_at_close_time"];source_hash=prefix[confirmed]
            event=dict(symbol=e["symbol"],timeframe=e["interval"],kind=e["event_type"],direction=e["direction"],
                formed_at=e["formed_at_open_time"],confirmed_at=confirmed,available_at=available[confirmed],
                reference_price=e["reference_price"] or None,zone_low=e["price_low"] or None,zone_high=e["price_high"] or None,
                invalidation_price=None,evidence=json.loads(e["evidence_json"]),
                detector_version=e["detector_version"]+"/"+VERSION,parameters_hash=ph,source_data_hash=source_hash,
                raw_source_refs_at_confirmation=lineage[confirmed],legacy_event_id=e["event_id"],
                limitation="Price geometry only; no institutional intent or validated edge. Invalidation belongs to frozen policy.")
            event["signal_id"]=digest(dict(legacy_id=e["event_id"],parameters_hash=ph,source_data_hash=source_hash))
            out.append(event)
    return sorted(out,key=lambda e:(e["available_at"],e["signal_id"]))

def placeholder(name):
    if name not in UNSPECIFIED:raise ValueError("Not an unspecified detector")
    return dict(detector=name,status="UNKNOWN",reason="FORMAL_SPECIFICATION_NOT_FROZEN",signals=None)
