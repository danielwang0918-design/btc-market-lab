"""Reviewed endpoints and explicit permission/unit gates, never an API-key configuration."""
from copy import deepcopy
from .common import value_hash

PROFILES = {
    "kraken": {
        "exchange": "kraken", "symbol": "BTC/USD", "native_symbol": "XBTUSD",
        "product_type": "spot",
        "native_units": {"price": "USD/BTC", "volume": "BTC"},
        "units_verified": 1,
        "documentation": [
            "https://docs.kraken.com/api-reference/market-data/get-ohlc-data",
            "https://support.kraken.com/articles/206548367-what-are-the-api-rate-limits-",
            "https://www.kraken.com/legal/global-terms"],
        "collection_permission": "documented_public_endpoint",
        "research_permission": "pending", "artifact_permission": "pending",
    },
    "hyperliquid": {
        "exchange": "hyperliquid", "symbol": "BTC/USD", "native_symbol": "BTC",
        "product_type": "linear_perpetual",
        "native_units": {"open_interest": "API_native_unconfirmed",
                         "funding": "API_native_funding_period_unconfirmed",
                         "premium": "dimensionless_fraction",
                         "mark_price": "USD/BTC"},
        "units_verified": 0,
        "documentation": [
            "https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint/perpetuals",
            "https://hyperliquid.gitbook.io/hyperliquid-docs/trading/funding",
            "https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/rate-limits-and-user-limits"],
        "collection_permission": "documented_public_endpoint",
        "research_permission": "pending", "artifact_permission": "pending",
    },
    "deribit": {
        "exchange": "deribit", "symbol": "BTC/USD", "native_symbol": "BTC-PERPETUAL",
        "product_type": "inverse_perpetual",
        "native_units": {"open_interest": "USD", "funding_8h": "fraction_8h",
                         "current_funding": "API_native_current_funding",
                         "mark_price": "USD/BTC", "index_price": "USD/BTC"},
        "units_verified": 0,
        "documentation": [
            "https://docs.deribit.com/api-reference/market-data/public-ticker",
            "https://support.deribit.com/hc/en-us/articles/31424939178397-Funding-Specifications",
            "https://support.deribit.com/hc/en-us/articles/25944532191645-Deribit-Exchange-Membership-Terms-Deribit-FZE"],
        "collection_permission": "pending_personal_use_scope",
        "research_permission": "pending", "artifact_permission": "pending",
    },
}

def profile(name, *, synthetic=False):
    p = deepcopy(PROFILES[name])
    p["source_id"] = name + (":fixture:v1" if synthetic else ":btc:v1")
    if synthetic:
        p.update(collection_permission="fixture_only", research_permission="fixture_only",
                 artifact_permission="fixture_only", units_verified=1)
    p["profile_sha256"] = value_hash(p)
    return p

def live_gate(p):
    if p["collection_permission"] != "documented_public_endpoint":
        return "COLLECTION_PERMISSION_PENDING"
    if p["artifact_permission"] != "approved":
        return "RAW_ARTIFACT_PERMISSION_PENDING"
    return None
