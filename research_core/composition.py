"""Explicit, three-valued signal composition; no universal indicator gate."""
from dataclasses import dataclass
from .data import digest

@dataclass(frozen=True)
class Match:
    state: str
    signals: tuple = ()
    reasons: tuple = ()
    def __post_init__(self):
        if self.state not in ("TRUE","FALSE","UNKNOWN"):raise ValueError("Invalid truth state")

def leaf(signals,*,kind,symbol,timeframe,direction,asof,ttl_ms,coverage):
    if ttl_ms<0:raise ValueError("Predeclared nonnegative TTL required")
    if coverage not in ("COMPLETE","MISSING","UNKNOWN"):raise ValueError("Explicit coverage status required")
    eligible=tuple(e for e in signals if e["kind"]==kind and e["symbol"]==symbol and e["timeframe"]==timeframe
                   and e["direction"]==direction and e["confirmed_at"]<e["available_at"]<=asof
                   and asof-e["available_at"]<=ttl_ms)
    if eligible:return Match("TRUE",eligible,() if coverage=="COMPLETE" else ("PARTIAL_COVERAGE",))
    return Match("FALSE") if coverage=="COMPLETE" else Match("UNKNOWN",(),("DATA_UNAVAILABLE",))

def combine(op,*matches):
    if op not in ("OR","AND") or not matches:raise ValueError("Explicit nonempty OR/AND required")
    states=[m.state for m in matches]
    state=("TRUE" if "TRUE" in states else "UNKNOWN" if "UNKNOWN" in states else "FALSE") if op=="OR" else (
        "FALSE" if "FALSE" in states else "UNKNOWN" if "UNKNOWN" in states else "TRUE")
    unique={e["signal_id"]:e for m in matches for e in m.signals}
    return Match(state,tuple(unique.values()),tuple(sorted({r for m in matches for r in m.reasons})))

def sequence(*matches,max_span_ms):
    if max_span_ms<0 or not matches:raise ValueError("Predeclared sequence horizon required")
    if any(m.state=="FALSE" for m in matches):return Match("FALSE")
    if any(m.state=="UNKNOWN" for m in matches):return Match("UNKNOWN",(),("SEQUENCE_INPUT_UNKNOWN",))
    chains=[()]
    for m in matches:
        chains=[c+(e,) for c in chains for e in m.signals
                if (not c or e["confirmed_at"]>c[-1]["confirmed_at"] and e["available_at"]>c[-1]["available_at"])
                and (not c or e["available_at"]-c[0]["available_at"]<=max_span_ms)]
    return Match("TRUE",min(chains,key=lambda c:tuple(e["signal_id"] for e in c))) if chains else Match("FALSE")

def freeze_hypothesis(spec):
    required={"hypothesis_id","comparison_family","composition","entry","stop","take_profit",
              "invalidation","fill","holding_horizon","splits","frozen_at","evaluation_start","data_hash"}
    if set(spec)!=required or any(spec[k] is None or spec[k]=="" for k in required):raise ValueError("Incomplete predeclared hypothesis")
    if spec["frozen_at"]>=spec["evaluation_start"]:raise ValueError("Freeze before evaluation")
    if spec["composition"].get("operator") not in ("SINGLE","AND","OR","SEQUENCE"):raise ValueError("Unknown composition")
    if set(spec["splits"])!={"Train","Validation","Test"}:raise ValueError("Separate Train/Validation/Test required")
    from .data import assign_split
    first=min(a for a,b in spec["splits"].values());assign_split(first,first+1,spec["splits"])
    return dict(spec=spec,parameters_hash=digest(spec),test_parameter_selection_allowed=False)

def event_census(records):
    keys={(r["model_id"],r["market_event_id"]) for r in records}
    if len(keys)!=len(records):raise ValueError("Duplicate model/event records")
    return dict(model_records=len(records),market_events=len({r["market_event_id"] for r in records}),
                independent_events="UNKNOWN: shared identity and temporal dependence require separate audit")
