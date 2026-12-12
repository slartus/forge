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


def performance(rows, intervals):
    """Export fixed categories and numeric fields only, including for legacy logs."""
    allowed = ('durationSeconds', 'initialInputEstimate', 'peakInputEstimate', 'promptBytes',
               'iterations', 'repeatedReads', 'repeatedCommands', 'toolErrors', 'compactions',
               'iterationsSinceWrite', 'observedToolSeconds', 'agentPromptBytes')
    reasons = ('generation_length', 'required_denial', 'optional_denial', 'interrupted_or_provider',
               'validated_artifacts', 'insufficient_evidence', 'invalid_format', 'possible_completion',
               'interrupted', 'quota', 'model_missing', 'auth', 'forbidden', 'permanent', 'transient',
               'partial', 'no_observed_implementation', 'incomplete', 'changes_requested', 'blocked')
    stages = ('agent', 'qualityGates', 'quota', 'permissionProbe', 'permissionCheck', 'spacing',
              'userInput', 'safePause', 'retry', 'checkpoint', 'rules')
    result = {'seconds': {k: intervals[k] for k in stages if type(intervals.get(k)) in (int, float)},
              'launches': [], 'retryLaunches': 0, 'recoveryAgentSeconds': 0, 'probeCacheHits': 0}
    eligible = hits = 0
    for row in rows:
        item = {k: row[k] for k in allowed if type(row.get(k)) in (int, float)}
        item['role'] = row.get('role') if row.get('role') in ('executor','reviewer') else 'unknown'
        item['phase'] = 'execution' if row.get('scope') == 'execution' else 'planning'
        reason = row.get('classification')
        item['outcome'] = reason if reason in reasons else 'unknown'
        tokens = row.get('tokens') or {}
        item['tokens'] = {k: tokens[k] for k in ('input','output','reasoning','cacheRead','cacheWrite')
                          if type(tokens.get(k)) in (int, float)}
        if item['tokens'].get('output') and 'reasoning' in item['tokens']:
            item['reasoningPerOutput'] = tokens['reasoning']/tokens['output']
        if type(row.get('launch')) is int and row['launch'] > 1:
            result['retryLaunches'] += 1
        if row.get('recoveryMode') in ('fresh','continue','repair','implementation'):
            result['recoveryAgentSeconds'] += item.get('durationSeconds', 0)
        result['probeCacheHits'] += int(row.get('probeCacheHit') is True)
        if row.get('probeCacheEligible') is True:
            eligible += 1
            hits += int(row.get('probeCacheHit') is True)
        result['launches'].append(item)
    result['probeCacheLookups'] = eligible
    result['probeCacheHitRate'] = hits/eligible if eligible else None
    return result
