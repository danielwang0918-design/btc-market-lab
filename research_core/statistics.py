"""Research statistics with explicit unknowns, common samples and dependence limits."""
from collections import Counter
from decimal import Decimal
from .data import assign_split

def holm(pvalues):
    """All predeclared hypotheses count; unavailable p-values remain unavailable."""
    if not pvalues:return {}
    if any(p is not None and not 0<=p<=1 for p in pvalues.values()):raise ValueError("Invalid p-value")
    ordered=sorted(((p,k) for k,p in pvalues.items() if p is not None))
    out={k:None for k in pvalues};running=0.
    for i,(p,k) in enumerate(ordered):
        running=max(running,(len(pvalues)-i)*p);out[k]=min(1.,running)
    return out

def drawdown(cashflows):
    """Caller supplies a valid realized equity sequence; overlapping event R is not portfolio NAV."""
    peak=balance=worst=0.;streak=longest=0
    for x in cashflows:
        balance+=float(x);peak=max(peak,balance);worst=max(worst,peak-balance)
        streak=streak+1 if x<0 else 0;longest=max(longest,streak)
    return dict(max_drawdown_cash=worst,max_consecutive_net_losses=longest)

def summarize(records):
    counts=Counter(r["status"] for r in records)
    filled=[r for r in records if r["filled"]]
    closed=[r for r in filled if r["status"].startswith("CLOSED_") and r["net_R"] is not None]
    values=[float(r["net_R"]) for r in closed]
    gains=sum(v for v in values if v>0);losses=-sum(v for v in values if v<0)
    known_events={}
    for r in records:
        # Policy-specific aggregation only: multiple models need separate summaries.
        key=r["market_event_id"]
        if key in known_events:raise ValueError("Summarize each policy separately; do not double-count one event")
        known_events[key]=r
    known=[float(r["net_R"]) for r in records if r["net_R"] is not None]
    complete_entry=[r for r in records if r["filled"] or r["status"]=="EXPIRED_NOT_FILLED"]
    def rate(key):
        return sum(bool(r[key]) for r in closed)/len(closed) if closed else None
    return dict(model_rows=len(records),unique_market_events=len(known_events),effective_independent_n=None,
        independent_n_limitation="Temporal/cross-symbol dependence requires study-specific estimation",
        statuses=dict(counts),filled=len(filled),closed_known=len(closed),unknown_filled=len(filled)-len(closed),
        expectancy_R=sum(values)/len(values) if values else None,profit_factor=gains/losses if losses else None,
        profit_factor_status="DEFINED" if losses else "NO_KNOWN_LOSSES" if gains else "INSUFFICIENT_DATA",
        win_rate=sum(v>0 for v in values)/len(values) if values else None,
        net_loss_rate=sum(v<0 for v in values)/len(values) if values else None,
        stop_rate=rate("stop_hit"),tp1_rate=rate("tp1_hit"),tp2_rate=rate("tp2_hit"),early_stop_rate=rate("early_stop"),
        profit_then_stop_rate=rate("profit_then_stop"),
        direction_correct_but_stopped=sum(r["direction_correct_but_stopped"] is True for r in closed),
        direction_counterfactual_unknown=sum(r["stop_hit"] and r["direction_correct_but_stopped"] is None for r in closed),
        fill_rate=len([r for r in complete_entry if r["filled"]])/len(complete_entry) if complete_entry else None,
        event_expectancy_R=sum(known)/len(known) if known else None,event_expectancy_denominator=len(known),
        mfe_lower_R=[r.get("mfe_lower_R") for r in closed],mfe_upper_R=[r.get("mfe_upper_R") for r in closed],
        mae_lower_R=[r.get("mae_lower_R") for r in closed],mae_upper_R=[r.get("mae_upper_R") for r in closed],
        funding_unknown=sum(r["funding_status"].startswith("UNKNOWN") for r in filled),
        expectancy_scope="EX_FUNDING; all-in values separate",portfolio_max_drawdown=None,
        drawdown_limitation="No invented portfolio from overlapping event-level R; use drawdown(valid equity cashflows)")

def paired_difference(left,right,*,start,end,split):
    """Reuse existing fixed 28-day calendar-block bootstrap, without tuning its parameters."""
    from research.ai_adaptive_01a.statistics import bootstrap
    def keyed(rows):
        out={}
        for r in rows:
            k=r["market_event_id"]
            if k in out:raise ValueError("Duplicate paired event")
            if r["split"]!=split:raise ValueError("Mixed split")
            if r["label_end_ms"]>end:raise ValueError("Cross-split label")
            out[k]=r
        return out
    a,b=keyed(left),keyed(right);keys=sorted(set(a)&set(b))
    known=[k for k in keys if a[k]["net_R"] is not None and b[k]["net_R"] is not None]
    if any(a[k]["t_ms"]!=b[k]["t_ms"] or a[k]["label_end_ms"]!=b[k]["label_end_ms"] for k in keys):
        raise ValueError("Nonpaired event timing")
    rows=[dict(t_ms=a[k]["t_ms"]) for k in known];delta=[float(b[k]["net_R"])-float(a[k]["net_R"]) for k in known]
    return dict(n_common=len(keys),n_paired_known=len(known),n_left_only=len(set(a)-set(b)),n_right_only=len(set(b)-set(a)),
                mean_difference_R=sum(delta)/len(delta) if delta else None,**bootstrap(rows,delta,start,end),
                split=split,parameter_selection_permitted=False,calendar_block_days=28)

def split_rows(rows,splits):
    out={name:[] for name in splits};out.update(PURGED_CROSS_BOUNDARY=[],OUTSIDE=[])
    for r in rows:out[assign_split(r["t_ms"],r["label_end_ms"],splits)].append(r)
    return out
