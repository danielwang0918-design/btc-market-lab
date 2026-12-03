"""Replayable Market Evidence Ledger using the existing journal's atomic storage.

The P1-08C payload schema is intentionally unchanged. This subclass reuses its
locking, fsync, no-replace commits, writer clock and canonical hash envelope,
and adds a separate eight-timeframe evidence schema. No external notarization.
"""
from copy import deepcopy
import json,uuid
from pathlib import Path
from p1_08c_registry import Registry,canonical,system_ms,timestamp,VERSION
from prospective_validation import sha_bytes,sha_file
from .data import FRAMES

KINDS=("headers","events","hypotheses","judgments","paths","outcomes","reviews")
MODES=("synthetic_test","historical_replay","prospective_simulation")
EVIDENCE_REQUIREMENTS=("raw_source_integrity","large_sample_controls","success_and_failure_cases",
    "unfilled_missed_and_correct_but_stopped_cases","causal_confirmation_availability",
    "forward_simulation_and_review","limitations_and_negative_evidence")

class EvidenceLedger(Registry):
    @classmethod
    def create(cls,root,*,mode,clock=None):
        if mode not in MODES or clock is not None and mode!="synthetic_test":raise ValueError("Real modes use writer wall clock")
        r=cls(root,clock=clock)
        if r.root.exists() and any(r.root.iterdir()):raise ValueError("Cannot reinitialize ledger")
        r.root.mkdir(parents=True,exist_ok=True)
        for kind in KINDS:(r.root/kind).mkdir()
        payload=dict(registry_id=str(uuid.uuid4()),mode=mode,semantic_version="market-evidence-ledger-v1",
                     writer_code_sha256=sha_file(Path(__file__)),storage_code_sha256=sha_file(Path(__import__("p1_08c_registry").__file__)),
                     timeframes=list(FRAMES),external_timestamp_attestation=False,market_edge_claim=False)
        r._commit("headers",payload,r._now(),[])
        return r

    def _now(self):
        now=super()._now()
        if getattr(self,"_seal_before",None) is not None and now>=self._seal_before:
            raise ValueError("Observation began before local atomic sealing")
        return now

    def _validate(self,kind,p,now,records,mode):
        if not isinstance(p,dict):raise ValueError("Dictionary payload required")
        prior={r["record_sha256"]:r for r in records}
        def ref(key,expected):
            r=prior.get(p.get(key))
            if r is None or r["kind"]!=expected:raise ValueError("Missing or wrong-kind reference: "+key)
            return r
        if kind=="events":
            required={"market_event_id","symbol","timeframe","event_at","available_at","source_data_hash","source_refs","availability_basis","data_mode"}
            if set(p)!=required or p["timeframe"] not in FRAMES or not p["source_refs"]:raise ValueError("Event schema")
            if not p["event_at"]<=p["available_at"]<=now:raise ValueError("Future/unavailable event")
            if mode!="synthetic_test" and p["data_mode"] not in ("real_historical","real_prospective"):raise ValueError("Synthetic cannot become real evidence")
            if mode=="prospective_simulation" and (p["data_mode"]!="real_prospective" or p["availability_basis"]!="recorded_receipt"):
                raise ValueError("Historical close proxy is not a forward receipt")
            if len(p["source_data_hash"])!=64:raise ValueError("Source SHA256 required")
            if any(r["kind"]=="events" and r["payload"]["market_event_id"]==p["market_event_id"] for r in records):raise ValueError("Duplicate event")
        elif kind=="hypotheses":
            if set(p)!={"hypothesis_id","parameters_hash","definition","frozen_at"} or p["frozen_at"]>now:raise ValueError("Hypothesis schema/time")
            if sha_bytes(canonical(p["definition"]))!=p["parameters_hash"]:raise ValueError("Definition hash mismatch")
            if any(r["kind"]=="hypotheses" and r["payload"]["hypothesis_id"]==p["hypothesis_id"] for r in records):raise ValueError("Hypothesis is immutable")
        elif kind=="judgments":
            required={"event_ref","hypothesis_ref","judgment","information_cutoff","observation_start","decision_at"}
            if set(p)!=required:raise ValueError("Judgment schema")
            event=ref("event_ref","events");hyp=ref("hypothesis_ref","hypotheses")
            if not event["payload"]["available_at"]<=p["information_cutoff"]<=p["decision_at"]<p["observation_start"]:
                raise ValueError("Future evidence or retroactive decision")
            if p["decision_at"]>now or mode=="prospective_simulation" and p["decision_at"]<hyp["payload"]["frozen_at"]:raise ValueError("Decision before prospective freeze/after writer time")
            if mode=="prospective_simulation" and (p["decision_at"]!=now or p["observation_start"]<=now):raise ValueError("Forward judgments cannot be backdated")
            if any(r["kind"]=="judgments" and all(r["payload"][k]==p[k] for k in ("event_ref","hypothesis_ref")) for r in records):
                raise ValueError("Original judgment immutable; append review instead")
        elif kind=="paths":
            if set(p)!={"judgment_ref","bars","source_data_hash","data_mode"}:raise ValueError("Path schema")
            judgment=ref("judgment_ref","judgments")["payload"]
            if not p["bars"] or any(b["open_ms"]<judgment["observation_start"] or b["end_ms"]>now or b["end_ms"]<=b["open_ms"] for b in p["bars"]):
                raise ValueError("Unmatured or pre-judgment path")
            if any(a["end_ms"]!=b["open_ms"] for a,b in zip(p["bars"],p["bars"][1:])):raise ValueError("Path gap/overlap")
            from .data import Bar
            from decimal import Decimal
            symbol=prior[judgment["event_ref"]]["payload"]["symbol"]
            for b in p["bars"]:
                bar=Bar(b["symbol"],b["timeframe"],b["open_ms"],b["end_ms"],*[Decimal(b[k]) for k in ("o","h","l","c","v")],
                        b["available_at"],tuple(json.loads(b["source_refs_json"])),b["venue"],b["product"],b["availability_basis"],b["data_mode"])
                if bar.symbol!=symbol or bar.timeframe!="1H" or bar.available_at>now or bar.content_hash!=b["bar_hash"]:
                    raise ValueError("Path source identity/unavailable data mismatch")
                if mode!="synthetic_test" and bar.data_mode not in ("real_historical","real_prospective"):raise ValueError("Synthetic price path")
            if sha_bytes(canonical(p["bars"]))!=p["source_data_hash"]:raise ValueError("Path data hash mismatch")
            if mode!="synthetic_test" and p["data_mode"] not in ("real_historical","real_prospective"):raise ValueError("Synthetic path is not market evidence")
        elif kind=="outcomes":
            if set(p)!={"judgment_ref","path_ref","status","result","limitations"}:raise ValueError("Outcome schema")
            ref("judgment_ref","judgments");path=ref("path_ref","paths")
            if path["payload"]["judgment_ref"]!=p["judgment_ref"]:raise ValueError("Wrong judgment path")
            if p["status"] not in ("KNOWN","UNKNOWN","BLOCKED"):raise ValueError("Explicit outcome status")
            if p["status"]=="KNOWN" and p["result"] is None:raise ValueError("Known outcome needs result")
            if any(r["kind"]=="outcomes" and r["payload"]["judgment_ref"]==p["judgment_ref"] for r in records):raise ValueError("Original outcome immutable")
        elif kind=="reviews":
            if set(p)!={"judgment_ref","outcome_ref","review","limitations"}:raise ValueError("Review schema")
            ref("judgment_ref","judgments");outcome=ref("outcome_ref","outcomes")
            if outcome["payload"]["judgment_ref"]!=p["judgment_ref"]:raise ValueError("Wrong reviewed outcome")
        else:raise ValueError("Unknown record kind")
        return deepcopy(p)

    def _records(self):
        if self.root.is_symlink() or {p.name for p in self.root.iterdir()}-set(KINDS)-{".write-lock"}:raise ValueError("Unexpected ledger root")
        records=[]
        for kind in KINDS:
            folder=self.root/kind
            if not folder.is_dir() or folder.is_symlink():raise ValueError("Invalid ledger folder")
            for file in folder.iterdir():
                if file.is_symlink() or not file.is_file():raise ValueError("Invalid record file")
                raw=file.read_bytes();r=json.loads(raw)
                if set(r)!={"version","registry_id","sequence","kind","recorded_at","previous_sha256","payload","record_sha256"}:raise ValueError("Envelope schema")
                if r["kind"]!=kind or file.name!=f'{r["sequence"]:010d}.json':raise ValueError("Record location")
                if canonical(r)+b"\n"!=raw or sha_bytes(canonical({k:v for k,v in r.items() if k!="record_sha256"}))!=r["record_sha256"]:raise ValueError("Ledger tamper")
                records.append(r)
        records.sort(key=lambda r:r["sequence"])
        if not records or records[0]["kind"]!="headers" or sum(r["kind"]=="headers" for r in records)!=1:raise ValueError("One first header required")
        h=records[0]["payload"];mode=h["mode"]
        if mode not in MODES or h["semantic_version"]!="market-evidence-ledger-v1" or h["timeframes"]!=list(FRAMES):raise ValueError("Header contract")
        if self.clock is not None and mode!="synthetic_test":raise ValueError("Injected real clock")
        for i,r in enumerate(records):
            if r["version"]!=VERSION or r["sequence"]!=i+1 or r["registry_id"]!=records[0]["registry_id"] or r["previous_sha256"]!=(records[i-1]["record_sha256"] if i else None):raise ValueError("Broken ledger chain")
            now=timestamp(r["recorded_at"])
            if i:
                if now<timestamp(records[i-1]["recorded_at"]):raise ValueError("Clock rollback")
                self._validate(r["kind"],r["payload"],now,records[:i],mode)
        return records

    def append(self,kind,value):
        with self._writer():
            records=self._records();now=self._now();h=records[0]["payload"]
            if h["writer_code_sha256"]!=sha_file(Path(__file__)) or h["storage_code_sha256"]!=sha_file(Path(__import__("p1_08c_registry").__file__)):
                raise ValueError("Freeze new ledger after code change")
            p=deepcopy(value)
            if kind=="judgments" and h["mode"]=="prospective_simulation":p["decision_at"]=now
            self._validate(kind,p,now,records,h["mode"])
            if kind=="hypotheses" and h["mode"]!="synthetic_test":
                p["frozen_at"]=now
            if kind=="judgments" and h["mode"]=="prospective_simulation":self._seal_before=p["observation_start"]
            try:return self._commit(kind,p,now,records)
            finally:self._seal_before=None

    def verify(self,*,anchor=None):
        records=self._records()
        if anchor is not None:
            n=anchor["sequence"]
            if not 1<=n<=len(records):raise ValueError("Truncated checkpoint")
            r=records[n-1]
            if anchor!=dict(version=VERSION,registry_id=r["registry_id"],sequence=n,record_sha256=r["record_sha256"],recorded_at=r["recorded_at"]):
                raise ValueError("Checkpoint changed")
        return dict(status="PASS",records=len(records),mode=records[0]["payload"]["mode"],market_edge_claim=False,
                    external_timestamp_attestation_verified=False,anchor_consistent=anchor is not None)

def evidence_gate(*,data_mode,evidence):
    if set(evidence)!=set(EVIDENCE_REQUIREMENTS):raise ValueError("Full evidence checklist required")
    missing=[k for k in EVIDENCE_REQUIREMENTS if evidence[k]!="VERIFIED"]
    if data_mode not in ("real_historical","real_prospective"):missing=["REAL_MARKET_DATA"]+missing
    return dict(status="PASS" if not missing else "BLOCKED",missing=missing,
                validated_trading_edge=False,limitation="Completeness gate only; does not certify statistical or economic advantage")
