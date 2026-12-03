"""Read-only reconciliation of completed predictions, never a model rerun."""
import csv,io,json,subprocess,zipfile
import numpy as np
from .audit import REPO,sha,write_json
from .model import FEATURES
from .report import render

def verify(out):
    artifact=15699142175
    expected_sha="c85d66327a732944a1c0b3991809b44ab2a323db48cc620260f54cf8fea2dcf8"
    data=subprocess.check_output(["gh","api",f"repos/{REPO}/actions/artifacts/{artifact}/zip"])
    if sha(data)!=expected_sha:raise ValueError("research artifact SHA mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        manifest=json.loads(z.read("SHA256SUMS.json"))
        if {i.filename for i in z.infolist() if not i.is_dir()}!=set(manifest)|{"SHA256SUMS.json"}:raise ValueError("unmanifested output")
        for name,h in manifest.items():
            if sha(z.read(name))!=h:raise ValueError("output SHA mismatch: "+name)
        def rows(name):return list(csv.DictReader(io.StringIO(z.read(name).decode("utf-8-sig"))))
        states=rows("market_states.csv");state={int(r["t_ms"]):r for r in states}
        labels={int(r["t_ms"]):r for r in rows("future_labels.csv")}
        preds=rows("predictions.csv");neighbors={}
        for n in rows("neighbors.csv"):neighbors.setdefault(int(n["query_ms"]),[]).append(n)
        scalers={int(r["t_ms"]):r for r in json.loads(z.read("scalers.json"))["records"]}
        result=json.loads(z.read("research_result.json"));audit=json.loads(z.read("audit_manifest.json"))
        if sha(z.read("protocol.json"))!=result["method_sha256"]:raise ValueError("method identity")
        train=[r for r in states if r["split"]=="train" and r["feature_status"]=="complete" and labels[int(r["t_ms"])]["label_status"]=="known"]
        reconciled=paired=0;summary={}
        for p in preds:
            if p["forecast_status"]!="predicted":continue
            t=int(p["t_ms"]);q=state[t]
            pool=[r for r in train if int(labels[int(r["t_ms"])]["label_end_ms"])<t]
            if any(int(q["reference_close_ms_"+tf])>t for tf in ("1h","4h","1d")):raise ValueError("future feature")
            x=np.asarray([[float(r[k]) for k in FEATURES] for r in pool])
            query=np.asarray([float(q[k]) for k in FEATURES])
            center=x.mean(0);scale=x.std(0);scale[scale==0]=1
            np.testing.assert_allclose(center,scalers[t]["mean"],rtol=1e-12,atol=1e-12)
            np.testing.assert_allclose(scale,scalers[t]["scale"],rtol=1e-12,atol=1e-12)
            d=np.linalg.norm((x-query)/scale,axis=1);times=np.asarray([int(r["t_ms"]) for r in pool])
            chosen=np.lexsort((times,d))[:100];ns=sorted(neighbors[t],key=lambda r:int(r["rank"]))
            if len(ns)!=100 or [int(n["neighbor_ms"]) for n in ns]!=times[chosen].tolist():raise ValueError("neighbor mismatch")
            if any(n["neighbor_split"]!="train" or int(n["neighbor_label_end_ms"])>=t for n in ns):raise ValueError("unmatured/non-Train neighbor")
            y=np.asarray([int(labels[int(r["t_ms"])]["label"]) for r in pool])
            same=[i for i,r in enumerate(pool) if r["MA_4h"]==q["MA_4h"]]
            expected={"A":np.bincount(y,minlength=3)/len(y),"B":np.bincount(y[same],minlength=3)/len(same) if same else None,"C":np.bincount(y[chosen],minlength=3)/100}
            for model,value in expected.items():
                got=json.loads(p["p_"+model]) if p["p_"+model] else None
                if value is None:
                    if got is not None:raise ValueError("fabricated probability")
                else:np.testing.assert_allclose(value,got,rtol=0,atol=1e-12)
            if p["paired"]=="True":
                paired+=1
                for model in ("A","B","C"):
                    prob=json.loads(p["p_"+model]);loss=sum((prob[j]-int(int(p["label"])==j))**2 for j in range(3))
                    summary.setdefault((p["split"],model),[]).append(loss)
            reconciled+=1
        for (split,model),values in summary.items():
            stored=next(r for r in result["results"]["metrics"] if r["split"]==split and r["model"]==model)
            if len(values)!=stored["n_paired_evaluated"] or abs(float(np.mean(values))-stored["mean_brier"])>1e-12:raise ValueError("Brier/count mismatch")
        text=render(result,audit);(out/"REPORT_ZH_TW.md").write_text(text,encoding="utf-8")
        for name in ("confidence.csv","metrics.csv","sample_census.json","excursions.csv","model_recovery.json","research_catalog.csv","research_catalog.json","protocol.json"):
            (out/name).write_bytes(z.read(name))
        record=dict(status="PASS",source_run_id=47065254531,source_artifact_id=artifact,source_artifact_sha256=sha(data),
                    files_sha256_verified=len(manifest),predictions_reconciled=reconciled,neighbor_rows_verified=reconciled*100,
                    paired_brier_rows_reconciled=paired,new_forecasts=0,new_model_fits=0,new_parameter_searches=0)
        write_json(out/"verification.json",record)
        write_json(out/"SHA256SUMS.json",{p.name:sha(p.read_bytes()) for p in out.iterdir() if p.is_file()})
        print("VERIFICATION",json.dumps(record),flush=True)
        print("CONFIDENCE",json.dumps([r for r in result["results"]["confidence"] if r["model"]=="C"]),flush=True)
        print("EXCURSIONS",json.dumps(result["excursions"]),flush=True)
        print("ECE",json.dumps(result["results"]["ece"]),flush=True)
        if __import__("os").environ.get("GITHUB_STEP_SUMMARY"):
            with open(__import__("os").environ["GITHUB_STEP_SUMMARY"],"a") as s:s.write(text)
