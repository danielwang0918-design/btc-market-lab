"""Shared exact-value validation; no dependencies outside the Python standard library."""
import hashlib
import json
import time
from decimal import Decimal, InvalidOperation

INTERVALS = {"1h": 3600000, "4h": 14400000, "1d": 86400000}

def now_ms():
    return time.time_ns() // 1000000

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def value_hash(value):
    return digest(canonical(value).encode())

def number(value, *, positive=False, nonnegative=False):
    if value is None or isinstance(value, bool):
        raise ValueError("missing or boolean numeric value")
    try:
        dec = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("invalid numeric value") from exc
    if not dec.is_finite() or (positive and dec <= 0) or (nonnegative and dec < 0):
        raise ValueError("non-finite or out-of-domain numeric value")
    # Canonical decimal text makes 1, 1.0, and 1e0 identical without float rounding.
    if len(dec.as_tuple().digits) > 100 or abs(dec.as_tuple().exponent) > 100:
        raise ValueError("numeric size exceeds documented collector bounds")
    text = format(dec, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if dec == 0 else text

def timestamp(value):
    if isinstance(value, bool) or value is None:
        raise ValueError("missing timestamp")
    dec = Decimal(str(value))
    if not dec.is_finite() or dec != dec.to_integral_value():
        raise ValueError("timestamp must be integral milliseconds")
    result = int(dec)
    if not 1230768000000 <= result <= 4102444800000:
        raise ValueError("timestamp outside supported 2009-2100 range")
    return result
