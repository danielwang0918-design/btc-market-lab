"""Offline acceptance tests; all prices and HTTP responses here are synthetic."""
import copy
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from market_data_auto04 import kraken, hyperliquid, deribit
from market_data_auto04.collector import collect, normalize
from market_data_auto04.common import canonical, digest, number, value_hash
from market_data_auto04.fixtures import FIXED_MS, candle_payload, hyper_payload, deribit_payload, replay
from market_data_auto04.sources import profile
from market_data_auto04.store import Store, backup, restore
from market_data_auto04.transport import Transport, validate_request

class Response(io.BytesIO):
    def __init__(self, code, body=b"{}", headers=None):
        super().__init__(body)
        self.code, self.headers = code, headers or {}

class Opener:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), 0
    def open(self, request, timeout):
        self.calls += 1
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

class Clock:
    def __init__(self):
        self.value, self.waits = FIXED_MS + 1000, []
    def __call__(self):
        return self.value
    def sleep(self, seconds):
        self.waits.append(seconds)
        self.value += int(seconds * 1000)

class MarketDataAuto04Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = Store(self.root / "data.sqlite")
        self.run = self.store.start("synthetic", at=FIXED_MS)
        self.p = profile("kraken", synthetic=True)
        self.store.register(self.p)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def raw(self, p, payload, run=None, received=FIXED_MS + 1000, kind="synthetic"):
        self.store.register(p)
        receipt = dict(method="FIXTURE", url="synthetic://fixture", requested_ms=received - 1,
                       received_ms=received, status=200, headers={}, body=canonical(payload).encode())
        return self.store.raw(run or self.run, p, receipt, kind), receipt

    def transport(self, responses, name="kraken"):
        p = profile(name)
        self.store.register(p)
        run = self.store.start("real", at=FIXED_MS)
        clock, opener = Clock(), Opener(responses)
        return Transport(self.store, clock, clock.sleep, opener), p, run, clock, opener

    def http(self, client, run, p):
        if p["exchange"] == "hyperliquid":
            return client.get(run, p, "POST", "https://api.hyperliquid.xyz/info", {"type": "metaAndAssetCtxs"})
        return client.get(run, p, "GET", "https://api.kraken.com/0/public/OHLC?pair=XBTUSD&interval=60")

    def test_repeated_collection_preserves_market_counts_and_raw_receipts(self):
        replay(self.store, self.run)
        before = self.store.counts()
        next_run = self.store.start("synthetic")
        results = replay(self.store, next_run, FIXED_MS + 2000)
        after = self.store.counts()
        self.assertEqual(after["market_candles"], 6)
        self.assertEqual(after["market_candles"], before["market_candles"])
        self.assertEqual(after["derivative_snapshots"], before["derivative_snapshots"])
        self.assertEqual(after["raw_responses"], before["raw_responses"] + 6)
        self.assertTrue(all(r["inserted"] == 0 for r in results))

    def test_unclosed_candles_excluded_for_every_interval(self):
        for tf in ("1h", "4h", "1d"):
            records, issues = kraken.parse(candle_payload(tf), self.p, FIXED_MS + 1000, tf)
            self.assertEqual(len(records), 2)
            self.assertTrue(all(r["close_exclusive_ms"] <= FIXED_MS + 1000 for r in records))
            self.assertIn("UNCLOSED_CANDLE_EXCLUDED", [i[0] for i in issues])

    def test_last_kraken_row_never_assumed_committed(self):
        records, _ = kraken.parse(candle_payload("1h", unclosed=False), self.p, FIXED_MS + 1000, "1h")
        self.assertEqual(len(records), 1)

    def test_missing_snapshot_field_is_audited_never_zero(self):
        p = profile("hyperliquid", synthetic=True)
        payload = hyper_payload()
        del payload[1][0]["funding"]
        rid, receipt = self.raw(p, payload)
        normalize(self.store, self.run, p, rid, receipt, "context")
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM derivative_snapshots WHERE metric='funding'").fetchone()[0], 0)
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM data_quality_issues WHERE code='MISSING_FIELD'").fetchone()[0], 1)

    def test_missing_ohlc_field_rejects_batch_but_preserves_raw(self):
        payload = candle_payload("1h")
        payload["result"]["XXBTZUSD"][0].pop()
        rid, receipt = self.raw(self.p, payload)
        result = normalize(self.store, self.run, self.p, rid, receipt, "1h")
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(self.store.counts()["market_candles"], 0)
        self.assertEqual(self.store.counts()["raw_responses"], 1)

    def test_http_403_stops_and_persists_block(self):
        t, p, r, _, op = self.transport([Response(403)])
        self.http(t, r, p)
        self.assertIsNone(self.http(t, r, p))
        self.assertEqual(op.calls, 1)
        self.assertTrue(self.store.blocked(p["source_id"]))

    def test_http_451_stops_other_endpoints_of_same_source(self):
        t, p, r, _, op = self.transport([Response(451)], "hyperliquid")
        self.http(t, r, p)
        fresh = Transport(self.store, opener=op)
        self.assertIsNone(self.http(fresh, r, p))
        self.assertEqual(op.calls, 1)

    def test_http_429_honors_retry_after(self):
        t, p, r, clock, op = self.transport([Response(429, headers={"Retry-After": "7"}), Response(200)])
        result = self.http(t, r, p)
        self.assertEqual(result[0]["status"], 200)
        self.assertIn(7, clock.waits)
        self.assertEqual(op.calls, 2)
        self.assertEqual(self.store.counts()["raw_responses"], 2)

    def test_http_429_long_retry_after_stops_without_early_retry(self):
        t, p, r, clock, op = self.transport([Response(429, headers={"Retry-After": "120"})])
        self.http(t, r, p)
        self.assertEqual(op.calls, 1)
        self.assertNotIn(120, clock.waits)

    def test_transient_errors_have_finite_retries(self):
        t, p, r, _, op = self.transport([Response(503), Response(503), Response(503)])
        self.http(t, r, p)
        self.assertEqual(op.calls, 3)
        self.assertEqual(self.store.counts()["raw_responses"], 3)

    def test_redirect_not_treated_as_success(self):
        t, p, r, _, op = self.transport([Response(302, headers={"Location": "https://example.invalid"})])
        result = self.http(t, r, p)
        self.assertEqual(result[0]["status"], 302)
        self.assertEqual(op.calls, 1)

    def test_private_routes_and_proxy_hosts_rejected(self):
        for method, url, payload in [
            ("POST", "https://api.hyperliquid.xyz/exchange", {"action": {}}),
            ("POST", "https://api.hyperliquid.xyz/info", {"type": "clearinghouseState", "user": "fake"}),
            ("GET", "https://proxy.invalid/0/public/OHLC?pair=XBTUSD&interval=60", None),
            ("GET", "https://www.deribit.com/api/v2/private/buy?amount=1", None)]:
            with self.assertRaises(ValueError):
                validate_request(method, url, payload)

    def test_timestamp_alignment_and_future_candle(self):
        payload = candle_payload("1h")
        payload["result"]["XXBTZUSD"][0][0] += 1
        with self.assertRaises(ValueError):
            kraken.parse(payload, self.p, FIXED_MS + 1000, "1h")
        payload = candle_payload("1h")
        payload["result"]["XXBTZUSD"][-1][0] += 3600
        records, issues = kraken.parse(payload, self.p, FIXED_MS + 1000, "1h")
        self.assertEqual(len(records), 2)
        self.assertIn("FUTURE_CANDLE_REJECTED", [i[0] for i in issues])

    def test_future_deribit_timestamp_rejected(self):
        payload = deribit_payload()
        payload["result"]["timestamp"] += 10000
        with self.assertRaises(ValueError):
            deribit.parse(payload, profile("deribit"), FIXED_MS, "ticker")

    def test_clock_rollback_keeps_anomaly_not_invented_time(self):
        t, p, r, _, op = self.transport([Response(200)])
        values = iter((FIXED_MS, FIXED_MS - 1))
        t.clock = lambda: next(values)
        self.assertIsNone(self.http(t, r, p))
        self.assertEqual(self.store.counts()["raw_responses"], 0)
        self.assertEqual(self.store.db.execute("SELECT code FROM data_quality_issues").fetchone()[0], "CLOCK_REVERSED")

    def test_native_unit_isolation(self):
        replay(self.store, self.run)
        units = self.store.db.execute("SELECT DISTINCT exchange,native_unit FROM derivative_snapshots WHERE metric='open_interest' ORDER BY exchange").fetchall()
        self.assertEqual([tuple(r) for r in units], [("deribit", "USD"), ("hyperliquid", "API_native_unconfirmed")])

    def test_wrong_native_unit_rejected(self):
        rid, _ = self.raw(self.p, candle_payload("1h"))
        records, _ = kraken.parse(candle_payload("1h"), self.p, FIXED_MS + 1000, "1h")
        records[0]["native_unit"] = "USD"
        with self.assertRaises(ValueError):
            self.store.ingest(self.p, rid, records)
        self.assertEqual(self.store.counts()["market_candles"], 0)

    def test_raw_response_is_immutable(self):
        rid, _ = self.raw(self.p, candle_payload("1h"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.db.execute("UPDATE raw_responses SET body=? WHERE raw_id=?", (b"changed", rid))
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.db.execute("DELETE FROM raw_responses WHERE raw_id=?", (rid,))

    def test_offline_raw_tamper_is_detected(self):
        rid, _ = self.raw(self.p, candle_payload("1h"))
        self.store.db.execute("DROP TRIGGER raw_no_update")
        self.store.db.execute("UPDATE raw_responses SET body=? WHERE raw_id=?", (b"tampered", rid))
        result = self.store.audit()
        self.assertFalse(result["ok"])
        self.assertIn("RAW_SHA256_MISMATCH", [e["code"] for e in result["errors"]])

    def test_exported_raw_tamper_not_overwritten(self):
        rid, _ = self.raw(self.p, candle_payload("1h"))
        self.store.export_raw(self.root / "raw")
        path = self.root / "raw" / (rid + ".body")
        path.write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            self.store.export_raw(self.root / "raw")
        self.assertEqual(path.read_bytes(), b"tampered")

    def test_sqlite_transaction_rollback_keeps_raw_evidence(self):
        rid, _ = self.raw(self.p, candle_payload("1h"))
        records, _ = kraken.parse(candle_payload("1h"), self.p, FIXED_MS + 1000, "1h")
        records[1]["close_exclusive_ms"] += 1
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.ingest(self.p, rid, records)
        self.assertEqual(self.store.counts()["market_candles"], 0)
        self.assertEqual(self.store.counts()["raw_responses"], 1)

    def test_conflicting_duplicate_never_overwrites_original(self):
        rid, receipt = self.raw(self.p, candle_payload("1h"))
        normalize(self.store, self.run, self.p, rid, receipt, "1h")
        payload = candle_payload("1h")
        payload["result"]["XXBTZUSD"][0][4] = "106"
        rid, receipt = self.raw(self.p, payload)
        result = normalize(self.store, self.run, self.p, rid, receipt, "1h")
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(self.store.db.execute("SELECT close FROM market_candles ORDER BY open_ms LIMIT 1").fetchone()[0], "105")
        self.assertEqual(self.store.counts()["raw_responses"], 2)

    def test_database_backup_restore_verifies_bytes_and_contents(self):
        replay(self.store, self.run)
        path = self.root / "backup.sqlite"
        manifest = backup(self.store, path, self.run)
        self.assertEqual(manifest["database_sha256"], digest(path.read_bytes()))
        restore(path, path.with_suffix(".sqlite.json"), self.root / "restored.sqlite")
        restored = Store(self.root / "restored.sqlite")
        try:
            self.assertTrue(restored.audit()["ok"])
            self.assertEqual(restored.counts(), self.store.counts())
        finally:
            restored.close()

    def test_corrupt_backup_rejected(self):
        path = self.root / "backup.sqlite"
        backup(self.store, path, self.run)
        with path.open("ab") as out:
            out.write(b"corruption")
        with self.assertRaises(ValueError):
            restore(path, path.with_suffix(".sqlite.json"), self.root / "restored.sqlite")

    def test_backup_refuses_overwrite_or_active_transaction(self):
        path = self.root / "backup.sqlite"
        with self.store.transaction():
            with self.assertRaises(ValueError):
                backup(self.store, path, self.run)
        backup(self.store, path, self.run)
        with self.assertRaises(ValueError):
            backup(self.store, path, self.run)

    def test_exchange_records_remain_separate(self):
        replay(self.store, self.run)
        rows = self.store.db.execute("SELECT exchange,COUNT(*) FROM derivative_snapshots WHERE metric='mark_price' GROUP BY exchange").fetchall()
        self.assertEqual(dict(rows), {"deribit": 1, "hyperliquid": 1})

    def test_cross_process_restore_replay_is_idempotent(self):
        replay(self.store, self.run)
        before = self.store.counts()
        path = self.root / "backup.sqlite"
        backup(self.store, path, self.run)
        restore(path, path.with_suffix(".sqlite.json"), self.root / "next.sqlite")
        second = Store(self.root / "next.sqlite")
        try:
            run = second.start("synthetic", parent=digest(path.read_bytes()))
            replay(second, run, FIXED_MS + 3000)
            after = second.counts()
            self.assertEqual(after["market_candles"], before["market_candles"])
            self.assertEqual(after["derivative_snapshots"], before["derivative_snapshots"])
            self.assertEqual(after["raw_responses"], before["raw_responses"] + 6)
        finally:
            second.close()

    def test_no_lookahead_before_first_receive_time(self):
        p = profile("kraken")
        p.update(research_permission="approved", artifact_permission="approved")
        p["profile_sha256"] = value_hash({k:v for k,v in p.items() if k != "profile_sha256"})
        run = self.store.start("real")
        rid, receipt = self.raw(p, candle_payload("1h"), run=run, kind="real")
        normalize(self.store, run, p, rid, receipt, "1h")
        self.assertEqual(self.store.asof("research_market_candles", FIXED_MS), [])
        self.assertEqual(len(self.store.asof("research_market_candles", FIXED_MS + 1000)), 2)
        provenance = self.store.asof("research_market_candles", FIXED_MS + 1000)[0]["provenance"]
        self.assertEqual(provenance, "retrospective_backfill")

    def test_synthetic_and_unapproved_sources_excluded_from_research(self):
        replay(self.store, self.run)
        self.assertEqual(self.store.asof("research_market_candles", FIXED_MS + 10000), [])
        p = profile("hyperliquid")
        run = self.store.start("real")
        rid, receipt = self.raw(p, hyper_payload(), run=run, kind="real")
        normalize(self.store, run, p, rid, receipt, "context")
        self.assertEqual(self.store.asof("research_derivative_snapshots", FIXED_MS + 10000), [])

    def test_permissions_gate_prevents_unapproved_smoke_requests(self):
        t, p, run, _, op = self.transport([])
        result = collect(self.store, run, p, t)
        self.assertEqual(result["status"], "skipped")
        self.assertEqual(op.calls, 0)
        self.assertEqual(result["reason"], "RAW_ARTIFACT_PERMISSION_PENDING")

    def test_unknown_observation_time_is_null_and_oi_delay_visible(self):
        records, issues = deribit.parse(deribit_payload(), profile("deribit"), FIXED_MS + 1000, "ticker")
        oi = next(r for r in records if r["metric"] == "open_interest")
        self.assertIsNone(oi["exchange_observed_ms"])
        self.assertEqual(oi["observation_status"], "effective_time_missing_delayed_8h")
        self.assertIn("OI_DELAYED_8H", [i[0] for i in issues])
        hyper, _ = hyperliquid.parse(hyper_payload(), profile("hyperliquid"), FIXED_MS, "context")
        self.assertTrue(all(r["exchange_observed_ms"] is None for r in hyper))

    def test_nonfinite_and_null_numeric_values_rejected(self):
        for val in (None, True, "NaN", "Infinity", "-Infinity"):
            with self.assertRaises(ValueError):
                number(val)
        self.assertEqual(number("0"), "0")

if __name__ == "__main__":
    unittest.main()
