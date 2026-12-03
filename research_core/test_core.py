"""Synthetic acceptance only. None of these paths are real market observations."""
import json, tempfile, unittest
from pathlib import Path
from dataclasses import replace
from decimal import Decimal as D
from zoneinfo import ZoneInfo
from datetime import datetime
from .data import *
from .signals import detect,placeholder
from .composition import *
from .replay import Rule,replay,tighten,net_break_even
from .statistics import summarize,holm,drawdown,paired_difference,split_rows
from .ledger import EvidenceLedger,evidence_gate,EVIDENCE_REQUIREMENTS

T=ms("2020-01-01T00:00:00Z")
def bar(i,o=100,h=102,l=98,c=100,*,product="spot",base=T):
    return Bar("BTCUSDT","1H",base+i*H,base+(i+1)*H,*map(lambda x:D(str(x)),(o,h,l,c,10)),
               base+(i+1)*H,(("fixture-sha-only",i+2),),product=product,availability_basis="synthetic_clock",data_mode="synthetic_test")
def bars(n=30,**kw):return [bar(i,**kw) for i in range(n)]
def rule(**kw):
    p=dict(side="long",entry_policy="next_open",stop=D(95),targets=((D(110),D(1)),),ttl_hours=2,hold_hours=3,invalidation="fixed_stop")
    p.update(kw);return Rule(**p)
def run(rows,r=None,**kw):
    p=dict(signal_id="s",event_id="e",confirmed_at=T-1,available_at=T,asof=rows[-1].end_ms)
    p.update(kw);return replay(rows,r or rule(),**p)

class CalendarTests(unittest.TestCase):
    def test_all_frames_and_minute_rejection(self):
        for x in FRAMES:self.assertEqual(frame(x),x)
        with self.assertRaises(ValueError):frame("1m")
    def test_fixed_utc_alignment(self):
        for n in (1,2,4,8,12):
            a,b=bounds(T+13*H,str(n)+"H");self.assertEqual(a%(n*H),0);self.assertEqual(b-a,n*H)
    def test_week_monday(self):
        a,b=bounds(ms("2020-01-01T22:00:00Z"),"1W")
        self.assertEqual(iso(a)[:10],"2019-12-30");self.assertEqual(b-a,168*H)
    def test_natural_leap_month(self):
        a,b=bounds(ms("2020-02-29T12:00:00Z"),"1M");self.assertEqual(b-a,29*24*H)
        self.assertEqual(iso(b)[:10],"2020-03-01")
    def test_year_rollover(self):
        a,b=bounds(ms("2020-12-05T12:00:00Z"),"1M");self.assertEqual(iso(b)[:10],"2021-01-01")
    def test_dst_utc_no_missing_hour(self):
        a=ms(datetime(2020,3,8,1,tzinfo=ZoneInfo("America/New_York")))
        b=ms(datetime(2020,3,8,3,tzinfo=ZoneInfo("America/New_York")))
        self.assertEqual(b-a,H);self.assertEqual(bounds(a,"1D")[1]-bounds(a,"1D")[0],24*H)
    def test_naive_timestamp_rejected(self):
        with self.assertRaises(ValueError):ms("2020-01-01")
    def test_aggregate_exact_ohlcv_lineage(self):
        out,issues=aggregate(bars(8),"4H",T+8*H)
        self.assertFalse(issues);self.assertEqual(len(out),2);self.assertEqual(out[0].v,D(40));self.assertEqual(len(out[0].source_refs),4)
    def test_missing_hour_excludes_bucket(self):
        out,issues=aggregate([b for i,b in enumerate(bars(8)) if i!=1],"4H",T+8*H)
        self.assertEqual(len(out),1);self.assertEqual(issues[0]["missing_hours"],1)
    def test_unclosed_bucket_excluded(self):
        out,issues=aggregate(bars(4),"4H",T+3*H);self.assertFalse(out);self.assertEqual(issues[0]["reason"],"UNCLOSED_OR_UNAVAILABLE")
    def test_boundary_fragments_not_fake_month(self):
        out,issues=aggregate(bars(48),"1M",T+48*H);self.assertFalse(out);self.assertTrue(issues)
    def test_bad_ohlcv_and_zero_volume(self):
        with self.assertRaises(ValueError):replace(bar(0),h=D(90))
        with self.assertRaises(ValueError):replace(bar(0),v=D(0))
    def test_duplicate_and_source_isolation(self):
        with self.assertRaises(ValueError):aggregate([bar(0),bar(0)],"2H",T+2*H)
        with self.assertRaises(ValueError):aggregate([bar(0),replace(bar(1),venue="OKX")],"2H",T+2*H)
    def test_availability_cannot_precede_close(self):
        with self.assertRaises(ValueError):replace(bar(0),available_at=T)
    def test_split_purge_and_overlap(self):
        s={"Train":(0,10),"Validation":(10,20),"Test":(20,30)}
        self.assertEqual(assign_split(9,11,s),"PURGED_CROSS_BOUNDARY")
        self.assertEqual(assign_split(9,10,s),"Train")
        with self.assertRaises(ValueError):assign_split(1,2,{"A":(0,10),"B":(9,20)})

class SignalTests(unittest.TestCase):
    def fixture(self):
        return [bar(i,c,c+1,c-1,c) for i,c in enumerate((100,102,110,103,101,100,104,112,111,105,108,101,98,99,106,114))]
    def test_confirmed_pivot_only(self):
        rows=self.fixture()
        before=detect(rows[:4],rows[3].end_ms);after=detect(rows[:5],rows[4].end_ms)
        self.assertFalse(any(e["formed_at"]==rows[2].open_ms and "swing" in e["kind"] for e in before))
        self.assertTrue(any(e["formed_at"]==rows[2].open_ms and "swing" in e["kind"] for e in after))
    def test_prefix_stable_no_repaint(self):
        rows=self.fixture();a=detect(rows[:8],rows[7].end_ms);b=detect(rows,rows[-1].end_ms)
        self.assertTrue(a)
        self.assertEqual([e["signal_id"] for e in a],[e["signal_id"] for e in b if e["available_at"]<=rows[7].end_ms])
    def test_native_extended_frame_adapter(self):
        rows=self.fixture()
        # Re-time a synthetic pattern on genuine 2H calendar bars; do not alias to 1H.
        rows=[replace(b,timeframe="2H",open_ms=T+i*2*H,end_ms=T+(i+1)*2*H,available_at=T+(i+1)*2*H) for i,b in enumerate(rows)]
        out=detect(rows,rows[-1].end_ms);self.assertTrue(out);self.assertTrue(all(e["timeframe"]=="2H" for e in out))
    def test_no_gap_bridge_or_future(self):
        rows=self.fixture()
        with self.assertRaises(ValueError):detect(rows,rows[-1].end_ms-1)
        out=detect(rows[:2]+rows[4:],rows[-1].end_ms)
        self.assertFalse(any(e["formed_at"]==rows[1].open_ms and e["confirmed_at"]>=rows[4].open_ms for e in out))
    def test_required_schema_and_causal_evidence(self):
        out=detect(self.fixture(),T+16*H)
        required={"signal_id","symbol","timeframe","direction","formed_at","confirmed_at","available_at","reference_price",
                  "zone_low","zone_high","invalidation_price","evidence","detector_version","parameters_hash","source_data_hash"}
        for e in out:
            self.assertTrue(required<=e.keys());self.assertLess(e["confirmed_at"],e["available_at"])
            self.assertTrue(all(x["close_time"]<=e["confirmed_at"] for x in e["evidence"]))
    def test_unimplemented_detector_unknown(self):
        self.assertEqual(placeholder("OTE")["status"],"UNKNOWN")

class CompositionTests(unittest.TestCase):
    def test_or_without_all_confluence(self):
        self.assertEqual(combine("OR",Match("TRUE"),Match("FALSE")).state,"TRUE")
    def test_missing_is_unknown_not_false(self):
        m=leaf([],kind="bos",symbol="BTCUSDT",timeframe="1H",direction="bullish",asof=T,ttl_ms=H,coverage="MISSING")
        self.assertEqual(m.state,"UNKNOWN");self.assertEqual(combine("AND",Match("TRUE"),m).state,"UNKNOWN")
    def test_known_false_and_unknown(self):
        self.assertEqual(combine("AND",Match("FALSE"),Match("UNKNOWN")).state,"FALSE")
        self.assertEqual(combine("OR",Match("FALSE"),Match("UNKNOWN")).state,"UNKNOWN")
    def test_sequence_order_and_scale(self):
        a={"signal_id":"a","confirmed_at":10,"available_at":11,"timeframe":"1D"}
        b={"signal_id":"b","confirmed_at":20,"available_at":21,"timeframe":"1H"}
        self.assertEqual(sequence(Match("TRUE",(a,)),Match("TRUE",(b,)),max_span_ms=20).state,"TRUE")
        self.assertEqual(sequence(Match("TRUE",(b,)),Match("TRUE",(a,)),max_span_ms=20).state,"FALSE")
    def test_shared_event_census(self):
        self.assertEqual(event_census([dict(model_id="A",market_event_id="e"),dict(model_id="B",market_event_id="e")])["market_events"],1)
    def test_predeclared_policy_required(self):
        with self.assertRaises(ValueError):freeze_hypothesis({"hypothesis_id":"a"})

class ReplayTests(unittest.TestCase):
    def test_stop_first_both_hit(self):
        r=run([bar(0,100,115,90,105)]);self.assertEqual(r["status"],"CLOSED_STOP");self.assertFalse(r["tp1_hit"])
    def test_fee_slippage_matches_legacy(self):
        import p1_portfolio as old
        r=run([bar(0,100,115,96,110)])
        self.assertAlmostEqual(float(r["net_ex_funding"]),float(old.net_per_unit(D(100),D(110),"long",D(5))),12)
    def test_gap_stop_adverse(self):
        r=run([bar(0),bar(1,90,92,88,91)])
        self.assertEqual(r["trace"][-1]["kind"],"stop_gap");self.assertEqual(r["trace"][-1]["raw_price"],"90")
    def test_short_symmetry(self):
        r=run([bar(0,100,104,89,90)],rule(side="short",stop=D(105),targets=((D(90),D(1)),)))
        self.assertEqual(r["status"],"CLOSED_TARGET");self.assertGreater(float(r["net_ex_funding"]),0)
    def test_partial_net_break_even_next_bar(self):
        r=run([bar(0,100,106,99,105),bar(1,104,105,95,100)],rule(targets=((D(105),D(".5")),(D(115),D(".5"))),break_even_after_tp1=True))
        self.assertTrue(r["tp1_hit"]);self.assertTrue(r["stop_hit"])
        self.assertAlmostEqual(float(r["net_ex_funding"]),0,11)
        update=next(x for x in r["trace"] if x["kind"]=="STOP_UPDATE_AFTER_CLOSE")
        self.assertEqual(update["effective_at"],T+H)
    def test_never_loosen_stop(self):
        with self.assertRaises(ValueError):tighten("long",D(95),D(94))
        with self.assertRaises(ValueError):tighten("short",D(105),D(106))
    def test_trail_uses_closed_previous_bar(self):
        r=run([bar(0,100,108,96,107),bar(1,107,108,100,101)],rule(trailing_distance=D(4)))
        self.assertEqual(r["trace"][0]["kind"],"STOP_UPDATE_AFTER_CLOSE");self.assertEqual(r["trace"][1]["raw_price"],"104")
    def test_missing_path_unknown_not_loss(self):
        r=run([bar(0),bar(2)]);self.assertEqual(r["status"],"UNKNOWN");self.assertIsNone(r["net_R"])
    def test_unfilled_and_cancelled_preserved(self):
        rows=[bar(0),bar(1)]
        r=run(rows,rule(entry_policy="limit_touch",limit=D(96),stop=D(90)))
        self.assertEqual(r["status"],"EXPIRED_NOT_FILLED");self.assertFalse(r["filled"])
        self.assertEqual(run(rows,cancel_at=T)["status"],"CANCELLED")
    def test_intrabar_limit_tp_unknown(self):
        r=run([bar(0,103,115,99,105)],rule(entry_policy="limit_touch",limit=D(100)))
        self.assertEqual(r["status"],"UNKNOWN");self.assertIn("ORDER_UNKNOWN",r["reason"])
    def test_intrabar_exit_excursion_bounds(self):
        r=run([bar(0,100,115,90,105)]);self.assertIsNone(r["mfe_R"])
        self.assertGreater(float(r["mfe_upper_R"]),float(r["mfe_lower_R"]))
    def test_correct_direction_but_stopped_counterfactual(self):
        r=run([bar(0,100,101,94,96),bar(1,96,112,95,110)],direction_horizon_hours=2)
        self.assertTrue(r["direction_correct_but_stopped"])
    def test_future_signal_structure_and_unclosed_rejected(self):
        with self.assertRaises(ValueError):run([bar(0)],available_at=T,confirmed_at=T)
        with self.assertRaises(ValueError):run([bar(0)],rule(target_basis="confirmed_structure",target_known_at=T+H))
        with self.assertRaises(ValueError):run([bar(0)],asof=T)
    def test_unknown_funding_never_zero(self):
        rows=[bar(0,100,115,96,110,product="perpetual")]
        r=run(rows,product="perpetual");self.assertIsNone(r["net_all_in"]);self.assertIsNone(r["funding_cash"])
        self.assertIsNotNone(r["net_ex_funding"])
    def test_known_funding_and_spot_isolation(self):
        rows=[bar(0,product="perpetual"),bar(1,100,115,96,110,product="perpetual")]
        r=run(rows,product="perpetual",funding=[(T+H,D("-0.1"))])
        self.assertAlmostEqual(float(r["net_all_in"])-float(r["net_ex_funding"]),-.1,12)
        with self.assertRaises(ValueError):run([bar(0)],funding=[])

class StatisticsTests(unittest.TestCase):
    def test_metrics_count_unknowns_and_event_denominator(self):
        rows=[run([bar(0,100,115,96,110)]),run([bar(0),bar(2)])];rows[1]["market_event_id"]="e2"
        s=summarize(rows);self.assertEqual(s["closed_known"],1);self.assertEqual(s["unknown_filled"],1);self.assertEqual(s["event_expectancy_denominator"],1)
    def test_drawdown_and_streak(self):
        s=drawdown([2,-1,-3,1]);self.assertEqual(s["max_drawdown_cash"],4);self.assertEqual(s["max_consecutive_net_losses"],2)
    def test_holm_full_family_including_missing(self):
        p=holm({"A":.01,"B":.04,"C":None});self.assertAlmostEqual(p["A"],.03);self.assertAlmostEqual(p["B"],.08);self.assertIsNone(p["C"])
    def test_common_sample_block_interval(self):
        a=[dict(market_event_id=str(i),split="Test",t_ms=T+i*24*H,label_end_ms=T+(i+1)*24*H,net_R="0") for i in range(4)]
        b=[dict(r,net_R="1") for r in a]
        s=paired_difference(a,b,start=T,end=T+5*24*H,split="Test")
        self.assertEqual(s["n_paired_known"],4);self.assertAlmostEqual(s["mean_difference_R"],1);self.assertAlmostEqual(s["low95"],1)
    def test_test_split_never_mixed(self):
        a=[dict(market_event_id="e",split="Train",t_ms=T,label_end_ms=T+H,net_R="0")]
        with self.assertRaises(ValueError):paired_difference(a,a,start=T,end=T+2*H,split="Test")

class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.now=T+10*H
        self.ledger=EvidenceLedger.create(Path(self.tmp.name)/"ledger",mode="synthetic_test",clock=lambda:self.now)
    def tearDown(self):self.tmp.cleanup()
    def setup_records(self):
        e=self.ledger.append("events",dict(market_event_id="e",symbol="BTCUSDT",timeframe="1H",event_at=T,available_at=T+H,
            source_data_hash="a"*64,source_refs=["explicit synthetic fixture"],availability_basis="synthetic_clock",data_mode="synthetic_test"))
        definition={"hypothesis":"fixture only; no trading edge"}
        h=self.ledger.append("hypotheses",dict(hypothesis_id="h",parameters_hash=digest(definition),definition=definition,frozen_at=T))
        p=dict(event_ref=e["record_sha256"],hypothesis_ref=h["record_sha256"],judgment={"stance":"watch"},
               information_cutoff=T+H,decision_at=T+H,observation_start=T+2*H)
        j=self.ledger.append("judgments",p)
        return e,h,j,p
    def test_append_original_and_replay_verify(self):
        e,h,j,p=self.setup_records();bs=[b.row() for b in bars(4)[2:]]
        path=self.ledger.append("paths",dict(judgment_ref=j["record_sha256"],bars=bs,source_data_hash=digest(bs),data_mode="synthetic_test"))
        o=self.ledger.append("outcomes",dict(judgment_ref=j["record_sha256"],path_ref=path["record_sha256"],status="KNOWN",
            result={"fixture_outcome":"flat"},limitations=["Synthetic only"]))
        self.ledger.append("reviews",dict(judgment_ref=j["record_sha256"],outcome_ref=o["record_sha256"],review="No real result",limitations=["No market evidence"]))
        cp=self.ledger.checkpoint();self.assertEqual(self.ledger.verify(anchor=cp)["records"],7)
        self.assertEqual(self.ledger.get(j["record_sha256"])["payload"]["judgment"],{"stance":"watch"})
    def test_original_judgment_cannot_overwrite(self):
        e,h,j,p=self.setup_records()
        with self.assertRaises(ValueError):self.ledger.append("judgments",dict(p,judgment={"stance":"long"}))
    def test_tamper_detected(self):
        self.setup_records();file=next((self.ledger.root/"judgments").iterdir());file.chmod(0o644)
        file.write_bytes(file.read_bytes().replace(b'"watch"',b'"long"'))
        with self.assertRaises(ValueError):self.ledger.verify()
    def test_rollback_and_no_replace(self):
        self.setup_records();self.now=T
        with self.assertRaises(ValueError):self.ledger.append("events",{})
        self.assertEqual(len(self.ledger._records()),4)
    def test_checkpoint_truncation(self):
        self.setup_records();cp=self.ledger.checkpoint()
        next((self.ledger.root/"judgments").iterdir()).unlink()
        with self.assertRaises(ValueError):self.ledger.verify(anchor=cp)
    def test_no_fake_prospective_clock(self):
        with self.assertRaises(ValueError):EvidenceLedger.create(Path(self.tmp.name)/"real",mode="prospective_simulation",clock=lambda:self.now)
    def test_future_information_rejected(self):
        e,h,j,p=self.setup_records()
        with self.assertRaises(ValueError):self.ledger.append("paths",dict(judgment_ref=j["record_sha256"],bars=[dict(open_ms=self.now,end_ms=self.now+H)],source_data_hash="a"*64,data_mode="synthetic_test"))
    def test_synthetic_never_formal_market_evidence(self):
        r=evidence_gate(data_mode="synthetic_test",evidence={k:"VERIFIED" for k in EVIDENCE_REQUIREMENTS})
        self.assertEqual(r["status"],"BLOCKED");self.assertIn("REAL_MARKET_DATA",r["missing"])
    def test_missing_forward_record_blocks_formal_completion(self):
        e={k:"VERIFIED" for k in EVIDENCE_REQUIREMENTS};e["forward_simulation_and_review"]="NOT_STARTED"
        self.assertEqual(evidence_gate(data_mode="real_historical",evidence=e)["status"],"BLOCKED")

if __name__=="__main__":unittest.main()
