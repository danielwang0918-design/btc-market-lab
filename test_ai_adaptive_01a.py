"""Synthetic method-safety fixtures only; historical evidence is a separate Actions phase."""
import copy
import csv
from decimal import Decimal
import io
import unittest
import numpy as np
from research.ai_adaptive_01a.audit import clean_rows, DAY, H
from research.ai_adaptive_01a.model import (FEATURES, class_label, probabilities, select_library,
    forecast, knn, target_at, split_bounds)
from research.ai_adaptive_01a.statistics import brier, bootstrap, overlap, effective_n

START=split_bounds()["train"][0]

def points(n=140):
    return [dict(t_ms=START+i*DAY,label_end_ms=START+(i+1)*DAY,split="train",
                 feature_status="complete",label_status="known",label=i%3,
                 MA_4h=("bullish","bearish","transition_or_range")[i%3],
                 x=[float(i+j%4) for j in range(len(FEATURES))]) for i in range(n)]

class AdaptiveTests(unittest.TestCase):
    def test_exact_class_boundaries(self):
        self.assertEqual([class_label(x) for x in (-.004,-.003,0,.003,.004)],[0,1,1,1,2])

    def test_multiclass_brier_scale(self):
        self.assertEqual(brier([0,0,1],2),0)
        self.assertEqual(brier([1,0,0],2),2)
        self.assertAlmostEqual(brier([1/3]*3,0),2/3)
        with self.assertRaises(ValueError):brier([.2,.2,.2],1)

    def test_only_strictly_matured_train_labels_enter_library(self):
        data=points()
        query_t=data[110]["t_ms"]
        chosen=select_library(data,query_t)
        self.assertEqual(len(chosen),109)
        self.assertTrue(all(p["label_end_ms"]<query_t for p in chosen))

    def test_validation_and_test_poison_cannot_change_scaler_or_predictions(self):
        data=points()
        query=copy.deepcopy(data[-1]);query["split"]="opened_test"
        before=forecast(data,query)
        poisoned=copy.deepcopy(data)
        poisoned.extend([dict(query,split="validation",x=[1e30]*18,label=2),
                         dict(query,split="opened_test",x=[-1e30]*18,label=0)])
        after=forecast(poisoned,query)
        self.assertEqual(before["C"],after["C"])
        self.assertEqual(before["center"],after["center"])
        self.assertEqual(before["scale"],after["scale"])

    def test_future_training_rows_do_not_enter_earlier_forecasts(self):
        data=points(160);query=data[110]
        before=forecast(data,query)
        for r in data[111:]:r["x"]=[1e30]*18;r["label"]=2
        after=forecast(data,query)
        self.assertEqual(before["C"],after["C"])
        self.assertEqual(before["center"],after["center"])

    def test_future_label_quality_does_not_filter_predictions(self):
        data=points();query=copy.deepcopy(data[-1])
        before=forecast(data,query)
        query["label_status"]="future_path_gap_or_quarantine";query["label"]=None
        after=forecast(data,query)
        self.assertEqual(before["C"],after["C"])
        self.assertEqual(after["status"],"predicted")

    def test_k100_no_small_library_substitution(self):
        data=points(99)
        query=dict(data[-1],t_ms=START+200*DAY)
        self.assertEqual(forecast(data,query)["status"],"insufficient_mature_train_library")
        with self.assertRaises(ValueError):knn(data,query,k=10)

    def test_same_state_trend_baseline_is_separate_from_knn(self):
        data=points();query=dict(data[-1],MA_4h="unseen")
        result=forecast(data,query)
        self.assertIsNone(result["B"])
        self.assertIsNotNone(result["C"])

    def test_constant_features_have_unit_scale(self):
        data=points(101)
        for r in data:r["x"]=[7.0]*18
        query=dict(data[-1],t_ms=START+200*DAY)
        result=knn(data,query)
        self.assertEqual(result["scale"],[1.0]*18)
        self.assertEqual(result["mean_distance"],0)
        self.assertEqual([r["t_ms"] for r in result["neighbors"]],[r["t_ms"] for r in data[:100]])

    def test_scaler_is_library_population_std(self):
        data=points(101);query=dict(data[-1],t_ms=START+200*DAY)
        result=knn(data,query)
        self.assertAlmostEqual(result["center"][0],50)
        self.assertAlmostEqual(result["scale"][0],float(np.std(np.arange(101),ddof=0)))

    def test_neighbor_overlapping_labels_rejected(self):
        data=points(100);data[0]["label_end_ms"]+=DAY
        with self.assertRaises(ValueError):knn(data,dict(data[-1],t_ms=START+200*DAY))

    def test_nonoverlap_is_not_claimed_independence(self):
        data=points(100)
        report=overlap(data)
        self.assertEqual(report["label_window_overlap_pairs"],0)
        self.assertEqual(report["maximum_concurrent_label_windows"],1)
        self.assertIn("unknown",report["true_independent_market_trials"])

    def test_data_quarantine_preserves_timestamp_and_zero_volume_issues(self):
        fields=["symbol","interval","open_time","close_time","is_closed","source","open","high","low","close","volume"]
        rows=[]
        for i in range(3):
            t=START+i*H
            rows.append(dict(symbol="BTCUSDT",interval="1h",open_time=t,close_time=t+H-1,is_closed="true",
                             source="Binance Spot REST API",open="100",high="101",low="99",close="100",volume="1"))
        rows[0]["close_time"]-=1;rows[1]["volume"]="0"
        raw=io.StringIO();w=csv.DictWriter(raw,fieldnames=fields);w.writeheader();w.writerows(rows)
        good,bad,stats=clean_rows(raw.getvalue().encode(),"1h",START+DAY)
        self.assertEqual(len(good),1)
        self.assertEqual(set(r["reasons"] for r in bad),{"TIMESTAMP","ZERO_VOLUME"})
        self.assertEqual(stats["raw_rows"],3)

    def test_target_does_not_cross_split_or_fill_missing_bars(self):
        from p1_candlestick_research import Candle
        bars={START+(i-1)*H:Candle(START+(i-1)*H,100,105,95,100,1) for i in range(25)}
        self.assertEqual(target_at(bars,START,START+DAY)["label_status"],"cross_split_purged")
        del bars[START+5*H]
        self.assertEqual(target_at(bars,START,START+3*DAY)["label_status"],"future_path_gap_or_quarantine")

    def test_exact_decimal_return_band_and_excursion(self):
        from p1_candlestick_research import Candle
        bars={START+(i-1)*H:Candle(START+(i-1)*H,"100","105","95","100",1) for i in range(25)}
        bars[START+23*H]=Candle(START+23*H,"100","105","95","100.3",1)
        result=target_at(bars,START,START+3*DAY)
        self.assertEqual(result["label"],1)
        self.assertAlmostEqual(result["mfe_24h_pct"],5)
        self.assertAlmostEqual(result["mae_24h_pct"],5)

    def test_paired_block_bootstrap_fixed_seed_and_empty_blocks(self):
        rows=[dict(t_ms=START+i*DAY) for i in range(10)]
        a=bootstrap(rows,[.1]*10,START,START+84*DAY)
        b=bootstrap(rows,[.1]*10,START,START+84*DAY)
        self.assertEqual(a,b)
        self.assertEqual(a["calendar_blocks"],3)
        self.assertEqual(a["nonempty_blocks"],1)
        self.assertAlmostEqual(a["low95"],.1)
        self.assertLess(a["valid_resamples"],1000)

    def test_ess_does_not_exceed_sample_count(self):
        times=[START+i*DAY for i in range(100)]
        self.assertLessEqual(effective_n(times,np.sin(np.arange(100)/20)),100)
        self.assertGreater(effective_n(times,np.sin(np.arange(100)/20)),0)

if __name__=="__main__":unittest.main()
