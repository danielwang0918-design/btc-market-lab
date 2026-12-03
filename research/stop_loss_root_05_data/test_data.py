"""Synthetic parser/transport safety tests, separate from real coverage acceptance."""
import unittest,tempfile,threading,io,urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from .collect import *
def fixture(stamp="2024-12",buy="6",close="101"):
    t=int(datetime.strptime(stamp+"-01","%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()*1000)
    scale=1000 if stamp>="2025-01" else 1
    return [str(t*scale),"100","102","98",close,"10",str((t+H)*scale-1),"1000","42",buy,"600","0"]
def fake_client(root,get):
    c=Transport.__new__(Transport);c.module=SimpleNamespace(get=get);c.out=root
    c.halted=threading.Event();c.lock=threading.Lock();c.rate=threading.Lock();c.last=0;c.http=[]
    return c
class SafetyTests(unittest.TestCase):
    def test_original_input_counts_and_unique_events(self):
        files,windows,manifest,audit,keys=input_plan()
        self.assertEqual(len(windows),1230);self.assertEqual(len(manifest),513);self.assertEqual(sum(map(len,keys.values())),28961)
        self.assertEqual(sum((int(r["window_end_exclusive_ms"])-int(r["window_start_ms"]))//H for r in windows),29520)
    def test_legacy_millisecond_timestamp(self):
        row=fixture();f=parse_row(row,"2024-12",10**15)
        self.assertEqual(f["timestamp_unit"],"ms");self.assertEqual(f["end_ms"]-f["open_ms"],H)
    def test_2025_microseconds_exact_close(self):
        row=fixture("2025-01");f=parse_row(row,"2025-01",10**15)
        self.assertEqual(f["timestamp_unit"],"us");self.assertEqual(int(row[6])+1,f["end_ms"]*1000)
    def test_wrong_units_not_silently_truncated(self):
        row=fixture("2025-01");row[0]=str(int(row[0])+1)
        with self.assertRaises(ValueError):parse_row(row,"2025-01",10**15)
        row=fixture("2025-01");row[6]=str(int(row[6])-1)
        with self.assertRaises(ValueError):parse_row(row,"2025-01",10**15)
    def test_wrong_day_future_and_missing_field(self):
        with self.assertRaises(ValueError):parse_row(fixture("2025-01"),"2025-01-02",10**15)
        with self.assertRaises(ValueError):parse_row(fixture(),"2024-12",0)
        with self.assertRaises(ValueError):parse_row(fixture()[:-1],"2024-12",10**15)
    def test_flow_uses_reported_volume_not_candle_sign(self):
        a=parse_row(fixture(close="99"),"2024-12",10**15);b=parse_row(fixture(close="101"),"2024-12",10**15)
        self.assertEqual(a["delta_base"],"2");self.assertEqual(a["delta_base"],b["delta_base"]);self.assertEqual(a["taker_sell_base"],"4")
    def test_invalid_flow_zero_and_nonfinite_rejected(self):
        for col,val in ((9,"11"),(9,"-1"),(5,"0"),(1,"NaN"),(2,"90")):
            r=fixture();r[col]=val
            with self.assertRaises((ValueError,InvalidOperation)):parse_row(r,"2024-12",10**15)
    def test_exact_ohlcv_comparison(self):
        flow=parse_row(fixture(),"2024-12",10**15)
        old=((D(100),D(102),D(98),D(101),D(10)),2,flow["end_ms"]-1,flow["end_ms"]-1,"true",True)
        self.assertFalse(compare(old,flow));flow["volume_base"]="10.00000001";self.assertIn("volume",compare(old,flow))
    def test_wrong_source_product_and_host_rejected(self):
        r=dict(asset="BTC",month_utc="2024-12",url="https://proxy.invalid/data.zip",checksum_url="https://proxy.invalid/data.zip.CHECKSUM")
        with self.assertRaises(ValueError):validate_url(r)
    def test_403_and_451_stop_all_new_source_requests(self):
        for status in (403,451):
            with tempfile.TemporaryDirectory() as d:
                get=Mock(side_effect=urllib.error.HTTPError("https://data.binance.vision",status,"denied",{},io.BytesIO(b"denied")))
                c=fake_client(Path(d),get)
                with self.assertRaises(urllib.error.HTTPError):c.fetch("https://data.binance.vision/a",Path(d)/"raw","ZIP")
                self.assertTrue(c.halted.is_set())
                with self.assertRaises(Halted):c.fetch("https://data.binance.vision/b",Path(d)/"raw","ZIP")
                self.assertEqual(get.call_count,1)
    def test_429_retry_is_finite_and_preserves_attempts(self):
        with tempfile.TemporaryDirectory() as d,patch("time.sleep"):
            def error():return urllib.error.HTTPError("https://data.binance.vision",429,"rate",{"Retry-After":"1"},io.BytesIO(b"rate"))
            get=Mock(side_effect=[error(),error(),b"ok"]);c=fake_client(Path(d),get)
            data,record=c.fetch("https://data.binance.vision/a",Path(d)/"raw","ZIP")
            self.assertEqual(data,b"ok");self.assertEqual(len(c.http),3);self.assertEqual(get.call_count,3)
    def test_daily_fallback_only_same_venue_and_needed_dates(self):
        row=dict(asset="BTC",month_utc="2025-01",url="official_monthly_parent")
        t=int(fixture("2025-01")[0])//1000
        plan=daily_fallback(row,{t,t+H});self.assertEqual(len(plan),1)
        self.assertTrue(plan[0]["url"].startswith("https://data.binance.vision/data/spot/daily/klines/BTCUSDT/1h/"))
if __name__=="__main__":unittest.main()
