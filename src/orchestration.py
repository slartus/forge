"""Explicit project agent selection and workspace confirmation; no implicit hook execution."""
import json, subprocess, sys, re, os
from pathlib import Path
from terminal_ui import emit as print

def select_agent(root, role, cfg):
    name=cfg.get('agents',{}).get(role)
    if not name: return None
    if not re.fullmatch(r'[\w.-]+',name): raise ValueError('Invalid agent name')
    p=Path(root)/'.opencode/agents'/ (name+'.md')
    if not p.is_file() and name!='build': raise ValueError('Configured OpenCode agent missing: '+name+'; check projectOrchestration.agents in .forge/engine/config.json')
    return name

def workspace(root, task, yes=False):
    root=Path(root); p=task/'WORKSPACE.json'
    def git(*args): return subprocess.check_output(['git',*args],cwd=root,text=True,stderr=subprocess.DEVNULL).strip()
    try: branch=git('branch','--show-current') or 'DETACHED:'+git('rev-parse','HEAD')
    except subprocess.CalledProcessError: branch='no-git'
    current={'root':str(root.resolve()),'branch':branch}
    if p.exists() and json.loads(p.read_text())==current: return True
    print('[WORKSPACE]',root,branch,flush=True)
    if os.environ.get('FORGE_UNATTENDED')=='1':
        if p.exists(): return False
        p.write_text(json.dumps(current,indent=2)+'\n'); return True
    from interactive import can_prompt, read_prompt
    if not can_prompt(): return False
    choice=read_prompt('[INPUT REQUIRED] [C] Current branch [N] New workspace [Q] Save and exit: ').strip().lower()
    if choice=='n':
        from workspace_bootstrap import create
        return create(root,task,ask=read_prompt) or False
    if choice not in ('','c','y','yes'): return False
    p.write_text(json.dumps(current,indent=2)+'\n'); return True

def activity(event, root=None):
    part=event.get('part') or {}; kind=event.get('type')
    def clean(value):
        value=re.sub(r'[\x00-\x1f\x7f-\x9f]', ' ', str(value))
        return ' '.join(value.split())[:220]
    if kind=='tool_use':
        state=part.get('state') or {}; args=state.get('input') or {}; tool=str(part.get('tool','tool'))
        val=next((args[k] for k in ('filePath','path','pattern','description') if isinstance(args.get(k),str)), '')
        if root and val.startswith(str(root)+'/'): val=val[len(str(root))+1:]
        if tool in ('bash','shell'): val=args.get('description') or str(args.get('command','command')).splitlines()[0][:100]
        if '/planning/' in val and '/draft/' in val: val='draft/'+val.split('/draft/',1)[1]
        elif '/planning/' in val: val=val.split('/planning/',1)[1].split('/',1)[-1]
        if tool=='task':
            tool='Subagent'; val=' · '.join(str(x) for x in (args.get('subagent_type'),args.get('description')) if x)
        return clean(f'{tool} {val} [{state.get("status","event")}]')
    if kind=='text': return clean(part.get('text') or 'Agent response received')
    if kind=='error': return 'Agent error; see full log'
    return None


def agent_mode(root,name):
    text=(root/'.opencode/agents'/(name+'.md')).read_text()
    match=re.search(r'(?m)^mode:\s*["\']?(subagent|primary|all)',text)
    return match.group(1) if match else 'unknown'

def verify_workspace(root,plan):
    for parent in (plan,*plan.parents):
        if parent==root: break
        p=parent/'WORKSPACE.json'
        if p.is_file():
            expected=json.loads(p.read_text())
            if Path(expected['root']).resolve()!=root.resolve(): raise ValueError('Workspace root mismatch')
            if expected['branch']!='no-git':
                def git(*args): return subprocess.check_output(['git',*args],cwd=root,text=True).strip()
                if Path(git('rev-parse','--show-toplevel')).resolve()!=root.resolve(): raise ValueError('Git root mismatch')
                branch=git('branch','--show-current') or 'DETACHED:'+git('rev-parse','HEAD')
                if branch!=expected['branch']: raise ValueError('Workspace branch mismatch: '+branch)
            return
