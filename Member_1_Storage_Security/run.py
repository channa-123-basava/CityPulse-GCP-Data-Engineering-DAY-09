import json,csv,re,hashlib,gzip,shutil,html
from pathlib import Path
from datetime import datetime,timezone
from collections import Counter
from generate import generate
schemas={p.stem:json.loads(p.read_text()) for p in Path('contracts').glob('*.json')}
roles=json.loads(Path('iam.json').read_text())
def authorize(role,action):
    if action not in roles.get(role,[]): raise PermissionError(action)
def check(x,s,k='root'):
    if 'enum' in s: return None if x in s['enum'] else 'UNSUPPORTED_'+k
    t=s['type']
    if t=='object':
        if type(x)!=dict: return 'TYPE_'+k
        for name in s['required']:
            if name not in x: return 'MISSING_'+name
            err=check(x[name],s['properties'][name],name)
            if err: return err
    elif t=='string':
        if type(x)!=str: return 'TYPE_'+k
        if 'pattern' in s and not re.fullmatch(s['pattern'],x): return 'INVALID_'+k
        if 'format' in s:
            try: datetime.strptime(x,'%Y-%m-%dT%H:%M:%SZ')
            except ValueError: return 'TIME_'+k
    else:
        if type(x) not in ((int,) if t=='integer' else (int,float)): return 'TYPE_'+k
        if not s['minimum']<=x<=s.get('maximum',10**12): return 'RANGE_'+k
def reason(d,batch=False):
    if batch: return check(d,schemas['gps_batch'])
    if not isinstance(d,dict) or d.get('event_type') not in ('GPS','TRIP','PAYMENT'): return 'UNKNOWN_EVENT'
    err=check(d,schemas[d['event_type']])
    if err: return err
    if d['publish_time']<d['event_time']: return 'EARLY_PUBLISH'
def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def run():
    src=Path('incoming')
    if not src.exists(): generate(src)
    now=datetime.now(timezone.utc)
    batch=now.strftime('%Y%m%dT%H%M%S%fZ')
    report=Path('reports')/batch
    report.mkdir(parents=True)
    results=[]
    for p in sorted(src.iterdir()):
        if p.suffix not in ('.csv','.json'): continue
        rel=Path('source='+p.stem,'ingestion_date='+now.date().isoformat(),'batch_id='+batch)
        raw,good,bad=[Path('lake',layer)/rel for layer in ('raw','curated','quarantine')]
        for path in (raw,good,bad): path.mkdir(parents=True,exist_ok=False)
        authorize('ingestion','raw.create')
        dest=raw/p.name
        with dest.open('xb') as out,p.open('rb') as inp: shutil.copyfileobj(inp,out)
        authorize('processing','raw.read')
        digest=sha(dest)
        if digest!=sha(p): raise IOError('Copy mismatch')
        meta=dict(path=dest.as_posix(),sha256=digest,ingested=datetime.now(timezone.utc).isoformat(),state='LANDED')
        audit=report/(p.stem+'.json')
        audit.write_text(json.dumps(meta,indent=2))
        errors=Counter()
        seen=set()
        total=dupes=late=0
        authorize('processing','curated.create')
        authorize('processing','quarantine.create')
        with dest.open() as f,gzip.open(good/(p.name+'.gz'),'wt') as ok,(bad/'rejects.jsonl').open('w') as reject:
            iscsv=p.suffix=='.csv'
            if iscsv:
                reader=csv.DictReader(f)
                writer=csv.DictWriter(ok,fieldnames=reader.fieldnames,lineterminator='\n')
                writer.writeheader()
            for total,row in enumerate(reader if iscsv else f,1):
                if iscsv:
                    d=row
                    err=next(('INVALID_'+k for k,v in d.items() if k.endswith('_id') and not re.fullmatch('[A-Za-z0-9_-]+',v or '')),None)
                    for k,v in d.items():
                        if k.endswith('_time') and v: err=err or check(v,{'type':'string','format':'date-time'},k)
                    if p.stem=='trips' and d['trip_status'] not in ('COMPLETED','CANCELLED'): err='STATUS'
                    if p.stem in ('payments','trips') and not re.fullmatch(r'[0-9]+(\.[0-9]{1,2})?',d.get('amount',d.get('expected_fare',''))): err='AMOUNT'
                else:
                    try:
                        d=json.loads(row)
                        err=reason(d,p.stem=='gps_events')
                    except json.JSONDecodeError: err='BAD_JSON'
                if err:
                    errors[err]+=1
                    print(json.dumps(dict(record=total,reason=err,original=row)),file=reject)
                    continue
                key=d.get('event_id') or d.get('payment_id')
                if key:
                    dupes+=key in seen
                    seen.add(key)
                if 'publish_time' in d:
                    late+=(datetime.fromisoformat(d['publish_time'])-datetime.fromisoformat(d['event_time'])).total_seconds()>600
                if iscsv: writer.writerow(d)
                else: ok.write(row.rstrip()+'\n')
        meta.update(state='VALIDATED',received=total,accepted=total-sum(errors.values()),rejected=sum(errors.values()),reasons=dict(errors),replays=dupes,delay_gt_10min=late)
        results.append(meta)
        audit.write_text(json.dumps(meta,indent=2))
        print(p.name,meta['accepted'],'accepted',meta['rejected'],'rejected',dupes,'replays',late,'delayed',flush=True)
    rows=''.join('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in [Path(m['path']).name,m['received'],m['accepted'],m['rejected'],m['replays'],m['delay_gt_10min']])+'</tr>' for m in results)
    (report/'index.html').write_text("""<style>body{background:#102739;color:white;font:18px Arial;margin:6%}table{width:100%;text-align:right;border-collapse:collapse}td,th{padding:15px;border-bottom:1px solid #456}td:first-child,th:first-child{text-align:left}th,b{color:#68ded1}p{line-height:1.6}</style><b>CITYPULSE &nbsp; / &nbsp; DAY 09 &nbsp; / &nbsp; LOCAL SIMULATION</b><h1>Landing and validation</h1><p>Batch """+batch+""" &middot; UTC</p><table><tr><th>Source</th><th>Received</th><th>Accepted</th><th>Rejected</th><th>Replays</th><th>Delay &gt; 10 min</th></tr>"""+rows+"""</table><p>Replays and delayed events remain in accepted data. Batch and stream overlap.<br>See the adjacent JSON audit files for checksums and rejection reasons.</p>""")
    print(report/'index.html')
if __name__=='__main__': run()
