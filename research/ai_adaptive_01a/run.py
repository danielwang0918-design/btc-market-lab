"""Separate audit and historical phases; immutable method and source gate before outcomes."""
import argparse
from collections import Counter
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
import zipfile
import numpy as np
from .audit import ROOT, REPO, DAY, H, audit, sha, write_json, write_csv

AUDIT_RUN="47063924606"
AUDIT_ARTIFACT=15698087058
AUDIT_ZIP_SHA="9d69ce8678a6ddc8348813599781c3ef7277a0c88694fdf1166a0c67f90b7881"
METHOD_SHA="d26b6f610b1cfe613eaf70e09c69261bcd115adbc79594b2cf65a21208c204b0"

def verify_prior(run_id,out):
    if run_id!=AUDIT_RUN:raise ValueError("require the previously completed original source-audit Run")
    data=subprocess.check_output(["gh","api",f"repos/{REPO}/actions/artifacts/{AUDIT_ARTIFACT}/zip"])
    if sha(data)!=AUDIT_ZIP_SHA:raise ValueError("prior audit artifact SHA mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        old=json.loads(z.read("audit_manifest.json"))
        phase=json.loads(z.read("phase_result.json"))
    if old["status"]!="PASS" or phase["market_performance_computed"] is not False:
        raise ValueError("source audit did not precede historical outcomes")
    if old["method_sha256"]!=METHOD_SHA or sha((ROOT/"protocol.json").read_bytes())!=METHOD_SHA:
        raise ValueError("frozen research definition changed")
    write_json(out/"prior_audit_gate.json",dict(run_id=run_id,artifact_id=AUDIT_ARTIFACT,
               artifact_sha256=sha(data),method_sha256=METHOD_SHA,passed=True))
    return old

def unit_tests(out):
    stream=io.StringIO()
    suite=unittest.defaultTestLoader.discover(".",pattern="test_ai_adaptive_01a.py")
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    (out/"tests.log").write_text(stream.getvalue())
    print(stream.getvalue(),flush=True)
    record=dict(run=result.testsRun,failures=len(result.failures),errors=len(result.errors),
                skipped=len(result.skipped),success=result.wasSuccessful(),synthetic_tests_not_market_evidence=True)
    write_json(out/"tests.json",record)
    if result.testsRun<17 or not result.wasSuccessful():raise ValueError("research safety tests missing or failed")
    return record

def package(out):
    for path in ROOT.glob("*.py"):shutil.copyfile(path,out/path.name)
    for name in ("protocol.json","research_catalog.json","README_ZH_TW.md"):
        shutil.copyfile(ROOT/name,out/name)
    write_csv(out/"research_catalog.csv",json.loads((ROOT/"research_catalog.json").read_bytes()))
    manifest={p.relative_to(out).as_posix():sha(p.read_bytes()) for p in sorted(out.rglob("*"))
              if p.is_file() and p.name!="SHA256SUMS.json"}
    write_json(out/"SHA256SUMS.json",manifest)

def research(frames,out,source,tests):
    from .model import build_dataset, forecast, FEATURES, CLASSES, split_bounds
    from .statistics import brier, score, overlap
    points=build_dataset(frames)
    feature_rows=[];label_rows=[];census=[];neighbors=[];scalers=[]
    # Predictions use known input features only. Future label availability affects evaluation, never forecast admission.
    for point in points:
        feature_rows.append({k:v for k,v in point.items() if k not in
            ("label","label_status","label_end_ms","return_24h_pct","mfe_24h_pct","mae_24h_pct","x")})
        feature_rows[-1].update(dict(zip(FEATURES,point["x"] or [None]*len(FEATURES))))
        label_rows.append({k:point.get(k) for k in ("t_ms","split","label_end_ms","label_status","label",
                                                   "return_24h_pct","mfe_24h_pct","mae_24h_pct")})
        pred=forecast(points,point)
        row={k:point.get(k) for k in ("t_ms","split","label_end_ms","label_status","label","feature_status",
                                      "feature_exclusion","MA_4h","ATR_level_4h","volatility_change_4h",
                                      "return_24h_pct","mfe_24h_pct","mae_24h_pct")}
        row["forecast_status"]=pred["status"]
        for model in ("A","B","C"):row["p_"+model]=pred.get(model)
        row["paired"]=pred["status"]=="predicted" and pred["B"] is not None and point["label_status"]=="known"
        if pred["status"]=="predicted":
            row.update(distance=pred["distance"],library_n=pred["library_n"],trend_library_n=pred["B_n"],
                       library_last_label_ms=pred["library_last_label_ms"])
            if not pred["library_last_label_ms"]<point["t_ms"]:raise ValueError("future library label")
            scalers.append(dict(t_ms=point["t_ms"],split=point["split"],n=pred["library_n"],
                                last_label_ms=pred["library_last_label_ms"],mean=pred["center"],scale=pred["scale"]))
            for rank,(neighbor,distance) in enumerate(zip(pred["neighbors"],pred["distances"]),1):
                neighbors.append(dict(query_ms=point["t_ms"],query_split=point["split"],rank=rank,
                                      neighbor_ms=neighbor["t_ms"],neighbor_split=neighbor["split"],
                                      neighbor_label_end_ms=neighbor["label_end_ms"],label=neighbor["label"],
                                      rms_standardized_distance=distance))
            if row["paired"]:
                for model in ("A","B","C"):
                    row["brier_"+model]=brier(row["p_"+model],point["label"])
                    row["error_"+model]=int(int(np.argmax(row["p_"+model]))!=point["label"])
        census.append(row)
    train_dist=[r["distance"] for r in census if r["split"]=="train" and "distance" in r]
    if not train_dist:raise ValueError("no Train similarity distribution")
    cuts=np.quantile(train_dist,[1/3,2/3]).tolist()
    for r in census:
        if "distance" in r:
            r["similarity_group"]="high_similarity" if r["distance"]<=cuts[0] else "medium_similarity" if r["distance"]<=cuts[1] else "low_similarity"
    outputs=score(census,census)
    write_csv(out/"market_states.csv",feature_rows)
    write_csv(out/"future_labels.csv",label_rows)
    write_csv(out/"predictions.csv",[{**r,**{k:json.dumps(v) for k,v in r.items() if isinstance(v,list)}} for r in census])
    write_csv(out/"neighbors.csv",neighbors)
    write_json(out/"scalers.json",dict(feature_order=FEATURES,records=scalers))
    for key,values in outputs.items():write_csv(out/(key+".csv"),values)
    counts=[];excursions=[]
    for split in split_bounds():
        group=[r for r in census if r["split"]==split]
        known=[r for r in group if r["label_status"]=="known"]
        counts.append(dict(split=split,candidates=len(group),complete_features=sum(r["feature_status"]=="complete" for r in group),
                    known_labels=len(known),paired_evaluated=sum(r["paired"] for r in group),
                    feature_exclusions=dict(Counter(r["feature_exclusion"] for r in group if r.get("feature_exclusion"))),
                    label_status=dict(Counter(r["label_status"] for r in group)),
                    forecast_status=dict(Counter(r["forecast_status"] for r in group)),
                    classes=dict(Counter(CLASSES[r["label"]] for r in known)),**overlap(known)))
        for metric in ("mfe_24h_pct","mae_24h_pct"):
            values=[r[metric] for r in known]
            excursions.append(dict(split=split,metric=metric,n=len(values),**{
                "q"+str(q):float(np.quantile(values,q/100)) if values else None for q in (10,25,50,75,90,95)}))
    write_json(out/"sample_census.json",counts)
    write_csv(out/"excursions.csv",excursions)
    # Direct real-data prefix check: the same frozen legacy feature functions must agree without later bars.
    from p1_08a_diagnostics import FeatureBook
    import p1_candlestick_research as core
    from .model import features_at
    checks=[]
    for text in ("2021-01-01T00:00:00Z","2023-01-01T00:00:00Z","2025-01-01T00:00:00Z"):
        from .model import ms
        t=ms(text)
        prefix={frame:[core.Candle(int(r["open_time"]),*[r[k] for k in ("open","high","low","close","volume")])
                       for r in rs if int(r["open_time"])+{"1h":H,"4h":4*H,"1d":DAY}[frame]<=t]
                for frame,rs in frames.items()}
        got=features_at(FeatureBook(prefix),t)
        expected=next(r for r in points if r["t_ms"]==t)
        if got["feature_status"]!=expected["feature_status"]:raise ValueError("real prefix status drift")
        same=got["x"] is None and expected["x"] is None or np.allclose(got["x"],expected["x"],rtol=0,atol=1e-10)
        if not same:raise ValueError("real prefix feature drift")
        checks.append(dict(cutoff_ms=t,passed=True,features=18))
    write_json(out/"real_prefix_checks.json",checks)
    accepted=True
    for split in ("validation","opened_test"):
        for model in ("C-A","C-B"):
            item=next(r for r in outputs["metrics"] if r["split"]==split and r["model"]==model)
            if item["mean_brier"] is None or item["mean_brier"]>=0 or item["high95"] is None or item["high95"]>=0:accepted=False
    result=dict(task="AI-ADAPTIVE-01A",status="COMPLETED_EXPLORATORY_COMPARISON",
                original_model_status=source["original_model_status"],deduplication_status="REVISE_MISSING_ORIGINAL_PACKAGES",
                incremental_value_criterion_passed=accepted,method_sha256=METHOD_SHA,
                archive_sha256=source["archive_sha256"],github_run_id=os.environ.get("GITHUB_RUN_ID"),
                commit=os.environ.get("GITHUB_SHA"),tests=tests,census=counts,results=outputs,
                excursions=excursions,similarity_thresholds_train_only=cuts,prefix_checks=checks,
                true_new_OOS=False,parameter_searches=0,strategy_replays=0)
    write_json(out/"research_result.json",result)
    from .report import render
    (out/"REPORT_ZH_TW.md").write_text(render(result,source),encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as summary:summary.write(render(result,source))
    print("RESULT",json.dumps({k:result[k] for k in ("status","commit","tests","method_sha256","census","incremental_value_criterion_passed")}),flush=True)
    print("METRICS",json.dumps(outputs["metrics"]),flush=True)
    print("SIMILARITY",json.dumps(outputs["similarity_dependence"]),flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--legacy",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--phase",choices=("audit","research","verify"),default="audit")
    p.add_argument("--audit-run-id",default="")
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    if a.phase=="verify":
        from .verify import verify
        verify(a.out)
        return
    sys.path.insert(0,str(a.legacy.resolve()))
    if a.phase=="research":verify_prior(a.audit_run_id,a.out)
    tests=unit_tests(a.out) if a.phase=="research" else None
    frames,source=audit(a.archive,a.legacy,a.out)
    if a.phase=="research":
        research(frames,a.out,source,tests)
    else:
        write_json(a.out/"phase_result.json",dict(phase="audit",status="PASS",market_performance_computed=False,
                   original_model_status=source["original_model_status"]))
        print("PHASE audit PASS; historical predictions not computed")
    package(a.out)

if __name__=="__main__":main()
