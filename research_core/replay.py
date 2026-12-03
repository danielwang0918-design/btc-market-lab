"""Offline, one-unit event replay. No network, account, order or execution adapter."""
from dataclasses import dataclass
from decimal import Decimal
from .data import H,digest,segments

D=Decimal
FEE=D(".001")
SLIP=D(".0005")

@dataclass(frozen=True)
class Rule:
    side: str
    entry_policy: str
    stop: Decimal
    targets: tuple                 # (raw price, fraction of original unit)
    ttl_hours: int
    hold_hours: int
    invalidation: str
    target_basis: str = "fixed_R"
    target_known_at: int = 0
    limit: Decimal | None = None
    break_even_after_tp1: bool = False
    trailing_distance: Decimal | None = None
    early_stop_hours: int = 2

    def __post_init__(self):
        if self.side not in ("long","short") or self.entry_policy not in ("next_open","limit_touch"):raise ValueError("Unknown policy")
        if self.entry_policy=="limit_touch" and (self.limit is None or self.limit<=0):raise ValueError("Limit required")
        if self.stop<=0 or not self.targets or sum((q for _,q in self.targets),D(0))!=1:raise ValueError("Explicit complete exit fractions required")
        if any(p<=0 or q<=0 for p,q in self.targets):raise ValueError("Positive targets/fractions required")
        prices=[p for p,q in self.targets]
        if prices!=sorted(set(prices),reverse=self.side=="short"):raise ValueError("Ordered unique targets required")
        if self.ttl_hours<1 or self.hold_hours<1 or not self.invalidation:raise ValueError("Predeclare TTL, holding horizon and invalidation")
        if self.target_basis not in ("fixed_R","confirmed_structure"):raise ValueError("Unknown target basis")
        if self.trailing_distance is not None and self.trailing_distance<=0:raise ValueError("Positive trail distance required")

    @property
    def parameters_hash(self):
        return digest({k:str(v) for k,v in self.__dict__.items()})

def tighten(side,old,new):
    if (side=="long" and new<old) or (side=="short" and new>old):raise ValueError("Original stop may never be loosened")
    return new

def net_break_even(entry_fill,remaining,cash_net,side):
    """Cash includes entry fee, realized exits and known funding. Future gaps/funding can lose."""
    sign=D(1 if side=="long" else -1)
    executable=(sign*entry_fill-cash_net/remaining)/(sign-FEE)
    return executable/(1-sign*SLIP)

def replay(bars,rule,*,signal_id,event_id,confirmed_at,available_at,asof,
           cancel_at=None,product="spot",funding=None,direction_horizon_hours=24):
    import p1_portfolio as legacy
    if available_at<=confirmed_at or available_at>asof:raise ValueError("Signal not yet available")
    if rule.target_basis=="confirmed_structure" and rule.target_known_at>confirmed_at:raise ValueError("Future structure target")
    if direction_horizon_hours<1:raise ValueError("Predeclared direction horizon required")
    segments(bars,asof)
    if any(b.timeframe!="1H" or b.product!=product for b in bars):raise ValueError("Retain native 1H product path")
    start=((available_at+H-1)//H)*H;deadline=start+rule.ttl_hours*H
    if cancel_at is not None and cancel_at<available_at:raise ValueError("Cancellation before signal")
    if product=="spot" and funding is not None:raise ValueError("Spot has no contract funding")
    if funding is not None and (len({t for t,a in funding})!=len(funding) or any(type(t) is not int or t%H or t>asof for t,a in funding)):raise ValueError("Funding must have explicit known hourly-boundary cash amounts")
    result=dict(signal_id=signal_id,market_event_id=event_id,parameters_hash=rule.parameters_hash,
                signal_confirmed_at=confirmed_at,signal_available_at=available_at,status="UNKNOWN",reason=None,
                entry_at=None,exit_at=None,net_ex_funding=None,net_all_in=None,net_R=None,
                funding_status="NOT_APPLICABLE" if product=="spot" else "UNKNOWN" if funding is None else "KNOWN",
                trace=[],tp1_hit=False,tp2_hit=False,stop_hit=False,early_stop=False,profit_then_stop=False,
                direction_correct_but_stopped=None,filled=False,data_mode=bars[0].data_mode if bars else "UNKNOWN",
                excursion_definition="Price MFE/MAE during simulated holding, normalized by original price risk; exit-bar bounds retained")
    bytime={b.open_ms:b for b in bars}
    entry=None;stop=rule.stop;remaining=D(1);cash=gross=fees=funding_cash=D(0);target_index=0
    mfe_lo=mae_lo=mfe_hi=mae_hi=D(0)
    def unknown(reason):
        result.update(status="UNKNOWN",reason=reason);return result
    for t in range(start,deadline,H):
        if cancel_at is not None and cancel_at<=t:
            result.update(status="CANCELLED",reason="PREDECLARED_CANCELLATION");return result
        b=bytime.get(t)
        if b is None or b.end_ms>asof:return unknown("ENTRY_PATH_MISSING_OR_UNMATURED")
        touched=rule.entry_policy=="next_open" or (b.l<=rule.limit<=b.h) or (
            b.o<rule.limit if rule.side=="long" else b.o>rule.limit)
        if not touched:continue
        if cancel_at is not None and t<cancel_at<t+H and rule.entry_policy=="limit_touch":return unknown("INTRABAR_LIMIT_CANCELLATION_ORDER_UNKNOWN")
        entry=b.o if rule.entry_policy=="next_open" else (min(b.o,rule.limit) if rule.side=="long" else max(b.o,rule.limit))
        if not (stop<entry<rule.targets[0][0] if rule.side=="long" else stop>entry>rule.targets[0][0]):return unknown("INVALID_ENTRY_STOP_TARGET_GEOMETRY")
        intrabar_limit=rule.entry_policy=="limit_touch" and entry!=b.o
        risk=abs(entry-stop);net_risk=-legacy.net_per_unit(entry,stop,rule.side,D(5))
        if net_risk<=0:return unknown("NONPOSITIVE_COST_ADJUSTED_RISK")
        efill=legacy.fill(entry,rule.side,True,D(5));fees=efill*FEE;cash=-fees
        result.update(filled=True,entry_at=t,entry_price=str(entry),entry_fill=str(efill),original_stop=str(stop),
                      original_price_risk=str(risk),cost_adjusted_unit_risk=str(net_risk))
        entry_t=t;break
    if entry is None:
        if cancel_at is not None and cancel_at<deadline:result.update(status="CANCELLED",reason="PREDECLARED_CANCELLATION")
        else:result.update(status="EXPIRED_NOT_FILLED",reason="COMPLETE_ENTRY_WINDOW_NO_TOUCH")
        result.update(net_ex_funding="0",net_all_in="0",net_R="0")
        return result
    sign=D(1 if rule.side=="long" else -1)
    horizon=entry_t+rule.hold_hours*H
    def exit_part(raw,qty,kind,t):
        nonlocal cash,gross,fees,remaining
        x=legacy.fill(raw,rule.side,False,D(5));gain=qty*sign*(x-efill);fee=qty*x*FEE
        gross+=gain;fees+=fee;cash+=gain-fee;remaining-=qty
        result["trace"].append(dict(bar_open=t,kind=kind,raw_price=str(raw),fill=str(x),quantity=str(qty),
                                    stop_in_force=str(stop),cash_net=str(cash)))
        return raw
    last_raw=entry
    for t in range(entry_t,horizon,H):
        b=bytime.get(t)
        if b is None or b.end_ms>asof:return unknown("HOLDING_PATH_MISSING_OR_UNMATURED")
        # Funding at the same opening instant as a newly entered position has unknown order.
        if funding is not None:
            for ft,amount in funding:
                if ft==t:
                    if t==entry_t:result["funding_status"]="UNKNOWN_ENTRY_FUNDING_ORDER"
                    else:
                        amount=D(str(amount))*remaining;funding_cash+=amount;cash+=amount
        stop_hit=b.l<=stop if rule.side=="long" else b.h>=stop
        target_hit=(b.h>=rule.targets[target_index][0] if rule.side=="long" else b.l<=rule.targets[target_index][0]) if target_index<len(rule.targets) else False
        if t==entry_t and intrabar_limit and target_hit and not stop_hit:return unknown("INTRABAR_LIMIT_ENTRY_TARGET_ORDER_UNKNOWN")
        if t==entry_t and intrabar_limit and (b.o<=stop if rule.side=="long" else b.o>=stop):
            return unknown("LIMIT_ENTRY_STOP_GAP_ORDER_UNKNOWN")
        before_mfe=mfe_lo;before_mae=mae_lo
        # Stop-first and adverse open gaps reuse the original arithmetic.
        if stop_hit:
            target=rule.targets[target_index][0] if target_index<len(rule.targets) else rule.targets[-1][0]
            raw,kind=legacy.exit_price(rule.side,b.o,b.h,b.l,stop,target,"stop_first")
            last_raw=exit_part(raw,remaining,kind,t)
            result.update(stop_hit=True,early_stop=t-entry_t<rule.early_stop_hours*H,
                          profit_then_stop=before_mfe>0 or result["tp1_hit"],status="CLOSED_STOP")
        else:
            while target_index<len(rule.targets):
                p,q=rule.targets[target_index]
                if not (b.h>=p if rule.side=="long" else b.l<=p):break
                last_raw=exit_part(p,q,"TP"+str(target_index+1),t)
                if target_index==0:result["tp1_hit"]=True
                if target_index==1:result["tp2_hit"]=True
                target_index+=1
            if remaining==0:result["status"]="CLOSED_TARGET"
        favorable=max(D(0),sign*((b.h if rule.side=="long" else b.l)-entry)/risk)
        adverse=max(D(0),-sign*((b.l if rule.side=="long" else b.h)-entry)/risk)
        mfe_hi=max(mfe_hi,favorable);mae_hi=max(mae_hi,adverse)
        if remaining==0:
            endpoint=sign*(last_raw-entry)/risk
            mfe_lo=max(before_mfe,endpoint,D(0));mae_lo=max(before_mae,-endpoint,D(0))
            result["exit_at"]=b.end_ms;break
        # Complete bars are known before a later stop update becomes effective.
        if t==entry_t and intrabar_limit:
            endpoint=sign*(b.c-entry)/risk
            mfe_lo=max(mfe_lo,endpoint,D(0));mae_lo=max(mae_lo,-endpoint,D(0))
        else:
            mfe_lo=max(mfe_lo,favorable);mae_lo=max(mae_lo,adverse)
        next_stop=stop
        if rule.break_even_after_tp1 and result["tp1_hit"]:
            be=net_break_even(efill,remaining,cash,rule.side)
            next_stop=max(next_stop,be) if rule.side=="long" else min(next_stop,be)
        if rule.trailing_distance is not None:
            candidate=b.h-rule.trailing_distance if rule.side=="long" else b.l+rule.trailing_distance
            next_stop=max(next_stop,candidate) if rule.side=="long" else min(next_stop,candidate)
        if next_stop!=stop:
            tighten(rule.side,stop,next_stop)
            result["trace"].append(dict(kind="STOP_UPDATE_AFTER_CLOSE",known_at=b.end_ms,effective_at=b.end_ms,
                                        previous_stop=str(stop),new_stop=str(next_stop)))
            stop=next_stop
        if t+H==horizon:
            last_raw=exit_part(b.c,remaining,"HOLDING_EXPIRY",t)
            result.update(status="CLOSED_HOLDING_EXPIRY",exit_at=b.end_ms)
    exfund=gross-fees
    result.update(net_ex_funding=str(exfund),net_all_in=str(cash) if result["funding_status"] in ("KNOWN","NOT_APPLICABLE") else None,
                  net_R=str(exfund/net_risk),funding_cash=str(funding_cash) if result["funding_status"] in ("KNOWN","NOT_APPLICABLE") else None,
                  mfe_R=str(mfe_lo) if mfe_lo==mfe_hi else None,mae_R=str(mae_lo) if mae_lo==mae_hi else None,
                  mfe_lower_R=str(mfe_lo),mfe_upper_R=str(mfe_hi),mae_lower_R=str(mae_lo),mae_upper_R=str(mae_hi),
                  exit_time_precision="1H interval end; intrabar execution time unknown",net_R_scope="EX_FUNDING")
    if result["stop_hit"]:
        target_end=entry_t+direction_horizon_hours*H
        path=[bytime.get(t) for t in range(entry_t,target_end,H)]
        if all(b is not None and b.end_ms<=asof for b in path):
            result["direction_correct_but_stopped"]=sign*(path[-1].c-entry)>0
    return result
