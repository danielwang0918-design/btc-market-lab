"""Stage-one acceptance: real-data integrity only, synthetic replay only."""
import argparse,contextlib,io,json,os,shutil,sys,traceback,unittest,zipfile
from pathlib import Path
from datetime import datetime,timezone
from .audit import *
from .ledger import EvidenceLedger,evidence_gate,EVIDENCE_REQUIREMENTS

ROOT=Path(__file__).resolve().parents[1]

def unit_tests(out):
    suite=unittest.defaultTestLoader.loadTestsFromName("research_core.test_core")
    stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    (out/"tests.log").write_text(stream.getvalue(),encoding="utf-8");print(stream.getvalue(),flush=True)
    record=dict(run=result.testsRun,failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),
        success=result.wasSuccessful(),data_mode="synthetic_test",market_evidence=False,legacy_94_tests_rerun=False)
    write_json(out/"tests.json",record)
    if result.testsRun<50 or not result.wasSuccessful():raise ValueError("Core acceptance failed")
    return record

def synthetic_ledger(out):
    from .test_core import T,bars
    now=T+10*H
    r=EvidenceLedger.create(out/"synthetic_evidence_ledger",mode="synthetic_test",clock=lambda:now)
    e=r.append("events",dict(market_event_id="SYNTHETIC_EVENT_1",symbol="BTCUSDT",timeframe="1H",event_at=T,available_at=T+H,
        source_data_hash="a"*64,source_refs=["Explicit synthetic acceptance fixture"],availability_basis="synthetic_clock",data_mode="synthetic_test"))
    definition=dict(hypothesis="Synthetic serialization acceptance only",edge_claim=False)
    h=r.append("hypotheses",dict(hypothesis_id="SYNTHETIC_H1",parameters_hash=digest(definition),definition=definition,frozen_at=T))
    j=r.append("judgments",dict(event_ref=e["record_sha256"],hypothesis_ref=h["record_sha256"],judgment={"stance":"watch","reason":"fixture"},
        information_cutoff=T+H,decision_at=T+H,observation_start=T+2*H))
    bs=[b.row() for b in bars(4)[2:]]
    p=r.append("paths",dict(judgment_ref=j["record_sha256"],bars=bs,source_data_hash=digest(bs),data_mode="synthetic_test"))
    o=r.append("outcomes",dict(judgment_ref=j["record_sha256"],path_ref=p["record_sha256"],status="KNOWN",
        result={"synthetic_only":True,"trading_edge_claim":False},limitations=["Not real market data"]))
    r.append("reviews",dict(judgment_ref=j["record_sha256"],outcome_ref=o["record_sha256"],review="Replayable storage accepted",limitations=["No forward study started"]))
    cp=r.checkpoint();write_json(out/"synthetic_ledger_checkpoint.json",cp)
    verified=r.verify(anchor=cp);write_json(out/"synthetic_ledger_verification.json",verified)
    return verified

def copy_sources(out,legacy,archive):
    for path in (ROOT/"research_core").glob("*.py"):
        target=out/"source"/"research_core"/path.name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,target)
    for path in legacy.glob("*.py"):
        target=out/"source"/"legacy"/path.name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,target)
    for name in ("RESEARCH_INVENTORY.md","DATA_AUDIT.md","SIGNAL_SCHEMA.md","REPLAY_VALIDATION.md","REAL_MARKET_EVIDENCE.md","AGENTS.md"):
        shutil.copyfile(ROOT/name,out/name)
    for name in ("method.json","repository_inventory.json"):
        shutil.copyfile(ROOT/"research_core"/name,out/name)
    for name in ("PROSPECTIVE_LOCK_V1.json","AGENTS.md"):
        shutil.copyfile(legacy/name,out/"inputs"/("legacy_"+name))
    for name in ("genesis.json","frozen_history_v1.zip"):
        shutil.copyfile(archive/"forward_archive"/name,out/"inputs"/name)

def package(work,delivery):
    manifest={str(p.relative_to(work)):sha(p.read_bytes()) for p in sorted(work.rglob("*")) if p.is_file() and p.name!="SHA256SUMS.json"}
    write_json(work/"SHA256SUMS.json",manifest)
    bundle=delivery/"AI-RESEARCH-CORE-01_complete.zip"
    with zipfile.ZipFile(bundle,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in sorted(work.rglob("*")):
            if p.is_file():z.write(p,p.relative_to(work))
    h=sha(bundle.read_bytes());(delivery/(bundle.name+".sha256")).write_text(h+"  "+bundle.name+"\n")
    for name in ("ACCEPTANCE_ZH_TW.md","tests.json","tests.log","data_audit.json","acceptance.json","failure.json","SHA256SUMS.json"):
        if (work/name).exists():shutil.copyfile(work/name,delivery/name)
    print("COMPLETE_BUNDLE",json.dumps(dict(file=bundle.name,bytes=bundle.stat().st_size,sha256=h,manifest_files=len(manifest))),flush=True)

def report(out,result,coverage):
    table="\n".join("|"+str(s)+"|"+"|".join(str(next(r["bars"] for r in coverage if r["symbol"]==s and r["timeframe"]==tf)) for tf in FRAMES)+"|" for s in SYMBOLS)
    raw=result["data"];tests=result["tests"];old=result["latest_research"]
    text=f"""# AI-RESEARCH-CORE-01 第一階段驗收
執行時間：{result['observed_at_utc']}。Commit：{result['commit']}；Run：{result['run_id']}。

本次只有必要研究基礎與合成驗收，沒有新增真實策略回測、模型訓練或參數尋優。
合成路徑不是真實行情證據；下面真實資料數量只表示來源／資料層核驗。

|項目|狀態|實際證據|
|---|---|---|
|獨立研究核心與手動 Actions|PASS|只讀權限，無部署、定時擷取或合併|
|原始參考 ZIP|PASS|Run {REFERENCE[0]} / Artifact {REFERENCE[1]}；{raw['original_reference_bytes']:,} bytes；SHA256 {raw['original_reference_sha256']}|
|原始24 CSV、Genesis|PASS|24/24 CSV、巢狀來源24/24；{raw['original_raw_rows']:,}原始棒；Genesis record {raw['genesis_record_sha256']}|
|統一資料層|PASS|8幣×8週期；{raw['derived_bars']:,}完整聚合棒；隔離{raw['quarantine_rows']}原始列；缺失與不完整桶另表|
|合成驗收|PASS|{tests['run']} tests，{tests['failures']} failures，{tests['errors']} errors；沒有重跑舊94項|
|最新 AI-ADAPTIVE 包對帳|PASS|{old['files_sha256_verified']}檔、{old['predictions_reconciled']}筆既有預測、{old['neighbor_rows_verified']}鄰居、{old['paired_brier_rows_reconciled']}共同Brier；新增預測0|
|Evidence Ledger|PASS（合成）|原始判斷、路徑、結果、覆盤分開，SHA鏈及固定checkpoint；非外部時間公證|
|正式前瞻模擬紀錄|BLOCKED／NOT_STARTED|本階段未授權啟動正式研究，沒有假造前瞻登錄|
|新理論、參數及交易優勢|UNKNOWN／NOT_EVALUATED|沒有以合成驗收宣稱市場有效|
|OI／Funding／CVD等正式歷史特徵|BLOCKED|來源只做前置稽核；可靠歷史可取得時間／部分單位仍待核驗|
|原始 FORESIGHT-03／缺件研究包|BLOCKED|沿用既有缺件清單，不重訓冒充|
|CHoCH等未定義訊號|UNKNOWN|只保留獨立介面，不發明交易規格|

## 真實資料層
|幣種|1H|2H|4H|8H|12H|1D|1W|1M|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
{table}

每檔資料及逐列追溯位於 data/；逐檔SHA、時間範圍、完整桶分母及新鮮度見 derived_64_series_coverage.csv。
保留原始1H路徑；原生4H／1D只核驗，不混合進衍生研究序列。不是最新即時行情，不能據此做當前市場判斷。
所有排除列與桶仍保留證據，沒有插補。週為UTC週一開始，月為自然月；不使用夏令時間交易桶。

## 既有研究與反面證據
AI-ADAPTIVE-01A 已有真實歷史結果：KNN未通過增量預測價值驗收，並非新OOS；本次只讀對帳，
沒有重做模型或挑選參數。完整原包及逐筆預測在 inputs/latest_ai_adaptive_01a.zip；校驗報告在 latest_research/。
P1系列已有策略、狀態、價格路徑、前瞻登錄及實際接收器，詳見 RESEARCH_INVENTORY.md 與 repository_inventory.json。
MARKET-REGIME／KEY-DISCOVERY／TRADER-FORESIGHT同名但無原包的條目保持未核驗；不得用P1近似替代宣稱完全一致。

## 回放與統計的使用邊界
費率每邊10bps、滑價每邊5bps，Stop-first；Funding另列。分批、淨保本、追蹤更新只在已收盤棒後生效。
成交、未成交、取消、到期、未知都有獨立狀態。OHLC無法還原盤中順序時留UNKNOWN；MFE／MAE保留上下界。
統計支援共同樣本配對、固定28日區塊Bootstrap及Holm校正；有效獨立樣本數留UNKNOWN，不能把模型列數當獨立市場事件。
未重跑真實策略，所以沒有新的勝率、期望值、PF或最大回撤。這些不能用合成案例代替。

## 完整交付與停止點
完整ZIP含原始參考233MB封存、24CSV種子包、Genesis、最新研究包、核驗資料、原始異常、64序列、核心與既有來源程式、
合成測試及帳本、方法、盤點及逐檔SHA。GitHub Artifact保存90日，並非永久備份；原始參考Artifact另有到期日。
長期保存建議由使用者下載完整ZIP與獨立SHA至兩處唯讀儲存，定期核驗；本次未啟用付費儲存、排程或自動部署。
停在第一階段驗收，不進入策略尋優、實盤或正式前瞻研究。
"""
    (out/"ACCEPTANCE_ZH_TW.md").write_text(text,encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as s:s.write(text)

def main():
    p=argparse.ArgumentParser();p.add_argument("--archive",type=Path,required=True);p.add_argument("--legacy",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();work=a.out/"work";delivery=a.out/"delivery";work.mkdir(parents=True);delivery.mkdir(parents=True);(work/"inputs").mkdir()
    result=None
    try:
        method=json.loads((ROOT/"research_core/method.json").read_bytes())
        if method["phase"]!="infrastructure_and_synthetic_acceptance" or method["real_strategy_replay"]:raise ValueError("Stage scope changed")
        copy_sources(work,a.legacy,a.archive)
        tests=unit_tests(work)
        ref=download(REFERENCE,work/"inputs"/"original_P1_08A_reference.zip")
        now=ms(datetime.now(timezone.utc))
        data,coverage=historical_layer(a.archive,a.legacy,work,ref,now);del ref
        latest=download(LATEST,work/"inputs"/"latest_ai_adaptive_01a.zip")
        flow=orderflow_audit(latest,work);del latest
        from research.ai_adaptive_01a.verify import verify
        prior=work/"latest_research";prior.mkdir();verify(prior)
        old=json.loads((prior/"verification.json").read_bytes())
        ledger=synthetic_ledger(work)
        gate=evidence_gate(data_mode="real_historical",evidence={k:"NOT_EVALUATED_IN_STAGE_ONE" for k in EVIDENCE_REQUIREMENTS})
        result=dict(status="PASS_STAGE_ONE",observed_at_utc=iso(now),commit=os.environ.get("GITHUB_SHA"),run_id=os.environ.get("GITHUB_RUN_ID"),
            method_sha256=sha((ROOT/"research_core/method.json").read_bytes()),data=data,tests=tests,latest_research=old,
            orderflow=flow,ledger=ledger,formal_research_evidence_gate=gate,real_strategy_replays=0,new_model_fits=0,
            new_forecasts=0,parameter_searches=0,main_modified=False,auto_merge=False,forward_study_started=False)
        write_json(work/"acceptance.json",result);report(work,result,coverage)
        print("CORE_ACCEPTANCE",json.dumps(result,ensure_ascii=False),flush=True)
    except Exception as exc:
        write_json(work/"failure.json",dict(status="FAIL",error=str(exc),traceback=traceback.format_exc(),no_market_result_claim=True))
        raise
    finally:package(work,delivery)

if __name__=="__main__":main()
