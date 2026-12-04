import zipfile,hashlib,json
from pathlib import Path
from research_core.audit import check_zip
def inspect():
    report={}
    for p in sorted((Path(__file__).parent/'inputs').glob('*')):
        h=hashlib.sha256(p.read_bytes()).hexdigest()
        report[p.name]={'sha256':h,'members':{}}
        print('PACK',p.name,h)
        if not zipfile.is_zipfile(p):
            print(repr(p.read_text()[:600]))
            continue
        with zipfile.ZipFile(p) as z:
            check_zip(z)
            for n in z.namelist():
                b=z.read(n)
                report[p.name]['members'][n]=hashlib.sha256(b).hexdigest()
                print('MEMBER',repr(n),len(b))
                if n.endswith(('.csv','.json','.py','.txt','.md')):
                    print('INFO',repr(b.decode('utf-8-sig','replace')[:20000 if n.endswith('.py') else 850]))
    return report
if __name__=='__main__':inspect()
