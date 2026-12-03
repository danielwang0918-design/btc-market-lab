"""Fixed paired calendar-block uncertainty, calibration and dependence diagnostics."""
import math
import numpy as np
from .audit import DAY
from .model import CLASSES, split_bounds

ORIGIN=split_bounds()["train"][0]
BLOCK=28*DAY

def brier(p,y):
    p=np.asarray(p,dtype=float)
    if p.shape!=(3,) or not np.isfinite(p).all() or min(p)<0 or abs(p.sum()-1)>1e-10:
        raise ValueError("invalid class probabilities")
    return float(np.sum((p-np.eye(3)[int(y)])**2))

def interval(values):
    a=np.asarray([x for x in values if math.isfinite(float(x))],dtype=float)
    return dict(low95=float(np.quantile(a,.025)) if len(a) else None,
                high95=float(np.quantile(a,.975)) if len(a) else None,valid_resamples=int(len(a)))

def bootstrap(rows,values,start,end):
    """Paired fixed-calendar nonoverlapping 28-day block bootstrap; empty blocks retained."""
    if not len(rows):return dict(low95=None,high95=None,valid_resamples=0,calendar_blocks=0,nonempty_blocks=0)
    keys=np.arange((start-ORIGIN)//BLOCK,(end-1-ORIGIN)//BLOCK+1)
    where={int(k):i for i,k in enumerate(keys)}
    sums=np.zeros(len(keys));counts=np.zeros(len(keys))
    for r,v in zip(rows,values):
        if not start<=r["t_ms"]<end:raise ValueError("bootstrap row outside split")
        j=where[(r["t_ms"]-ORIGIN)//BLOCK];sums[j]+=v;counts[j]+=1
    weights=np.random.default_rng(808).multinomial(len(keys),np.full(len(keys),1/len(keys)),size=1000)
    denom=weights@counts
    means=np.divide(weights@sums,denom,out=np.full(1000,np.nan),where=denom>0)
    return dict(**interval(means),calendar_blocks=len(keys),nonempty_blocks=int(np.count_nonzero(counts)))

def effective_n(times,losses):
    """Positive-sequence ACF diagnostic, not proof that market observations are independent."""
    n=len(losses)
    if n<3:return float(n)
    mean=float(np.mean(losses));var=float(np.var(losses))
    if var<=0:return float(n)
    bytime=dict(zip(times,losses));total=0.0
    for lag in range(1,min(28,n-1)+1):
        pairs=[(v-mean,bytime[t+lag*DAY]-mean) for t,v in bytime.items() if t+lag*DAY in bytime]
        if len(pairs)<3:break
        rho=float(np.mean([a*b for a,b in pairs])/var)
        if rho<=0:break
        total+=rho
    return max(1.0,min(float(n),n/(1+2*total)))

def ranks(values):
    v=np.asarray(values);order=np.argsort(v,kind="stable");out=np.empty(len(v),float)
    i=0
    while i<len(v):
        j=i+1
        while j<len(v) and v[order[j]]==v[order[i]]:j+=1
        out[order[i:j]]=(i+j-1)/2
        i=j
    return out

def spearman(x,y):
    if len(x)<3 or len(set(x))<2 or len(set(y))<2:return None
    return float(np.corrcoef(ranks(x),ranks(y))[0,1])

def similarity_relation(rows,start,end):
    if not rows:return dict(n=0,rho_distance_error=None,low95=None,high95=None)
    x=[r["distance"] for r in rows];y=[r["error_C"] for r in rows]
    keys=list(range((start-ORIGIN)//BLOCK,(end-1-ORIGIN)//BLOCK+1))
    grouped={k:[] for k in keys}
    for i,r in enumerate(rows):grouped[(r["t_ms"]-ORIGIN)//BLOCK].append(i)
    rng=np.random.default_rng(808);values=[]
    for _ in range(1000):
        ids=[i for k in rng.choice(keys,len(keys),replace=True) for i in grouped[int(k)]]
        rho=spearman([x[i] for i in ids],[y[i] for i in ids])
        if rho is not None:values.append(rho)
    return dict(n=len(rows),rho_distance_error=spearman(x,y),**interval(values),
                interpretation="positive rho is consistent with accuracy worsening as distance increases; descriptive, no causality")

def overlap(rows):
    active=[];pairs=0;affected=set();maximum=0
    for r in sorted(rows,key=lambda r:r["t_ms"]):
        t=r["t_ms"];active=[x for x in active if x[1]>t]
        pairs+=len(active)
        if active:affected.add(t);affected.update(x[0] for x in active)
        active.append((t,r["label_end_ms"]));maximum=max(maximum,len(active))
    return dict(label_window_overlap_pairs=pairs,anchors_with_overlapping_labels=len(affected),
                maximum_concurrent_label_windows=maximum,n_nonoverlapping_labels=len(rows) if pairs==0 else None,
                true_independent_market_trials="unknown; serial dependence remains")

def score(rows,census):
    summary=[];calibration=[];confidence=[];states=[];relations=[]
    for split,(start,end) in split_bounds().items():
        paired=[r for r in rows if r["split"]==split and r.get("paired")]
        n_candidates=sum(r["split"]==split for r in census)
        for model in ("A","B","C"):
            values=[r["brier_"+model] for r in paired]
            accuracy=[1-r["error_"+model] for r in paired]
            own=sum(r["split"]==split and r.get("p_"+model) is not None for r in census)
            row=dict(split=split,model=model,n_candidates=n_candidates,n_predicted=own,n_paired_evaluated=len(paired),
                     prediction_coverage=own/n_candidates if n_candidates else None,
                     mean_brier=float(np.mean(values)) if values else None,
                     accuracy=float(np.mean(accuracy)) if accuracy else None,
                     loss_ESS=effective_n([r["t_ms"] for r in paired],values),
                     **bootstrap(paired,values,start,end))
            summary.append(row)
            for class_id,name in enumerate(CLASSES):
                for bin_id in range(10):
                    chosen=[r for r in paired if min(int(r["p_"+model][class_id]*10),9)==bin_id]
                    calibration.append(dict(split=split,model=model,klass=name,bin=bin_id,n=len(chosen),
                        mean_probability=float(np.mean([r["p_"+model][class_id] for r in chosen])) if chosen else None,
                        observed_rate=float(np.mean([r["label"]==class_id for r in chosen])) if chosen else None))
            edges=[1/3,.4,.5,.6,.7,.8,.9,1.00000001]
            for lo,hi in zip(edges,edges[1:]):
                chosen=[r for r in paired if lo<=max(r["p_"+model])<hi]
                confidence.append(dict(split=split,model=model,confidence_low=lo,confidence_high=hi,n=len(chosen),
                    mean_confidence=float(np.mean([max(r["p_"+model]) for r in chosen])) if chosen else None,
                    accuracy=float(np.mean([1-r["error_"+model] for r in chosen])) if chosen else None))
        for baseline in ("A","B"):
            dif=[r["brier_C"]-r["brier_"+baseline] for r in paired]
            summary.append(dict(split=split,model="C-"+baseline,n_paired_evaluated=len(paired),
                                mean_brier=float(np.mean(dif)) if dif else None,**bootstrap(paired,dif,start,end)))
        relations.append(dict(split=split,**similarity_relation(paired,start,end),**overlap(paired)))
        for feature in ("MA_4h","ATR_level_4h","volatility_change_4h","similarity_group"):
            categories=sorted(set(r[feature] for r in paired))
            for cat in categories:
                chosen=[r for r in paired if r[feature]==cat]
                d=[r["brier_C"]-r["brier_A"] for r in chosen]
                ci=bootstrap(chosen,d,start,end)
                states.append(dict(split=split,feature=feature,state=cat,n=len(chosen),
                    mean_brier_C=float(np.mean([r["brier_C"] for r in chosen])),
                    accuracy_C=float(np.mean([1-r["error_C"] for r in chosen])),
                    delta_C_A=float(np.mean(d)),small_sample=len(chosen)<30 or ci["nonempty_blocks"]<10,**ci))
    ece=[]
    for split in split_bounds():
        for model in ("A","B","C"):
            parts=[r for r in calibration if r["split"]==split and r["model"]==model]
            byclass=[]
            for name in CLASSES:
                cells=[r for r in parts if r["klass"]==name and r["n"]]
                n=sum(r["n"] for r in cells)
                byclass.append(sum(r["n"]*abs(r["mean_probability"]-r["observed_rate"]) for r in cells)/n if n else None)
            ece.append(dict(split=split,model=model,mean_classwise_ECE=float(np.mean(byclass)) if all(v is not None for v in byclass) else None))
    return dict(metrics=summary,calibration=calibration,confidence=confidence,regime_slices=states,
                similarity_dependence=relations,ece=ece)
