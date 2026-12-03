"""Single frozen K100 probability experiment; no strategy, execution or optimization."""
import bisect
from datetime import datetime
import math
import numpy as np
from .audit import DAY, H, FRAMES, load_protocol

FEATURES = [name+"_"+frame for frame in ("1h","4h","1d") for name in
            ("MA200_distance_ATR","MA200_slope20_ATR","ATR_fraction","ATR_change20","RVOL20","ER20")]
CLASSES=("down","near_flat","up")

def ms(text):
    return int(datetime.fromisoformat(text.replace("Z","+00:00")).timestamp()*1000)

def split_bounds():
    return {key:tuple(map(ms,value)) for key,value in load_protocol()["splits"].items()}

def class_label(r):
    return 0 if r < -0.003 else 2 if r > 0.003 else 1

def probabilities(labels):
    y=np.asarray(labels,dtype=int)
    if not len(y):return None
    return np.bincount(y,minlength=3).astype(float)/len(y)

def select_library(rows, query_t):
    # Strict maturity removes a just-closing target and ensures no future/same-time label use.
    return [r for r in rows if r["split"]=="train" and r["feature_status"]=="complete"
            and r["label_status"]=="known" and r["label_end_ms"]<query_t]

def knn(library, query, k=100):
    if k!=100:raise ValueError("K is frozen at 100")
    if len(library)<k:return None
    x=np.asarray([r["x"] for r in library],dtype=float)
    q=np.asarray(query["x"],dtype=float)
    if x.shape[1]!=len(FEATURES) or not np.isfinite(x).all() or not np.isfinite(q).all():
        raise ValueError("missing/nonfinite KNN feature")
    center=x.mean(axis=0);scale=x.std(axis=0,ddof=0)
    scale=np.where(scale==0,1.0,scale)
    distances=np.sqrt(np.sum(((x-q)/scale)**2,axis=1))
    order=np.lexsort((np.asarray([r["t_ms"] for r in library]),distances))[:k]
    picked=[library[int(i)] for i in order]
    # Enforce complete, disjoint label horizons among neighbors; temporal dependence still remains.
    ordered=sorted(picked,key=lambda r:r["t_ms"])
    if any(a["label_end_ms"]>b["t_ms"] for a,b in zip(ordered,ordered[1:])):
        raise ValueError("neighbor future-label windows overlap")
    return dict(p=probabilities([r["label"] for r in picked]).tolist(),
                mean_distance=float(distances[order].mean()/math.sqrt(len(FEATURES))),
                neighbors=picked,distances=(distances[order]/math.sqrt(len(FEATURES))).tolist(),
                center=center.tolist(),scale=scale.tolist())

def forecast(rows, query):
    if query["feature_status"]!="complete":return {"status":"missing_features"}
    library=select_library(rows,query["t_ms"])
    if len(library)<100:return {"status":"insufficient_mature_train_library","library_n":len(library)}
    c=knn(library,query)
    matched=[r["label"] for r in library if r["MA_4h"]==query["MA_4h"]]
    return dict(status="predicted",A=probabilities([r["label"] for r in library]).tolist(),
                B=None if not matched else probabilities(matched).tolist(),B_n=len(matched),
                C=c["p"],distance=c["mean_distance"],library_n=len(library),
                library_first_ms=library[0]["t_ms"],library_last_label_ms=max(r["label_end_ms"] for r in library),
                center=c["center"],scale=c["scale"],neighbors=c["neighbors"],distances=c["distances"])

def features_at(book,t):
    old=book.at(t)
    result={k:v for k,v in old.items() if not isinstance(v,(__import__("decimal").Decimal,))}
    x=[];reasons=[]
    for frame in ("1h","4h","1d"):
        source=book.frames[frame]
        p=bisect.bisect_right(source.times,t-source.step)-1
        ref=old.get("reference_close_ms_"+frame)
        if p<0 or ref is None or ref>t or ref!=t//source.step*source.step:
            reasons.append(frame+":stale_or_missing_reference")
            continue
        atr=old.get("ATR14_"+frame)
        st=source.starts[p]
        if p-st<219 or atr is None or atr<=0:
            reasons.append(frame+":insufficient_contiguous_history")
            continue
        close=float(source.bars[p].c)
        ma=source.reg.ma(p);lag=source.reg.ma(p-20)
        vals=[(close-ma)/atr,(ma-lag)/atr,atr/close,
              old.get("ATR_change_ratio_"+frame),old.get("rvol_"+frame),old.get("ER20_"+frame)]
        if any(v is None or not math.isfinite(float(v)) for v in vals):
            reasons.append(frame+":missing_numeric_feature")
            continue
        x.extend(map(float,vals))
        result["body_ratio_"+frame]=float(source.bars[p].body_ratio)
    complete=not reasons and len(x)==len(FEATURES)
    return dict(**result,x=x if complete else None,feature_status="complete" if complete else "unavailable",
                feature_exclusion="|".join(reasons))

def target_at(hour_bars,t,end):
    if t+DAY>=end:return {"label_status":"cross_split_purged"}
    if t-H not in hour_bars:return {"label_status":"reference_close_missing"}
    future=[hour_bars.get(t+i*H) for i in range(24)]
    if any(b is None for b in future):return {"label_status":"future_path_gap_or_quarantine"}
    price=float(hour_bars[t-H].c)
    # Use Decimal at the fixed threshold; a binary float cannot move an exact 30bps boundary.
    D=__import__("decimal").Decimal
    ret=future[-1].c/hour_bars[t-H].c-D(1)
    label=0 if ret<D("-.003") else 2 if ret>D(".003") else 1
    return dict(label_status="known",label=label,return_24h_pct=float(ret*100),
                mfe_24h_pct=max(0.0,(max(float(b.h) for b in future)/price-1)*100),
                mae_24h_pct=max(0.0,(1-min(float(b.l) for b in future)/price)*100))

def build_dataset(frames):
    import p1_candlestick_research as core
    from p1_08a_diagnostics import FeatureBook
    bars={frame:[core.Candle(int(r["open_time"]),*[r[k] for k in ("open","high","low","close","volume")])
                 for r in rows] for frame,rows in frames.items()}
    book=FeatureBook(bars)
    hourly={b.open_ms:b for b in bars["1h"]}
    rows=[]
    for split,(start,end) in split_bounds().items():
        for t in range(start,end,DAY):
            feature=features_at(book,t)
            label=target_at(hourly,t,end)
            rows.append(dict(t_ms=t,split=split,label_end_ms=t+DAY,**feature,**label))
    return rows
