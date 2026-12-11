"""Persistent, append-only timing and comparable measured usage."""
import os,json,time
from pathlib import Path
from contextlib import contextmanager

def task_root(plan):
    p=Path(plan)
    return p.parent.parent if p.parent.name=='planning' else p

@contextmanager
def span(kind, path=None):
    path=path or os.environ.get('FORGE_TIMING_FILE'); start=time.monotonic(); wall=time.time()
    try: yield
    finally:
        if path:
            p=Path(path); p.parent.mkdir(parents=True,exist_ok=True)
            with p.open('a') as f: f.write(json.dumps(dict(kind=kind,seconds=round(time.monotonic()-start,3),started=wall))+'\n')

def timing(task):
    p=Path(task)/'timing.jsonl'; totals={}
    if p.exists():
        for line in p.read_text().splitlines():
            try:
                r=json.loads(line); totals[r['kind']]=totals.get(r['kind'],0)+r['seconds']
            except (ValueError,KeyError,TypeError): continue
    return totals

def comparison(rows):
    groups={}
    for r in rows:
        key=(r.get('forgeVersion','legacy'),r.get('requestedModel','unknown'),r.get('roleLabel',r.get('role','unknown')))
        g=groups.setdefault(key,{'attempts':0,'measured':0,'tokens':{}}); g['attempts']+=1
        if r.get('tokens') is not None:
            g['measured']+=1
            for k,v in r['tokens'].items(): g['tokens'][k]=g['tokens'].get(k,0)+v
    return [dict(version=k[0],model=k[1],role=k[2],**v) for k,v in sorted(groups.items())]
