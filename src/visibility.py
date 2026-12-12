"""Streaming metrics; no additional model calls."""
class Metrics:
    def __init__(self):
        self.totals=dict(input=0,output=0,reasoning=0,cacheRead=0,cacheWrite=0); self.initial=None; self.current=None; self.peak=None; self.steps=0; self.compactions=0
    def feed(self,event):
        p=event.get('part') or {}
        if event.get('type')=='tool_use' and p.get('tool')=='compress' and (p.get('state') or {}).get('status')=='completed': self.compactions+=1
        if event.get('type')!='step_finish' or not p.get('tokens'): return
        t=p['tokens']; c=t.get('cache') or {}; vals=dict(input=t.get('input'),output=t.get('output'),reasoning=t.get('reasoning'),cacheRead=c.get('read'),cacheWrite=c.get('write'))
        for k,v in vals.items(): vals[k]=v if isinstance(v,(int,float)) and v>=0 else 0; self.totals[k]+=vals[k]
        self.current=vals['input']+vals['cacheRead']+vals['cacheWrite']; self.peak=max(self.peak or 0,self.current); self.steps+=1
        if self.initial is None: self.initial = self.current
    def label(self,limits=None):
        if self.current is None: return 'Context: n/a'
        t=self.totals; inp=t['input']+t['cacheRead']+t['cacheWrite']; cache=f'{100*t["cacheRead"]/inp:.0f}%' if inp else 'n/a'; level=''
        if limits: level=' HIGH' if self.current>=limits['hardContextTokens'] else ' WARN' if self.current>=limits['softContextTokens'] else ''
        return f'Ctx ~{self.current/1000:.1f}k{level} | peak {self.peak/1000:.1f}k | cache~ {cache} | token fields {sum(t.values())/1000:.1f}k* | compress {self.compactions} | in {t["input"]/1000:.1f}k out {t["output"]/1000:.1f}k reason {t["reasoning"]/1000:.1f}k cr {t["cacheRead"]/1000:.1f}k cw {t["cacheWrite"]/1000:.1f}k'


class ToolOutcomes:
    """Count recoverable errors by session and exact target; never recover permission errors."""
    def __init__(self):
        self.errors = self.recovered = 0
        self.pending = {}
    def feed(self, event):
        if event.get('type') != 'tool_use': return
        part = event.get('part') or {}; state = part.get('state') or {}
        from context_manifest import permission_denied
        tool = part.get('tool')
        session = event.get('sessionID') or part.get('sessionID') or ''
        path = (state.get('input') or {}).get('filePath')
        key = (session, 'compress', '') if tool == 'compress' else (session, 'edit', path) if tool in ('edit', 'write') and isinstance(path, str) and path else None
        if state.get('status') == 'error':
            self.errors += 1
            msg = str(state.get('error') or state.get('output') or '').lower()
            if key and not permission_denied(event) and ((tool == 'compress' and 'topic is required' in msg) or (tool == 'edit' and 'could not find oldstring' in msg)):
                self.pending[key] = self.pending.get(key, 0) + 1
        elif state.get('status') == 'completed' and key:
            self.recovered += self.pending.pop(key, 0)
    def summary(self):
        return dict(toolErrors=self.errors, recoveredToolErrors=self.recovered, otherToolErrors=self.errors-self.recovered)
