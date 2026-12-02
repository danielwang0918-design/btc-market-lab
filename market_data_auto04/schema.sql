PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS data_sources (
 source_id TEXT PRIMARY KEY, exchange TEXT NOT NULL, symbol TEXT NOT NULL,
 native_symbol TEXT NOT NULL, product_type TEXT NOT NULL,
 native_units_json TEXT NOT NULL, documentation_json TEXT NOT NULL,
 collection_permission TEXT NOT NULL, research_permission TEXT NOT NULL,
 artifact_permission TEXT NOT NULL, units_verified INTEGER NOT NULL CHECK(units_verified IN (0,1)),
 profile_sha256 TEXT NOT NULL, access_state TEXT NOT NULL DEFAULT 'active'
 CHECK(access_state IN ('active','blocked_403','blocked_451')),
 blocked_at_ms INTEGER, block_reason TEXT
);
CREATE TABLE IF NOT EXISTS collection_runs (
 run_id TEXT PRIMARY KEY, github_run_id TEXT, code_commit TEXT NOT NULL,
 mode TEXT NOT NULL CHECK(mode IN ('synthetic','real')),
 started_ms INTEGER NOT NULL, finished_ms INTEGER,
 status TEXT NOT NULL, parent_backup_sha256 TEXT, summary_json TEXT
);
CREATE TABLE IF NOT EXISTS raw_responses (
 raw_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES collection_runs(run_id),
 source_id TEXT NOT NULL REFERENCES data_sources(source_id),
 exchange TEXT NOT NULL, symbol TEXT NOT NULL, native_symbol TEXT NOT NULL,
 product_type TEXT NOT NULL, native_units_json TEXT NOT NULL,
 data_kind TEXT NOT NULL CHECK(data_kind IN ('synthetic','real')),
 method TEXT NOT NULL, url TEXT NOT NULL, request_json TEXT,
 requested_ms INTEGER NOT NULL, received_ms INTEGER NOT NULL,
 http_status INTEGER, response_headers_json TEXT NOT NULL,
 body BLOB NOT NULL, body_sha256 TEXT NOT NULL, body_bytes INTEGER NOT NULL,
 error_class TEXT, error_detail TEXT
);
CREATE TABLE IF NOT EXISTS market_candles (
 record_id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES data_sources(source_id),
 raw_id TEXT NOT NULL REFERENCES raw_responses(raw_id),
 exchange TEXT NOT NULL, symbol TEXT NOT NULL, native_symbol TEXT NOT NULL,
 product_type TEXT NOT NULL, data_kind TEXT NOT NULL,
 timeframe TEXT NOT NULL CHECK(timeframe IN ('1h','4h','1d')),
 open_ms INTEGER NOT NULL, close_exclusive_ms INTEGER NOT NULL,
 exchange_observed_ms INTEGER, observation_status TEXT NOT NULL,
 received_ms INTEGER NOT NULL, available_at_ms INTEGER NOT NULL,
 open TEXT NOT NULL, high TEXT NOT NULL, low TEXT NOT NULL, close TEXT NOT NULL,
 volume TEXT NOT NULL, native_unit TEXT NOT NULL, price_unit TEXT NOT NULL,
 vwap TEXT, trade_count INTEGER, provenance TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
 CHECK(available_at_ms>=received_ms AND available_at_ms>=close_exclusive_ms),
 CHECK(exchange_observed_ms IS NULL OR available_at_ms>=exchange_observed_ms),
 CHECK(close_exclusive_ms-open_ms=CASE timeframe
 WHEN '1h' THEN 3600000 WHEN '4h' THEN 14400000 WHEN '1d' THEN 86400000 END),
 UNIQUE(source_id,symbol,product_type,timeframe,open_ms)
);
CREATE TABLE IF NOT EXISTS derivative_snapshots (
 record_id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES data_sources(source_id),
 raw_id TEXT NOT NULL REFERENCES raw_responses(raw_id),
 exchange TEXT NOT NULL, symbol TEXT NOT NULL, native_symbol TEXT NOT NULL,
 product_type TEXT NOT NULL, data_kind TEXT NOT NULL, metric TEXT NOT NULL,
 value TEXT NOT NULL, native_unit TEXT NOT NULL,
 exchange_observed_ms INTEGER, container_timestamp_ms INTEGER,
 observation_status TEXT NOT NULL, received_ms INTEGER NOT NULL,
 available_at_ms INTEGER NOT NULL, provenance TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
 CHECK(available_at_ms>=received_ms),
 CHECK(exchange_observed_ms IS NULL OR available_at_ms>=exchange_observed_ms)
);
CREATE TABLE IF NOT EXISTS data_quality_issues (
 issue_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES collection_runs(run_id),
 source_id TEXT REFERENCES data_sources(source_id), raw_id TEXT REFERENCES raw_responses(raw_id),
 detected_ms INTEGER NOT NULL, severity TEXT NOT NULL, code TEXT NOT NULL,
 record_key TEXT, detail_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS backup_manifest (
 backup_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES collection_runs(run_id),
 created_ms INTEGER NOT NULL, sqlite_file TEXT NOT NULL,
 external_manifest_file TEXT NOT NULL, logical_sha256 TEXT
);
CREATE VIEW IF NOT EXISTS research_market_candles AS
 SELECT m.* FROM market_candles m JOIN data_sources s USING(source_id)
 WHERE m.data_kind='real' AND s.research_permission='approved' AND s.units_verified=1;
CREATE VIEW IF NOT EXISTS research_derivative_snapshots AS
 SELECT m.* FROM derivative_snapshots m JOIN data_sources s USING(source_id)
 WHERE m.data_kind='real' AND s.research_permission='approved' AND s.units_verified=1;

CREATE INDEX IF NOT EXISTS derivative_asof ON derivative_snapshots(source_id,metric,available_at_ms);
CREATE INDEX IF NOT EXISTS candle_asof ON market_candles(source_id,timeframe,available_at_ms);
CREATE TRIGGER IF NOT EXISTS raw_no_update BEFORE UPDATE ON raw_responses BEGIN SELECT RAISE(ABORT,'immutable raw response'); END;
CREATE TRIGGER IF NOT EXISTS raw_no_delete BEFORE DELETE ON raw_responses BEGIN SELECT RAISE(ABORT,'immutable raw response'); END;
CREATE TRIGGER IF NOT EXISTS candles_no_update BEFORE UPDATE ON market_candles BEGIN SELECT RAISE(ABORT,'immutable candle'); END;
CREATE TRIGGER IF NOT EXISTS candles_no_delete BEFORE DELETE ON market_candles BEGIN SELECT RAISE(ABORT,'immutable candle'); END;
CREATE TRIGGER IF NOT EXISTS derivatives_no_update BEFORE UPDATE ON derivative_snapshots BEGIN SELECT RAISE(ABORT,'immutable snapshot'); END;
CREATE TRIGGER IF NOT EXISTS derivatives_no_delete BEFORE DELETE ON derivative_snapshots BEGIN SELECT RAISE(ABORT,'immutable snapshot'); END;
PRAGMA user_version=1;
