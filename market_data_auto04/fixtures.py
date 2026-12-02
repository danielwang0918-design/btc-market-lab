"""Deliberately synthetic integration fixtures; never presented as observed market prices."""
from .common import canonical
from .collector import normalize
from .sources import profile

# Whole UTC-day boundary; fixed clock independent of the runner date.
FIXED_MS = 1767225600000  # 2026-01-01T00:00:00Z
FIXTURE_LABEL = "SYNTHETIC_ONLY_NOT_REAL_MARKET_DATA"

def candle_payload(timeframe, *, unclosed=True):
    step = {"1h": 3600000, "4h": 14400000, "1d": 86400000}[timeframe]
    rows = [[(FIXED_MS - 2 * step) // 1000, "100", "110", "90", "105", "102", "10", 12],
            [(FIXED_MS - step) // 1000, "105", "115", "100", "110", "108", "12", 14]]
    if unclosed:
        rows.append([FIXED_MS // 1000, "110", "120", "100", "115", "112", "3", 4])
    return {"error": [], "result": {"XXBTZUSD": rows, "last": FIXED_MS // 1000}}

def hyper_payload():
    return [{"universe": [{"name": "BTC"}]},
            [{"openInterest": "100", "funding": "0.00001", "premium": "0.00002", "markPx": "110"}]]

def deribit_payload(tag="ticker"):
    result = ({"instrument_name": "BTC-PERPETUAL", "timestamp": FIXED_MS,
               "open_interest": 1000, "funding_8h": "0.0001", "current_funding": "0.00002",
               "mark_price": "110", "index_price": "109"} if tag == "ticker" else {"index_price": "109"})
    return {"jsonrpc": "2.0", "result": result, "usOut": FIXED_MS * 1000}

def replay(store, run, received=FIXED_MS + 1000):
    results = []
    for name, tags in (("kraken", ("1h", "4h", "1d")),
                       ("hyperliquid", ("context",)), ("deribit", ("ticker", "index"))):
        p = profile(name, synthetic=True)
        store.register(p)
        for tag in tags:
            payload = (candle_payload(tag) if name == "kraken" else
                       hyper_payload() if name == "hyperliquid" else deribit_payload(tag))
            receipt = dict(method="FIXTURE", url="synthetic://" + name + "/" + tag,
                           request={"label": FIXTURE_LABEL}, requested_ms=received - 1,
                           received_ms=received, status=200, headers={}, body=canonical(payload).encode())
            raw_id = store.raw(run, p, receipt, "synthetic")
            results.append(normalize(store, run, p, raw_id, receipt, tag))
    return results
