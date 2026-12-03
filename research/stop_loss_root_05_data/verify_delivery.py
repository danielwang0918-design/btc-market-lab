"""Read-only reconciliation of the completed collection; no new exchange requests."""
import csv,io,json,os,zipfile
from pathlib import Path
from datetime import datetime,timezone
from research_core.audit import download,write_json,write_csv
from research_core.data import sha
from .collect import package,run_tests,input_plan,event_id,month
SPEC=(47116241137,15727001633,51039150,"c95af4f17ed514eb42cc125d95248f6dd433d7ce3083d6164a9c0f5e38a5f4c0")
INNER="071a1a85fca6071c21457bb9951704b19e9d78f330e81e0baac05a334f6a12ed"
def main():
    root=Path("output/final");work=root/"work";delivery=root/"delivery";work.mkdir(parents=True)
    tests=run_tests(work)
    raw=download(SPEC,root/"collection_artifact.zip")
    with zipfile.ZipFile(io.BytesIO(raw)) as outer:bundle=outer.read("STOP-LOSS-ROOT-05-DATA_complete.zip")
    if sha(bundle)!=INNER:raise ValueError("Original completed collection ZIP changed")
    (work/"original_collection_complete.zip").write_bytes(bundle)
    with zipfile.ZipFile(io.BytesIO(bundle)) as z:
        manifest=json.loads(z.read("SHA256SUMS.json"))
        if set(z.namelist())!=set(manifest)|{"SHA256SUMS.json"}:raise ValueError("Unmanifested prior file")
        for name,h in manifest.items():
            if sha(z.read(name))!=h:raise ValueError("Changed original delivery member: "+name)
        def rows(name):return list(csv.DictReader(io.StringIO(z.read(name).decode("utf-8-sig"))))
        original=json.loads(z.read("result.json"));missing=rows("missing_required_bars.csv");unknown=rows("unknown_events.csv")
        assets=rows("coverage_by_asset.csv")
        discrepancies=[r for r in rows("ohlcv_comparison_all_archive_rows.csv") if r["status"]!="MATCH"]
        targets={(r["asset"],r["open_ms"]) for r in missing}
        target_differences=[r for r in discrepancies if (r["asset"],r["open_ms"]) in targets]
        sources=json.loads(z.read("acquisition_log.json"));http=json.loads(z.read("http_responses.json"))
        required=input_plan()[1]
        if len(unknown)!=len(required)-original["verified_events"] or len(missing)!=28961-original["verified_unique_bars"]:
            raise ValueError("Coverage accounting mismatch")
        if len(target_differences)!=len(missing):raise ValueError("Required gaps not completely explained by recorded OHLCV differences")
        if any(r["reason"]!="OHLCV_MISMATCH" for r in missing):raise ValueError("Unexpected unresolved source gap")
        details=[]
        for r in target_differences:
            s=next(s for s in sources if s["url"]==r["source_url"] and s["status"]=="VERIFIED")
            with zipfile.ZipFile(io.BytesIO(z.read(s["zip_path"]))) as official:
                content=official.read(official.namelist()[0])
            line=list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))[int(r["source_csv_row"])-1]
            details.append(dict(asset=r["asset"],open_ms=r["open_ms"],differences=json.loads(r["differences_json"]),
                official_raw_row=line,official_url=s["url"],official_zip_sha256=s["zip_sha256"],
                official_checksum=z.read(s["checksum_path"]).decode().strip(),csv_row=r["source_csv_row"]))
        for name in ("result.json","real_data_acceptance.json","pre_fetch_gate.json","acquisition_log.json","http_responses.json"):
            (work/("collection_"+name)).write_bytes(z.read(name))
        for name in ("missing_required_bars.csv","unknown_events.csv","coverage_by_asset.csv"):
            (work/name).write_bytes(z.read(name))
    write_csv(work/"all_45_ohlcv_discrepancies.csv",discrepancies,
        ["asset","open_ms","status","source_url","source_csv_row","original_csv_row","differences_json"])
    write_json(work/"target_mismatch_details.json",details)
    coverage_pass=original["verified_events"]==1230 and original["verified_unique_bars"]==28961
    final=dict(status="PASS" if coverage_pass else "FAIL",coverage_status="PASS" if coverage_pass else "FAIL",
        source_integrity="PASS",delivered_arithmetic_and_lineage="PASS",unverified_event_research="BLOCKED",
        verification_run_id=os.environ.get("GITHUB_RUN_ID"),verification_commit=os.environ.get("GITHUB_SHA"),
        collection_run_id=SPEC[0],collection_artifact_id=SPEC[1],collection_commit=original["commit"],
        collection_artifact_sha256=SPEC[3],original_collection_zip_sha256=INNER,original_members_verified=len(manifest),
        events=1230,verified_events=original["verified_events"],event_coverage_pct=original["event_coverage_pct"],
        required_unique_bars=28961,verified_unique_bars=original["verified_unique_bars"],bar_coverage_pct=original["bar_coverage_pct"],
        mismatched_required_bars=len(missing),unknown_events=len(unknown),all_archived_ohlcv_discrepancies=len(discrepancies),
        verified_official_archives=original["monthly_archives_verified"]+original["daily_fallback_verified"],
        monthly_verified=original["monthly_archives_verified"],daily_fallback_verified=original["daily_fallback_verified"],
        http_statuses=original["http_statuses"],unresolved_http_source_gaps=0,tests=tests,
        classification_note="Original collect status BLOCKED counted five archived monthly 404s; all source gaps were filled by official daily archives. Final full-coverage gate FAIL is due solely to three OHLCV mismatches.",
        timestamp=datetime.now(timezone.utc).isoformat(),new_exchange_requests=0,new_strategy_runs=0,stop_changes=0,auto_merge=False)
    write_json(work/"result.json",final)
    bad="\n".join("|"+r["asset"]+"|"+r["open_utc"]+"|"+r["reason"]+"|" for r in missing)
    ev="\n".join("|"+r["asset"]+"|"+r["signal_ms"]+"|"+r["fill_ms"]+"|"+r["verified_bars"]+"/24|" for r in unknown)
    text=f"""# STOP-LOSS-ROOT-05-DATA｜最終資料驗收
**完整1230事件驗收：{final['coverage_status']}；來源與封存完整性：PASS；三個UNKNOWN事件後續研究：BLOCKED。**

已補充{final['verified_unique_bars']}/28961去重棒（{final['bar_coverage_pct']:.6f}%），
完整事件{final['verified_events']}/1230（{final['event_coverage_pct']:.6f}%）。
原24CSV與8幣1H來源核驗通過；508月檔加10個官方日檔共518份CHECKSUM／ZIP核驗通過；
HTTP200共1036次、404共5次。月檔404的來源需求已由同Binance Spot官方日檔補齊，沒有未解決HTTP缺口。
原完整包1080個member的SHA再核驗；保留全部45個原行情差異，其中3個落在需求窗。
差異未修補、未移除事件、未調整容許誤差，也沒有改寫原始CSV。

## 尚未通過的需求棒
|幣種|UTC open|原因|
|---|---|---|
{bad}

## UNKNOWN原事件（原毫秒時間戳）
|幣種|signal_ms|fill_ms|有效棒|
|---|---:|---:|---:|
{ev}

逐欄原始值與官方值、官方原始12欄回應、CSV列號、官方CHECKSUM與SHA見target_mismatch_details.json。
45筆全部差異見all_45_ohlcv_discrepancies.csv；原始完整ZIP、來源及逐棒資料在original_collection_complete.zip內。
原collection Run以BLOCKED記錄（分類把已處理404納入）；本次只讀核對將來源缺口與行情不一致分開，
完整覆蓋率條件仍未通過，明列FAIL。未偽裝全數通過，亦未重新擷取行情擇優取代。

## 正式交付與限制
原資料擷取Run {SPEC[0]} / Artifact {SPEC[1]}；程式 {original['commit']}。
最終只讀核驗Run {final['verification_run_id']} / 程式 {final['verification_commit']}。
原包SHA256 {INNER}；原GitHub Artifact ZIP SHA256 {SPEC[3]}。
本次沒有新增交易所請求、回測、策略尋優或停損變更；main、Genesis及原資料不改，PR未合併。
所有補抓均標retrospective_backfill，保存實際收件時間；歷史發布／當時接收時間UNKNOWN。
依原fill_ms前24H取窗，含signal之後的已收盤棒，禁止將其回填到原訊號判斷。
主動買入來自官方報告，賣出=總量−買入，delta=買入−賣出；base／quote分開，沒有K線方向代理CVD。
2025微秒轉換保留原始時間並先驗完整close邊界。
合成／輸入專項檢查12/12；真實資料另有逐棒守恆與逐事件合計驗證，兩者不混稱。
完整ZIP及逐檔SHA均保存；Artifact90日，需另作長期保存。本階段停在資料驗收，不進入策略研究。
"""
    (work/"REPORT_ZH_TW.md").write_text(text,encoding="utf-8")
    (work/"verification_program.py").write_bytes(Path(__file__).read_bytes())
    print("FINAL_ACCEPTANCE",json.dumps(final,ensure_ascii=False),flush=True)
    print("TARGET_MISMATCHES",json.dumps(details,ensure_ascii=False),flush=True)
    print("UNKNOWN_EVENTS",json.dumps(unknown,ensure_ascii=False),flush=True)
    print("MONTHLY_404",json.dumps([s for s in sources if s.get("http_status")==404],ensure_ascii=False),flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as s:s.write(text)
    package(work,delivery)
if __name__=="__main__":main()
