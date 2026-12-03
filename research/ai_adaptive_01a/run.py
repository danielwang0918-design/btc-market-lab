"""Source audit phase; no prediction or future return calculation."""
import argparse
from pathlib import Path
import sys
from .audit import audit, write_json

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--legacy",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--phase",choices=("audit","research"),default="audit")
    p.add_argument("--audit-run-id",default="")
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,str(a.legacy.resolve()))
    frames,report=audit(a.archive,a.legacy,a.out)
    if a.phase=="research":
        raise ValueError("research runner not yet installed; audit only")
    write_json(a.out/"phase_result.json",dict(phase="audit",status="PASS",market_performance_computed=False,
               original_model_status=report["original_model_status"]))
    print("PHASE audit PASS; historical predictions not computed")

if __name__=="__main__":main()
