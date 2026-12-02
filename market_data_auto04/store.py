"""Append-only observations, transactions, byte verification and portable SQLite backups."""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import uuid

from .common import canonical, digest, now_ms, value_hash

TABLES = ("data_sources", "raw_responses", "market_candles",
          "derivative_snapshots", "collection_runs", "data_quality_issues", "backup_manifest")
CONTENT_TABLES = tuple(t for t in TABLES if t != "backup_manifest")

class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.path), isolation_level=None, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA busy_timeout=10000")
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, 1):
            self.db.close()
            raise ValueError("unsupported database schema")
        self.db.executescript(Path(__file__).with_name("schema.sql").read_text())

    def close(self):
        self.db.close()

    @contextmanager
    def transaction(self):
        if self.db.in_transaction:
            raise RuntimeError("nested transaction forbidden")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def register(self, p):
        row = {k: p[k] for k in ("source_id", "exchange", "symbol", "native_symbol",
               "product_type", "collection_permission", "research_permission",
               "artifact_permission", "units_verified", "profile_sha256")}
        row["native_units_json"] = canonical(p["native_units"])
        row["documentation_json"] = canonical(p["documentation"])
        old = self.db.execute("SELECT profile_sha256 FROM data_sources WHERE source_id=?",
                              (p["source_id"],)).fetchone()
        if old and old[0] != p["profile_sha256"]:
            raise ValueError("source profile changed: use a new versioned source_id")
        if not old:
            self._insert("data_sources", row)

    def start(self, mode, commit="unrecorded", github_run_id=None, parent=None, at=None):
        rid = str(uuid.uuid4())
        self._insert("collection_runs", dict(run_id=rid, github_run_id=github_run_id,
                     code_commit=commit, mode=mode, started_ms=at or now_ms(),
                     status="running", parent_backup_sha256=parent))
        return rid

    def finish(self, rid, status, summary, at=None):
        self.db.execute("UPDATE collection_runs SET finished_ms=?,status=?,summary_json=? WHERE run_id=?",
                        (at or now_ms(), status, canonical(summary), rid))

    def _insert(self, table, row):
        # Column and table names originate only in internal code.
        cols = ",".join(row)
        self.db.execute("INSERT INTO " + table + " (" + cols + ") VALUES (" +
                        ",".join("?" for _ in row) + ")", tuple(row.values()))

    def issue(self, run, code, detail, source=None, raw=None, severity="warning", key=None, at=None):
        self._insert("data_quality_issues", dict(issue_id=str(uuid.uuid4()), run_id=run,
                     source_id=source, raw_id=raw, detected_ms=at or now_ms(), severity=severity,
                     code=code, record_key=key, detail_json=canonical(detail)))

    def raw(self, run, p, receipt, kind):
        mode = self.db.execute("SELECT mode FROM collection_runs WHERE run_id=?", (run,)).fetchone()
        if mode is None or mode[0] != kind:
            raise ValueError("run/data kind mismatch")
        if receipt["received_ms"] < receipt["requested_ms"]:
            raise ValueError("receive clock moved backwards")
        rid = str(uuid.uuid4())
        row = {k: p[k] for k in ("source_id", "exchange", "symbol", "native_symbol", "product_type")}
        row.update(raw_id=rid, run_id=run, native_units_json=canonical(p["native_units"]),
                   data_kind=kind, method=receipt["method"], url=receipt["url"],
                   request_json=canonical(receipt.get("request")),
                   requested_ms=receipt["requested_ms"], received_ms=receipt["received_ms"],
                   http_status=receipt.get("status"),
                   response_headers_json=canonical(receipt.get("headers", {})),
                   body=receipt["body"], body_sha256=digest(receipt["body"]),
                   body_bytes=len(receipt["body"]), error_class=receipt.get("error"),
                   error_detail=receipt.get("detail"))
        self._insert("raw_responses", row)
        return rid

    def blocked(self, source):
        row = self.db.execute("SELECT access_state FROM data_sources WHERE source_id=?", (source,)).fetchone()
        return row is not None and row[0] != "active"

    def block(self, source, status, at):
        if status not in (403, 451):
            raise ValueError("only 403 and 451 persistently stop a source")
        self.db.execute("UPDATE data_sources SET access_state=?,blocked_at_ms=?,block_reason=? WHERE source_id=?",
                        ("blocked_" + str(status), at, "HTTP access restriction; operator review required", source))

    def ingest(self, p, raw_id, records):
        raw = self.db.execute("SELECT * FROM raw_responses WHERE raw_id=?", (raw_id,)).fetchone()
        if raw is None or raw["source_id"] != p["source_id"]:
            raise ValueError("source/raw identity mismatch")
        inserted = duplicates = 0
        with self.transaction():
            for rec in records:
                rec = dict(rec)
                table = rec.pop("_table")
                if table not in ("market_candles", "derivative_snapshots"):
                    raise ValueError("unsupported normalized table")
                allowed_units = set(p["native_units"].values())
                if rec["native_unit"] not in allowed_units:
                    raise ValueError("native unit/source mismatch")
                rec.update(source_id=p["source_id"], raw_id=raw_id,
                           exchange=p["exchange"], symbol=p["symbol"], native_symbol=p["native_symbol"],
                           product_type=p["product_type"], data_kind=raw["data_kind"])
                if rec["received_ms"] != raw["received_ms"]:
                    raise ValueError("receipt timestamp mismatch")
                old = self.db.execute("SELECT payload_sha256 FROM " + table + " WHERE record_id=?",
                                      (rec["record_id"],)).fetchone()
                if old:
                    if old[0] != rec["payload_sha256"]:
                        raise ValueError("conflicting immutable market record")
                    duplicates += 1
                else:
                    self._insert(table, rec)
                    inserted += 1
        return {"inserted": inserted, "duplicates": duplicates}

    def counts(self):
        return {t: self.db.execute("SELECT COUNT(*) FROM " + t).fetchone()[0] for t in TABLES}

    def audit(self):
        errors = []
        integrity = [r[0] for r in self.db.execute("PRAGMA integrity_check")]
        if integrity != ["ok"]:
            errors.append({"code": "SQLITE_INTEGRITY", "detail": integrity})
        foreign = [list(r) for r in self.db.execute("PRAGMA foreign_key_check")]
        if foreign:
            errors.append({"code": "FOREIGN_KEYS", "detail": foreign})
        for r in self.db.execute("SELECT raw_id,body,body_sha256,body_bytes,requested_ms,received_ms FROM raw_responses"):
            if digest(r["body"]) != r["body_sha256"] or len(r["body"]) != r["body_bytes"]:
                errors.append({"code": "RAW_SHA256_MISMATCH", "raw_id": r["raw_id"]})
            if r["received_ms"] < r["requested_ms"]:
                errors.append({"code": "RAW_CLOCK_REVERSED", "raw_id": r["raw_id"]})
        for table in ("market_candles", "derivative_snapshots"):
            sql = ("SELECT m.record_id FROM " + table + " m JOIN raw_responses r USING(raw_id) "
                   "WHERE m.source_id<>r.source_id OR m.exchange<>r.exchange OR m.symbol<>r.symbol "
                   "OR m.product_type<>r.product_type OR m.data_kind<>r.data_kind "
                   "OR m.received_ms<>r.received_ms OR m.available_at_ms<m.received_ms")
            for r in self.db.execute(sql):
                errors.append({"code": "PROVENANCE_MISMATCH", "record_id": r[0]})
        return {"ok": not errors, "integrity_check": integrity, "errors": errors,
                "counts": self.counts(), "schema_version": self.db.execute("PRAGMA user_version").fetchone()[0]}

    def export_raw(self, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        for r in self.db.execute("SELECT raw_id,body,body_sha256 FROM raw_responses"):
            path = directory / (r["raw_id"] + ".body")
            if path.exists():
                if digest(path.read_bytes()) != r["body_sha256"]:
                    raise ValueError("exported raw response was modified")
            else:
                with path.open("xb") as out:
                    out.write(r["body"])
            if digest(path.read_bytes()) != r["body_sha256"]:
                raise ValueError("raw export verification failed")

    def asof(self, table, cutoff_ms):
        if table not in ("research_market_candles", "research_derivative_snapshots"):
            raise ValueError("only approved real research views are queryable")
        return [dict(r) for r in self.db.execute("SELECT * FROM " + table +
                " WHERE available_at_ms<=? ORDER BY available_at_ms,record_id", (cutoff_ms,))]

def logical_hash(db):
    hasher = __import__("hashlib").sha256()
    for table in CONTENT_TABLES:
        cols = [r[1] for r in db.execute("PRAGMA table_info(" + table + ")")]
        hasher.update(canonical([table, cols]).encode())
        for row in db.execute("SELECT * FROM " + table + " ORDER BY 1"):
            values = [({"hex": v.hex()} if isinstance(v, bytes) else v) for v in row]
            hasher.update(canonical(values).encode())
            hasher.update(b"\n")
    return hasher.hexdigest()

def backup(store, destination, run):
    destination = Path(destination)
    manifest_path = destination.with_suffix(destination.suffix + ".json")
    if destination.exists() or manifest_path.exists() or store.db.in_transaction:
        raise ValueError("backup requires new paths and no active transaction")
    if not store.audit()["ok"]:
        raise ValueError("refusing backup of unaudited database")
    destination.parent.mkdir(parents=True, exist_ok=True)
    bid = str(uuid.uuid4())
    store._insert("backup_manifest", dict(backup_id=bid, run_id=run, created_ms=now_ms(),
                  sqlite_file=destination.name, external_manifest_file=manifest_path.name))
    target = sqlite3.connect(str(destination))
    try:
        store.db.backup(target)
        logical = logical_hash(target)
        target.execute("UPDATE backup_manifest SET logical_sha256=? WHERE backup_id=?", (logical, bid))
        target.commit()
        if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("backup integrity failure")
    finally:
        target.close()
    store.db.execute("UPDATE backup_manifest SET logical_sha256=? WHERE backup_id=?", (logical, bid))
    manifest = dict(format="market-data-auto04-backup-v1", backup_id=bid,
                    database=destination.name, database_sha256=digest(destination.read_bytes()),
                    logical_sha256=logical, schema_version=1, counts=store.counts(),
                    created_ms=now_ms(), github_run_id=store.db.execute(
                        "SELECT github_run_id FROM collection_runs WHERE run_id=?", (run,)).fetchone()[0])
    with manifest_path.open("x") as out:
        out.write(canonical(manifest) + "\n")
    return manifest

def restore(source, manifest_path, destination):
    source, destination = Path(source), Path(destination)
    manifest = json.loads(Path(manifest_path).read_text())
    if manifest.get("format") != "market-data-auto04-backup-v1" or destination.exists():
        raise ValueError("unsupported backup or restore destination already exists")
    if source.name != manifest["database"] or digest(source.read_bytes()) != manifest["database_sha256"]:
        raise ValueError("backup byte SHA256 mismatch")
    verify = sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        if verify.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("backup integrity failure")
        if verify.execute("PRAGMA user_version").fetchone()[0] != 1:
            raise ValueError("unsupported schema")
        if logical_hash(verify) != manifest["logical_sha256"]:
            raise ValueError("backup logical SHA256 mismatch")
        if list(verify.execute("PRAGMA foreign_key_check")):
            raise ValueError("backup foreign key failure")
        actual_counts = {t: verify.execute("SELECT COUNT(*) FROM " + t).fetchone()[0] for t in TABLES}
        if actual_counts != manifest["counts"]:
            raise ValueError("backup row counts mismatch")
        destination.parent.mkdir(parents=True, exist_ok=True)
        target = sqlite3.connect(str(destination))
        try:
            verify.backup(target)
        finally:
            target.close()
    finally:
        verify.close()
    checked = Store(destination)
    try:
        if not checked.audit()["ok"]:
            raise ValueError("restored raw/provenance verification failed")
    finally:
        checked.close()
    return manifest
