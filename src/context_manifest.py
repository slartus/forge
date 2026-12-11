"""Deterministic planning inputs and review evidence; no model calls."""
import hashlib,json
from pathlib import Path

def files(root):
    return [root/n for n in ('AUDIT.md','README.md','ARCHITECTURE.md','PROTOCOL.md')]+sorted((root/'steps').glob('[0-9][0-9]-step.md'))

def digest(root):
    return hashlib.sha256(json.dumps([(str(p.relative_to(root)),hashlib.sha256(p.read_bytes()).hexdigest()) for p in files(root)],ensure_ascii=False).encode()).hexdigest()

def manifest(stage,role):
    target=Path(json.loads((stage/'DRAFT.json').read_text())['path']).resolve()
    if not target.is_relative_to(stage.resolve()): raise ValueError('Draft outside planning stage')
    revision=(stage/'REVISION.json').exists()
    old=stage/'previous'
    data={'role':role,'target':str(target),'revision':revision,'previousFiles':[str(p) for p in files(old)] if revision else [],'draftFiles':[str(p) for p in files(target) if p.is_file()]}
    if revision and role=='reviewer':
        before={str(p.relative_to(old)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files(old)}
        after={str(p.relative_to(target)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files(target)}
        data['changedPaths']=[k for k in sorted(before.keys()|after.keys()) if before.get(k)!=after.get(k)]
    return data

def instructions(stage,role):
    d=manifest(stage,role)
    return '\nCONTEXT MANIFEST (prepared by FORGE):\n'+json.dumps(d,ensure_ascii=False,indent=2)+'\nRead exact absolute paths using read; do not use bash/find/glob to discover these files. For revision preserve previous audit and coverage; inspect source only for unresolved or changed claims. Write only to absolute target paths; never write to previous. Reviewer independently checks changed claims and overall coverage; no writes to draft.\n'

def permission_denied(event):
    if event.get('type')!='tool_use': return False
    state=(event.get('part') or {}).get('state') or {}
    if state.get('status')!='error': return False
    msg=str(state.get('error') or state.get('output') or '').lower()
    return any(s in msg for s in ('rejected permission','permission denied','permission was denied','permission rejected','not permitted','permission to use','rule which prevents you from using'))
