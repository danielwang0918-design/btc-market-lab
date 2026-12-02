"""Manual Actions acceptance, portable artifact verification and explicit two-Run proof."""
import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

from .collector import collect
from .common import canonical, digest, now_ms
from .fixtures import FIXTURE_LABEL, FIXED_MS, replay
from .sources import profile
from .store import Store, backup, restore
from .transport import Transport

REPO = "danielwang0918-design/btc-market-lab"
BRANCH = "research/market-data-auto-04"
WORKFLOW = ".github/workflows/prospective-daily-archive.yml"

def gh_json(path):
    # The Actions-scoped read token is not a trading/API credential; never print it.
    return json.loads(subprocess.check_output(["gh", "api", path], text=True))

def download_previous(run_id, destination):
    if not re.fullmatch(r"[0-9]+", run_id):
        raise ValueError("previous_run_id must be numeric")
    metadata = gh_json("repos/" + REPO + "/actions/runs/" + run_id)
    if (metadata["head_branch"] != BRANCH or metadata["event"] != "workflow_dispatch"
            or metadata["conclusion"] != "success" or metadata["repository"]["full_name"] != REPO
            or metadata["path"] not in (WORKFLOW, ".github/workflows/market-data-auto-04.yml")):
        raise ValueError("parent must be a successful manual acceptance Run on the isolated branch")
    artifacts = gh_json("repos/" + REPO + "/actions/runs/" + run_id + "/artifacts")["artifacts"]
    matches = [a for a in artifacts if a["name"] == "market-data-auto04-" + run_id and not a["expired"]]
    if len(matches) != 1:
        raise ValueError("exactly one unexpired parent artifact required")
    artifact = matches[0]
    archive = destination / "parent.zip"
    with archive.open("xb") as out:
        subprocess.run(["gh", "api", "repos/" + REPO + "/actions/artifacts/" + str(artifact["id"]) + "/zip"],
                       stdout=out, check=True)
    archive_hash = digest(archive.read_bytes())
    if artifact.get("digest") != "sha256:" + archive_hash:
        raise ValueError("GitHub artifact digest missing or mismatched")
    unpacked = destination / "unpacked"
    unpacked.mkdir()
    with zipfile.ZipFile(archive) as z:
        if len(z.infolist()) > 20000 or sum(i.file_size for i in z.infolist()) > 500_000_000:
            raise ValueError("parent artifact exceeds bounded extraction size")
        for entry in z.infolist():
            path = Path(entry.filename)
            if path.is_absolute() or ".." in path.parts or entry.external_attr >> 16 & 0o170000 == 0o120000:
                raise ValueError("unsafe artifact entry")
            if entry.is_dir():
                continue
            target = unpacked / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as out:
                out.write(z.read(entry))
    verify_package(unpacked)
    previous = json.loads((unpacked / "acceptance.json").read_text())
    if str(previous["github_run_id"]) != run_id or previous["tests"]["successful"] is not True:
        raise ValueError("parent acceptance/test report mismatch")
    return unpacked, {"run_id": run_id, "artifact_id": artifact["id"], "artifact_sha256": archive_hash,
                      "head_sha": metadata["head_sha"]}

def package(root):
    sums = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.name != "SHA256SUMS.json":
            sums[path.relative_to(root).as_posix()] = digest(path.read_bytes())
    (root / "SHA256SUMS.json").write_text(canonical(sums) + "\n")
    return sums

def verify_package(root):
    sums = json.loads((root / "SHA256SUMS.json").read_text())
    for name, expected in sums.items():
        rel = Path(name)
        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError("unsafe package manifest path")
        if digest((root / rel).read_bytes()) != expected:
            raise ValueError("package SHA256 mismatch: " + name)
    actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and p.name != "SHA256SUMS.json"}
    if actual != set(sums):
        raise ValueError("unmanifested or missing package file")

def run_tests(output):
    suite = unittest.defaultTestLoader.discover(".")
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    (output / "unittest.log").write_text(stream.getvalue())
    print(stream.getvalue(), end="")
    report = {"run": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
              "skipped": len(result.skipped), "successful": result.wasSuccessful(),
              "failure_cases": [{"test": str(t), "traceback": tb} for t, tb in result.failures + result.errors],
              "scope": "complete unittest discovery on checked-out branch; includes AUTO-04"}
    (output / "tests.json").write_text(canonical(report) + "\n")
    return report

def write_report(root, report):
    text = """# MARKET-DATA-AUTO-04｜實際驗收報告

此報告由手動 GitHub Actions 執行產生。合成測試資料與真實市場資料分開標記。
測試通過不等於市場預測能力或交易績效。

"""
    text += "- Commit：`" + report["commit"] + "`\n"
    text += "- Actions Run：" + str(report["github_run_id"]) + "\n"
    t = report["tests"]
    text += "- 完整單元測試：" + str(t["run"]) + " 項；失敗 " + str(t["failures"]) + "；錯誤 " + str(t["errors"]) + "；跳過 " + str(t["skipped"]) + "。\n"
    text += "- SQLite integrity_check：" + str(report["audit"]["integrity_check"]) + "\n"
    text += "- 合成整合重複執行：" + report["synthetic_integration"]["status"] + "\n"
    text += "- 跨 GitHub Run 保存驗證：" + report["cross_run"]["status"] + "\n"
    text += "- 正式研究層真實資料筆數：" + str(report["real_research_records"]) + "\n\n"
    text += "## 各來源 smoke test\n\n"
    for source in report["live_smoke"]["sources"]:
        text += "- " + source["source"] + "：" + source["status"] + "；" + source.get("reason", "見 JSON 明細") + "\n"
    text += """
## 限制與待驗收

原始回應發布權限未確認的來源不得因 API 可讀而上傳到公開 Artifact；
目前來源設定會明確跳過此類實測，不會聲稱收到 HTTP 200 或取得真實行情。
Hyperliquid OI 與 funding API 欄位單位/期間仍待確認；Deribit OI 延遲 8 小時，
其有效觀測時間留空。研究入層權限未批准時只允許隔離資料，不得替代 Binance 模型輸入。
未提供前次成功 Run 時，跨 Run 驗證狀態為 NOT_RUN，不以同 Run 備份還原冒充跨次成功。

## 保存方案

每次手動執行先驗證前次 Artifact ZIP digest、逐檔 SHA256 及 SQLite 備份 manifest，
還原到新檔後執行；收集後用 SQLite backup API 產生一致性副本。
Artifact 保留 90 天，只是暫存交換管道，會到期或被刪除，不能當成永久資料庫。
建議驗收後選擇使用者控制的私人持久主機/免費私人儲存及離線備份；
每份外部副本保留 SHA256、來源 Run/commit 與還原驗證紀錄。
長期採三份副本、兩種媒體、一份離線，定期還原演練；實際儲存位置、資料授權、
保留期限及正式排程須另行同意。本階段沒有啟用定時任務、付費儲存或自動下單。
"""
    (root / "REPORT_ZH_TW.md").write_text(text)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--previous-run-id", default="")
    parser.add_argument("--live-smoke", action="store_true")
    args = parser.parse_args()
    root = Path(args.out)
    root.mkdir(parents=True, exist_ok=False)
    tests = run_tests(root)
    db_path = root / "working.sqlite"
    parent = None
    cross = {"status": "NOT_RUN", "reason": "no previous_run_id supplied"}
    restored_before = None
    if args.previous_run_id:
        with tempfile.TemporaryDirectory() as directory:
            old, parent = download_previous(args.previous_run_id, Path(directory))
            parent_manifest = restore(old / "backup.sqlite", old / "backup.sqlite.json", db_path)
            parent["database_sha256"] = parent_manifest["database_sha256"]
        check = Store(db_path)
        try:
            restored_before = check.counts()
        finally:
            check.close()
    store = Store(db_path)
    try:
        run = store.start("synthetic", commit=os.environ.get("GITHUB_SHA", "unrecorded"),
                          github_run_id=os.environ.get("GITHUB_RUN_ID"),
                          parent=parent["database_sha256"] if parent else None)
        before = store.counts()
        first = replay(store, run)
        first_counts = store.counts()
        second = replay(store, run, FIXED_MS + 2000)
        after = store.counts()
        assert after["market_candles"] == first_counts["market_candles"] == 6
        assert after["derivative_snapshots"] == first_counts["derivative_snapshots"] == 10
        assert after["raw_responses"] == first_counts["raw_responses"] + 6
        assert all(r["inserted"] == 0 and r["status"] != "rejected" for r in second)
        if parent:
            assert restored_before["market_candles"] == after["market_candles"]
            assert restored_before["derivative_snapshots"] == after["derivative_snapshots"]
            assert after["raw_responses"] == restored_before["raw_responses"] + 12
            cross = {"status": "PASS", "parent": parent, "before": restored_before, "after": after,
                     "proof": "fresh runner restored verified prior artifact; replay added receipts, no duplicate markets"}
        integration = {"status": "PASS", "label": FIXTURE_LABEL, "before": before,
                       "after_first": first_counts, "after_second": after, "first": first, "second": second}
        store.finish(run, "success", integration)
        smoke = {"requested": args.live_smoke, "sources": []}
        if args.live_smoke:
            live_run = store.start("real", commit=os.environ.get("GITHUB_SHA", "unrecorded"),
                                   github_run_id=os.environ.get("GITHUB_RUN_ID"))
            client = Transport(store)
            for name in ("kraken", "hyperliquid", "deribit"):
                smoke["sources"].append(collect(store, live_run, profile(name), client))
            store.finish(live_run, "completed_with_gates", smoke)
        else:
            smoke["sources"] = [{"source": name, "status": "NOT_REQUESTED", "reason": "manual live_smoke input false"}
                                for name in ("kraken", "hyperliquid", "deribit")]
        audit = store.audit()
        if not audit["ok"]:
            raise ValueError("database quality audit failed")
        store.export_raw(root / "raw")
        shutil.copyfile(Path(__file__).with_name("schema.sql"), root / "schema.sql")
        report = {"task": "MARKET-DATA-AUTO-04", "commit": os.environ.get("GITHUB_SHA", "unrecorded"),
                  "github_run_id": os.environ.get("GITHUB_RUN_ID"), "generated_ms": now_ms(),
                  "tests": tests, "synthetic_integration": integration, "cross_run": cross,
                  "live_smoke": smoke, "audit": audit,
                  "candles_by_source_interval": [dict(r) for r in store.db.execute(
                      "SELECT source_id,data_kind,timeframe,native_unit,price_unit,COUNT(*) AS count,"
                      "MIN(open_ms) AS first_open_ms,MAX(close_exclusive_ms) AS last_close_ms,"
                      "MAX(received_ms) AS latest_receive_ms FROM market_candles "
                      "GROUP BY source_id,data_kind,timeframe,native_unit,price_unit")],
                  "snapshots_by_source_metric": [dict(r) for r in store.db.execute(
                      "SELECT source_id,data_kind,metric,native_unit,COUNT(*) AS count,"
                      "MIN(exchange_observed_ms) AS first_observed_ms,MAX(exchange_observed_ms) AS last_observed_ms,"
                      "MAX(received_ms) AS latest_receive_ms FROM derivative_snapshots "
                      "GROUP BY source_id,data_kind,metric,native_unit")],
                  "raw_receipts": [dict(r) for r in store.db.execute(
                      "SELECT raw_id,source_id,data_kind,http_status,body_bytes,body_sha256,"
                      "requested_ms,received_ms,error_class FROM raw_responses ORDER BY received_ms,raw_id")],
                  "real_research_records": len(store.asof("research_market_candles", now_ms())) +
                                           len(store.asof("research_derivative_snapshots", now_ms()))}
        issues = [dict(r) for r in store.db.execute("SELECT * FROM data_quality_issues ORDER BY detected_ms,issue_id")]
        (root / "quality_issues.json").write_text(canonical(issues) + "\n")
        (root / "acceptance.json").write_text(canonical(report) + "\n")
        write_report(root, report)
        backup_manifest = backup(store, root / "backup.sqlite", run)
    finally:
        store.close()
    # Same-Run restoration is reported separately from the required second-Run proof.
    with tempfile.TemporaryDirectory() as directory:
        restore(root / "backup.sqlite", root / "backup.sqlite.json", Path(directory) / "roundtrip.sqlite")
    package(root)
    verify_package(root)
    print(canonical({"tests": tests, "cross_run": cross, "backup": backup_manifest}))
    if not tests["successful"]:
        raise SystemExit(1)

if __name__ == "__main__":
    main()
