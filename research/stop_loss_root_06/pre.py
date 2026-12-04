from pathlib import Path
from zipfile import ZipFile
import pandas as pd
import io
from .audit05 import audit
from research_core.data import H,sha
ROOT=Path(__file__).parent
def frozen(out):
    prices,hashes={},{}
    with ZipFile('seed.zip') as z:
        for r in pd.read_csv(out/'original_source_audit.csv').itertuples():
            raw=z.read(r.file)
            assert sha(raw)==r.sha256
            if r.timeframe=='1H':
                a=r.symbol[:-4]
                hashes[a]=r.sha256
                prices[a]=pd.read_csv(io.BytesIO(raw)).set_index('open_time',verify_integrity=True)
    assert sum(map(len,prices.values()))==555506
    return prices,hashes
def disjoint(df,start,end):
    last=-1
    ids=[]
    for r in df.sort_values([end,'event_id']).itertuples():
        if getattr(r,start)>=last:
            ids.append(r.event_id)
            last=getattr(r,end)
    return df[df.event_id.isin(ids)].copy()
def overlap(out,events):
    df=pd.DataFrame(events).astype({'signal_ms':'int64','fill_ms':'int64'})
    df['end']=df.signal_ms+168*H
    df['start']=df.fill_ms-24*H
    df['early']=df.signal_ms-24*H
    df=df.sort_values('signal_ms')
    prev=df.groupby('asset').signal_ms.diff()
    nex=-df.groupby('asset').signal_ms.diff(-1)
    df['same_asset_overlap']=(prev<168*H)|(nex<168*H)
    result={'overlapping':int(df.same_asset_overlap.sum())}
    for col in ['signal_ms','start','early']:
        kept=disjoint(df,col,'end')
        df['kept_'+col]=df.event_id.isin(kept.event_id)
        result[col]=len(kept)
    df.to_csv(out/'overlap.csv',index=False)
    print('OVERLAP',result)
    return result
if __name__=='__main__':
    out=Path("out");out.mkdir()
    events,bars=audit(out)
    overlap(out,events)
    prices,_=frozen(out)
    q=pd.read_csv(ROOT/'inputs/ROOT05B_verified_events.csv')
    for label,group in q.groupby("exit"):
        r=group.iloc[0]
        print('EXAMPLE',label,r.to_dict())
        p=prices[r.asset]
        print(p.loc[[r.signal_ms-H,r.fill_ms,r.exit_ms-H,r.exit_ms],['open','high','low','close']])
