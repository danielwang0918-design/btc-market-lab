"""Kraken native BTC/USD 1H, 4H and 1D OHLC, preserving base-volume units."""
from .common import INTERVALS, number, timestamp, value_hash

def requests():
    return [("GET", "https://api.kraken.com/0/public/OHLC?pair=XBTUSD&interval=" + str(n), None, tf)
            for tf, n in (("1h", 60), ("4h", 240), ("1d", 1440))]

def parse(payload, p, received, timeframe):
    if payload.get("error"):
        raise ValueError("Kraken API error: " + str(payload["error"]))
    result = payload["result"]
    keys = [k for k in result if k != "last"]
    if keys != ["XXBTZUSD"]:
        raise ValueError("unexpected Kraken market identity")
    rows = result["XXBTZUSD"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("missing Kraken candle rows")
    records, issues, seen = [], [], set()
    step = INTERVALS[timeframe]
    prior = None
    for index, row in enumerate(rows):
        if not isinstance(row, list) or len(row) != 8:
            raise ValueError("Kraken OHLC row must contain eight native fields")
        opened = timestamp(int(number(row[0], nonnegative=True)) * 1000)
        if opened % step:
            raise ValueError("unaligned candle timestamp")
        if opened in seen or prior is not None and opened < prior:
            raise ValueError("duplicate or unordered source candle")
        seen.add(opened)
        prior = opened
        if opened > received:
            issues.append(("FUTURE_CANDLE_REJECTED", {"open_ms": opened}))
            continue
        if index == len(rows) - 1 or opened + step > received:
            issues.append(("UNCLOSED_CANDLE_EXCLUDED", {"open_ms": opened}))
            continue
        o, h, l, c = [number(v, positive=True) for v in row[1:5]]
        from decimal import Decimal
        if Decimal(h) < max(map(Decimal, (o, l, c))) or Decimal(l) > min(map(Decimal, (o, h, c))):
            raise ValueError("OHLC price bounds invalid")
        volume, vwap = number(row[6], nonnegative=True), number(row[5], positive=True)
        trades = number(row[7], nonnegative=True)
        if "." in trades:
            raise ValueError("fractional trade count")
        native = dict(timeframe=timeframe, open_ms=opened, close_exclusive_ms=opened + step,
                      open=o, high=h, low=l, close=c, volume=volume, native_unit="BTC",
                      price_unit="USD/BTC", vwap=vwap, trade_count=int(trades))
        rid = value_hash([p["source_id"], p["symbol"], p["product_type"], timeframe, opened])
        records.append(dict(_table="market_candles", record_id=rid,
                            payload_sha256=value_hash(native), **native,
                            exchange_observed_ms=None, observation_status="exchange_publication_time_missing",
                            received_ms=received, available_at_ms=received,
                            provenance="retrospective_backfill"))
        if volume == "0":
            issues.append(("ZERO_VOLUME", {"open_ms": opened, "timeframe": timeframe}))
    for left, right in zip(records, records[1:]):
        gap = right["open_ms"] - left["open_ms"]
        if gap > step:
            issues.append(("MISSING_CANDLES", {"after_ms": left["open_ms"], "before_ms": right["open_ms"],
                                              "missing": gap // step - 1, "timeframe": timeframe}))
    issues.append(("HISTORY_LIMIT", {"max_rows": 720, "scope": "latest API window only; older history not certified"}))
    issues.append(("OBSERVATION_TIME_MISSING", {"field": "exchange publication timestamp"}))
    return records, issues
