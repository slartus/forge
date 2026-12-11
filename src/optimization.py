"""Conservative deterministic context and accounting helpers."""
import json, hashlib, time
from pathlib import Path
from collections import defaultdict

def role_context(plan, step, role, planning, final, baseline=None):
    paths=[step]
    if not planning:
        paths += [plan/n for n in ('TASK.md','ARCHITECTURE.md','PROTOCOL.md','README.md')]
        if final: paths += sorted((plan/'steps').glob('*.md'))
    paths=list(dict.fromkeys(str(p.resolve()) for p in paths if p.is_file()))
    return {'role':role,'planning':planning,'final':final,'documents':paths,'baseline':baseline}

def budget(config, model):
    result=dict(config['recovery'])
    window=config.get('contextWindows',{}).get(model)
    if isinstance(window,int) and window>=4096:
        result.update(softContextTokens=int(window*.65),hardContextTokens=int(window*.8))
    return result

def summarize(rows):
    groups=defaultdict(lambda: {'launches':0,'agentSeconds':0,'tokens':{},'toolEvents':0,'compactions':0,'missingTokenMetrics':0})
    for r in rows:
        for key in ('total', 'role:'+r.get('roleLabel',r.get('role','unknown')), 'step:'+r.get('scope','execution')+'/'+str(r.get('step','?'))):
            g=groups[key]; g['launches']+=1
            for k in ('agentSeconds','toolEvents','compactions'): g[k]+=r.get('durationSeconds' if k=='agentSeconds' else k,0) or 0
            if r.get('tokens') is None: g['missingTokenMetrics']+=1
            for k,v in (r.get('tokens') or {}).items(): g['tokens'][k]=g['tokens'].get(k,0)+v
    return dict(groups)

def rule_snapshot(path, entries, render):
    text=render(entries)
    if path.exists() and path.read_text()==text: return False
    from engine import atomic
    atomic(path,text); return True

def revision_diff(old,new):
    import difflib
    from context_manifest import files
    a={str(p.relative_to(old)):p for p in files(old)}; b={str(p.relative_to(new)):p for p in files(new)}
    chunks=[]
    for k in sorted(a.keys()|b.keys()):
        x=a[k].read_text().splitlines(True) if k in a else []; y=b[k].read_text().splitlines(True) if k in b else []
        if x!=y: chunks.extend(difflib.unified_diff(x,y,fromfile='old/'+k,tofile='new/'+k))
    return ''.join(chunks)
