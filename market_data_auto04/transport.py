"""Bounded public-only HTTP client. No proxies, redirects, authentication or private routes."""
import email.utils
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

from .common import canonical, now_ms

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def validate_request(method, url, payload):
    u = urllib.parse.urlsplit(url)
    if u.scheme != "https" or u.username or u.password or u.fragment or u.port not in (None, 443):
        raise ValueError("only allowlisted HTTPS public endpoints")
    query = urllib.parse.parse_qs(u.query, strict_parsing=True)
    if u.netloc == "api.kraken.com" and u.path == "/0/public/OHLC" and method == "GET":
        if set(query) != {"pair", "interval"} or query["pair"] != ["XBTUSD"] or query["interval"] not in (["60"], ["240"], ["1440"]):
            raise ValueError("Kraken public BTC closed-candle scope only")
        if payload is not None:
            raise ValueError("unexpected request body")
    elif u.netloc == "api.hyperliquid.xyz" and u.path == "/info" and method == "POST":
        if query or payload != {"type": "metaAndAssetCtxs"}:
            raise ValueError("Hyperliquid public metadata request only")
    elif u.netloc == "www.deribit.com" and method == "GET":
        allowed = {"/api/v2/public/ticker": {"instrument_name": ["BTC-PERPETUAL"]},
                   "/api/v2/public/get_index_price": {"index_name": ["btc_usd"]}}
        if u.path not in allowed or query != allowed[u.path] or payload is not None:
            raise ValueError("Deribit public BTC endpoint only")
    else:
        raise ValueError("endpoint not allowlisted")

class Transport:
    def __init__(self, store, clock=now_ms, sleep=time.sleep, opener=None,
                 timeout=20, attempts=3, max_wait=30, max_bytes=5_000_000):
        if not (0 < timeout <= 30 and 1 <= attempts <= 3 and 0 <= max_wait <= 30):
            raise ValueError("invalid bounded transport settings")
        self.store, self.clock, self.sleep = store, clock, sleep
        self.opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        self.timeout, self.attempts, self.max_wait, self.max_bytes = timeout, attempts, max_wait, max_bytes
        self.last_started = None

    def get(self, run, p, method, url, payload=None):
        validate_request(method, url, payload)
        if self.store.blocked(p["source_id"]):
            self.store.issue(run, "SOURCE_STOPPED", {"reason": "persisted HTTP 403/451 block"}, p["source_id"])
            return None
        result = None
        for attempt in range(self.attempts):
            if self.last_started is not None:
                delay = max(0, 1000 - (self.clock() - self.last_started)) / 1000
                if delay:
                    self.sleep(delay)
            started = self.clock()
            self.last_started = started
            receipt = dict(method=method, url=url, request=payload, requested_ms=started,
                           headers={}, body=b"", status=None, error=None, detail=None)
            req = urllib.request.Request(url, data=None if payload is None else canonical(payload).encode(),
                    method=method, headers={"User-Agent": "btc-market-lab-public-data/04",
                                             "Content-Type": "application/json", "Accept": "application/json"})
            try:
                try:
                    response = self.opener.open(req, timeout=self.timeout)
                except urllib.error.HTTPError as exc:
                    response = exc
                with response:
                    receipt["status"] = response.code
                    receipt["headers"] = {k.lower(): v for k, v in response.headers.items()
                                           if k.lower() in ("content-type", "date", "retry-after")}
                    receipt["body"] = response.read(self.max_bytes + 1)
                if len(receipt["body"]) > self.max_bytes:
                    receipt["error"] = "RESPONSE_TOO_LARGE"
                    receipt["detail"] = "stored bytes are a capped prefix; never eligible for normalization"
                elif receipt["status"] != 200:
                    receipt["error"] = "HTTP_" + str(receipt["status"])
            except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
                receipt["error"] = "NETWORK"
                receipt["detail"] = type(exc).__name__
            received = self.clock()
            if received < started:
                # Keep the real anomalous receipt in a quality issue; do not invent a receive time.
                self.store.issue(run, "CLOCK_REVERSED", {"requested_ms": started, "received_ms": received},
                                 p["source_id"], severity="error", at=started)
                return None
            receipt["received_ms"] = received
            raw_id = self.store.raw(run, p, receipt, "real")
            result = (receipt, raw_id)
            if receipt["status"] in (403, 451):
                self.store.block(p["source_id"], receipt["status"], received)
                self.store.issue(run, "SOURCE_ACCESS_BLOCKED", {"http_status": receipt["status"]},
                                 p["source_id"], raw_id, severity="error")
                break
            if receipt["error"] is None:
                break
            self.store.issue(run, receipt["error"], {"attempt": attempt + 1, "detail": receipt["detail"]},
                             p["source_id"], raw_id)
            retryable = (receipt["error"] == "NETWORK" or receipt["status"] == 429 or
                         receipt["status"] is not None and 500 <= receipt["status"] < 600)
            if not retryable or attempt + 1 == self.attempts:
                break
            wait = 2 ** (attempt + 1)
            if receipt["status"] == 429:
                header = receipt["headers"].get("retry-after")
                if header is not None:
                    try:
                        wait = float(header)
                    except ValueError:
                        try:
                            wait = (email.utils.parsedate_to_datetime(header).timestamp() * 1000 - received) / 1000
                        except (ValueError, TypeError, OverflowError):
                            wait = 2 ** (attempt + 1)
                    wait = max(0, wait)
            if not __import__("math").isfinite(wait) or wait > self.max_wait:
                self.store.issue(run, "RETRY_WAIT_EXCEEDS_BUDGET", {"retry_after": str(wait)},
                                 p["source_id"], raw_id)
                break
            self.sleep(wait)
        return result
