"""Immutable causal bars, UTC calendar aggregation, explicit source lineage."""
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import hashlib, json

H = 3_600_000
FRAMES = ("1H","2H","4H","8H","12H","1D","1W","1M")
SYMBOLS = ("BTCUSDT","ETHUSDT","SOLUSDT","BNBUSDT","XRPUSDT","DOGEUSDT","ZECUSDT","NEARUSDT")

def canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()

def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def frame(value):
    # API 1m means minute. Never case-fold it into calendar 1M.
    aliases={x.lower():x for x in FRAMES if x!="1M"}
    if value in FRAMES:return value
    if value in aliases:return aliases[value]
    raise ValueError("Unsupported or ambiguous timeframe: "+str(value))

def ms(value):
    if type(value) is int:return value
    d=datetime.fromisoformat(value.replace("Z","+00:00")) if isinstance(value,str) else value
    if d.tzinfo is None or d.utcoffset() is None:raise ValueError("Timezone-aware timestamp required")
    return int(d.timestamp()*1000)

def iso(t):
    return datetime.fromtimestamp(t/1000,timezone.utc).isoformat()

def bounds(t,tf):
    tf=frame(tf)
    if tf.endswith("H"):
        step=int(tf[:-1])*H;start=t//step*step
        return start,start+step
    d=datetime.fromtimestamp(t/1000,timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0)
    if tf=="1D":end=d+timedelta(days=1)
    elif tf=="1W":
        d-=timedelta(days=d.weekday());end=d+timedelta(days=7)
    else:
        d=d.replace(day=1)
        end=d.replace(year=d.year+1,month=1) if d.month==12 else d.replace(month=d.month+1)
    return ms(d),ms(end)

@dataclass(frozen=True)
class Bar:
    symbol: str
    timeframe: str
    open_ms: int
    end_ms: int
    o: Decimal
    h: Decimal
    l: Decimal
    c: Decimal
    v: Decimal
    available_at: int
    source_refs: tuple
    venue: str = "Binance"
    product: str = "spot"
    availability_basis: str = "historical_close_proxy"
    data_mode: str = "real_historical"

    def __post_init__(self):
        if self.symbol not in SYMBOLS or self.timeframe not in FRAMES:raise ValueError("Unknown identity")
        if type(self.open_ms) is not int or type(self.end_ms) is not int:raise ValueError("Integer milliseconds required")
        if bounds(self.open_ms,self.timeframe)!=(self.open_ms,self.end_ms):raise ValueError("Misaligned UTC calendar bar")
        if self.available_at<self.end_ms:raise ValueError("Bar unavailable before close")
        if not all(isinstance(v,Decimal) and v.is_finite() for v in (self.o,self.h,self.l,self.c,self.v)):
            raise ValueError("Finite Decimal OHLCV required")
        if not (0<self.l<=min(self.o,self.c)<=max(self.o,self.c)<=self.h and self.v>0):raise ValueError("Invalid/zero-volume OHLCV")
        if not self.source_refs:raise ValueError("Source lineage required")
        if self.data_mode not in ("real_historical","real_prospective","synthetic_test"):raise ValueError("Explicit data mode required")
        if self.availability_basis not in ("historical_close_proxy","recorded_receipt","synthetic_clock"):raise ValueError("Availability basis required")

    def price_payload(self):
        return dict(symbol=self.symbol,timeframe=self.timeframe,open_ms=self.open_ms,end_ms=self.end_ms,
                    o=str(self.o),h=str(self.h),l=str(self.l),c=str(self.c),v=str(self.v),
                    available_at=self.available_at,venue=self.venue,product=self.product,
                    availability_basis=self.availability_basis,data_mode=self.data_mode)

    @property
    def content_hash(self):
        # A growing file's SHA belongs to lineage, not causal event identity.
        return digest(self.price_payload())

    def row(self):
        return dict(**self.price_payload(),bar_hash=self.content_hash,source_refs_json=canonical(self.source_refs).decode())

def aggregate(rows,tf,asof):
    """Require all 1H children. Gaps and boundary fragments stay excluded and audited."""
    tf=frame(tf);groups={};seen=set();previous=None
    identity=None
    for b in rows:
        if b.timeframe!="1H":raise ValueError("Aggregate only original 1H price path")
        ident=(b.symbol,b.venue,b.product,b.data_mode,b.availability_basis)
        if identity is not None and identity!=ident:raise ValueError("Mixed source identities")
        identity=ident
        if b.open_ms in seen or previous is not None and b.open_ms<=previous:raise ValueError("Duplicate/out-of-order source")
        seen.add(b.open_ms);previous=b.open_ms
        key=bounds(b.open_ms,tf);groups.setdefault(key,[]).append(b)
    if rows:
        start=bounds(rows[0].open_ms,tf)[0]
        while start<rows[-1].end_ms:
            key=bounds(start,tf);groups.setdefault(key,[]);start=key[1]
    output=[];issues=[]
    for (start,end),bars in sorted(groups.items()):
        expected=(end-start)//H
        reason=None
        if end>asof or any(b.available_at>asof for b in bars):reason="UNCLOSED_OR_UNAVAILABLE"
        elif len(bars)!=expected or [b.open_ms for b in bars]!=list(range(start,end,H)):reason="INCOMPLETE_BUCKET"
        if reason:
            issues.append(dict(symbol=identity[0],timeframe=tf,open_ms=start,end_ms=end,reason=reason,
                               expected_hours=expected,observed_hours=len(bars),missing_hours=expected-len(bars)))
            continue
        output.append(Bar(bars[0].symbol,tf,start,end,bars[0].o,max(b.h for b in bars),min(b.l for b in bars),
                          bars[-1].c,sum((b.v for b in bars),Decimal(0)),max(b.available_at for b in bars),
                          tuple(ref for b in bars for ref in b.source_refs),*identity[1:3],identity[4],identity[3]))
    return output,issues

def segments(rows,asof):
    groups=[];group=[];identity=None
    for b in rows:
        ident=(b.symbol,b.timeframe,b.venue,b.product,b.data_mode)
        if identity is not None and ident!=identity:raise ValueError("Mixed series")
        identity=ident
        if b.available_at>asof:raise ValueError("Future input")
        if group and b.open_ms<group[-1].end_ms:raise ValueError("Duplicate/overlapping bars")
        if group and b.open_ms!=group[-1].end_ms:groups.append(group);group=[]
        group.append(b)
    if group:groups.append(group)
    return groups

def assign_split(open_ms,label_end_ms,splits):
    """Half-open disjoint splits; purge labels crossing a boundary."""
    ordered=sorted((a,b,name) for name,(a,b) in splits.items())
    if any(a>=b for a,b,_ in ordered) or any(x[1]>y[0] for x,y in zip(ordered,ordered[1:])):
        raise ValueError("Overlapping/invalid split definitions")
    if label_end_ms<=open_ms:raise ValueError("Invalid label horizon")
    for a,b,name in ordered:
        if a<=open_ms<b:return name if label_end_ms<=b else "PURGED_CROSS_BOUNDARY"
    return "OUTSIDE"
