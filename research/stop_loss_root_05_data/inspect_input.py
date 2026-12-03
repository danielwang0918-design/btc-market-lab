"""Inspect the unmodified user research archive in GitHub Actions, never execute its code."""
import csv,io,json,zipfile,os
from pathlib import Path
from datetime import datetime,timezone
from research_core.data import sha
from research_core.audit import write_json
ROOT=Path(__file__).resolve().parent

def inspect(out):
    out.mkdir(parents=True,exist_ok=True)
    raw=(ROOT/"inputs/STOP-LOSS-ROOT-05-PRECHECK.zip").read_bytes()
    members=[]
    print("INPUT_ZIP",len(raw),sha(raw),flush=True)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if len(z.infolist())>100 or len(set(z.namelist()))!=len(z.namelist()) or sum(x.file_size for x in z.infolist())>20_000_000 or z.testzip() is not None:
            raise ValueError("Input archive integrity/size")
        for info in z.infolist():
            if info.is_dir():continue
            name=info.filename
            if name.startswith("/") or ".." in Path(name).parts:raise ValueError("Unsafe member path")
            payload=z.read(name);record=dict(path=name,bytes=len(payload),sha256=sha(payload))
            dest=out/"input_members"/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(payload)
            if name.endswith(".csv"):
                rows=list(csv.DictReader(io.StringIO(payload.decode("utf-8-sig"))))
                record.update(rows=len(rows),header=list(rows[0]) if rows else [],first=rows[:2],last=rows[-1:] if rows else [])
                print("INPUT_CSV",json.dumps(record,ensure_ascii=False),flush=True)
            else:
                print("INPUT_FILE",json.dumps(record,ensure_ascii=False),flush=True)
                if name.endswith((".py",".md",".json",".txt")):print("INPUT_TEXT",name,"\n"+payload.decode("utf-8")[:28000],flush=True)
            members.append(record)
    result=dict(status="INPUT_INSPECTED",input_zip_sha256=sha(raw),input_zip_bytes=len(raw),members=members,
                received_at=datetime.now(timezone.utc).isoformat(),source_chat="6b0fc5d6-88dc-83ee-97f8-3f175f9113e5",
                historical_retrieval=True,prospective_registration_claim=False,market_data_downloaded=False,
                github_run_id=os.environ.get("GITHUB_RUN_ID"),commit=os.environ.get("GITHUB_SHA"))
    write_json(out/"input_inventory.json",result)
    (out/"STOP-LOSS-ROOT-05-PRECHECK.zip").write_bytes(raw)
    print("INPUT_AUDIT",json.dumps(result,ensure_ascii=False),flush=True)
    return result

if __name__=="__main__":inspect(Path("output"))
