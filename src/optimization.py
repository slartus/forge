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
    groups=defaultdict(lambda: {'launches':0,'agentSeconds':0,'tokens':{},'toolEvents':0,'compactions':0,'iterations':0,'repeatedReads':0,'missingTokenMetrics':0})
    for r in rows:
        for key in ('total', 'role:'+r.get('roleLabel',r.get('role','unknown')), 'step:'+r.get('scope','execution')+'/'+str(r.get('step','?'))):
            g=groups[key]; g['launches']+=1
            for k in ('agentSeconds','toolEvents','compactions','iterations','repeatedReads'): g[k]+=r.get('durationSeconds' if k=='agentSeconds' else k,0) or 0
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


class LaunchSpacing:
    """Minimum interval between starts, including probes and retries."""
    def __init__(self):
        self.last = None

    def before(self, gap, wait):
        now = time.monotonic()
        remaining = 0 if self.last is None else gap - (now - self.last)
        if remaining > 0:
            wait(remaining, 'Rate limit spacing')
        self.last = time.monotonic()
        return self.last - now


class Progress:
    """Small, bounded index of observed events. Never treat it as proof of success."""
    def __init__(self, interval=40):
        self.interval = interval
        self.commands = set()
        self.repeated_commands = self.last_write = 0
        self.tool_intervals = []
        self.steps = self.reads = self.repeated = 0
        self.seen = set()
        self.changed = []
        self.recent = []

    def feed(self, event):
        if event.get('type') == 'step_finish':
            self.steps += 1
            return self.steps % self.interval == 0
        if event.get('type') != 'tool_use':
            return False
        part = event.get('part') or {}
        state = part.get('state') or {}
        args = state.get('input') or {}
        if not isinstance(args, dict):
            return False
        tool = part.get('tool')
        path = str(args.get('filePath') or '')[:384]
        status = state.get('status')
        clock = state.get('time') or {}
        if status in ('completed','error') and isinstance(clock, dict):
            start, end = clock.get('start'), clock.get('end')
            if type(start) is int and type(end) is int and end >= start:
                self.tool_intervals.append((start,end))
        if tool == 'bash' and status in ('completed','error') and args.get('command'):
            key = hashlib.sha256(json.dumps(args, sort_keys=True).encode()).digest()
            self.repeated_commands += int(key in self.commands)
            self.commands.add(key)
        if tool == 'read' and path and status == 'completed':
            key = (path, str(args.get('offset')), str(args.get('limit')))
            self.reads += 1
            self.repeated += int(key in self.seen)
            self.seen.add(key)
        if tool in ('edit', 'write', 'apply_patch') and status == 'completed':
            self.last_write = self.steps
            if path:
                self.changed = ([p for p in self.changed if p != path] + [path])[-24:]
            self.seen = {k for k in self.seen if path and k[0] != path}
        if tool in ('bash', 'compress', 'apply_patch') or status == 'error':
            self.recent = (self.recent + [(tool, status, self.steps)])[-8:]
        return tool == 'compress'

    def tool_seconds(self):
        if not self.tool_intervals:
            return None
        total = right = 0
        for start,end in sorted(self.tool_intervals):
            total += max(0, end-max(start,right))
            right = max(right,end)
        return total/1000

    def snapshot(self):
        return dict(iterations=self.steps, reads=self.reads, repeatedReads=self.repeated,
                    repeatedCommands=self.repeated_commands, iterationsSinceWrite=self.steps-self.last_write,
                    recentWrites=self.changed, recentTools=self.recent)


def recovery_mode(metrics, session, limits, reason, lengths):
    current = metrics.get('lastInputEstimate') or metrics.get('peakInputEstimate') or 0
    if not session or reason == 'optional_artifact_recovery':
        return 'fresh'
    if (metrics.get('iterationsSinceWrite', 0) >= limits.get('stalledIterations', 40)
            and (metrics.get('repeatedCommands', 0) + metrics.get('repeatedReads', 0)
                 >= limits.get('repeatThreshold', 8) or metrics.get('compactions', 0) >= limits.get('compressionThreshold', 3))):
        return 'fresh'
    if reason == 'generation_length':
        fresh = lengths > limits['lengthRetries'] or current >= limits['softContextTokens']
    else:
        fresh = current >= limits['hardContextTokens']
    return 'fresh' if fresh else 'continue'

def extend_default_deadline(elapsed, deadline, last_write, explicit):
    """Allow a bounded grace period only for recent successful writes."""
    if (not explicit and deadline == 7200 and elapsed >= deadline
            and last_write is not None and 0 <= elapsed-last_write <= 300):
        return deadline + 900
    return deadline
