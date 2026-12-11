"""Explicitly approved workspace creation, with resumable handoff."""
import json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path
from terminal_ui import emit as print

def git(root,*args):
    return subprocess.check_output(['git',*args],cwd=root,text=True).strip()

def save(path,data):
    from engine import atomic
    atomic(path,json.dumps(data,ensure_ascii=False,indent=2)+'\n')

def discover_agent(root,cfg):
    explicit=cfg.get('projectOrchestration',{}).get('agents',{}).get('workspace_bootstrapper')
    candidates=[p for p in (root/'.opencode/agents').glob('*.md') if re.search(r'worktree|workspace|branch',p.stem,re.I) and re.search(r'bootstrap|setup',p.stem,re.I)]
    if explicit:
        if not re.fullmatch(r'[\w.-]+',explicit): raise ValueError('Invalid bootstrap agent')
        p=root/'.opencode/agents'/(explicit+'.md')
        if not p.is_file(): raise ValueError('Bootstrap agent missing')
        return p
    if len(candidates)>1: raise ValueError('Multiple bootstrap agents; configure workspace_bootstrapper explicitly')
    return candidates[0] if candidates else None

def verify(root,target,branch,commit):
    if not target.is_dir() or target.resolve()==root.resolve(): raise ValueError('New workspace not found')
    if Path(git(target,'rev-parse','--show-toplevel')).resolve()!=target.resolve(): raise ValueError('Invalid workspace root')
    if git(target,'branch','--show-current')!=branch or git(target,'rev-parse','HEAD')!=commit: raise ValueError('Workspace branch or base commit mismatch')
    if git(target,'remote','get-url','origin')!=git(root,'remote','get-url','origin'): raise ValueError('Workspace origin mismatch')

def transfer_configs(root,target):
    pairs=[]
    for name in ('.forge/config.json','.forge/engine/config.json'):
        src=root/name; dst=target/name
        if not src.exists(): continue
        if not src.is_file(): raise ValueError('Invalid source config: '+str(src))
        if dst.parent.is_symlink() or dst.is_symlink(): raise ValueError('Unsafe destination config: '+str(dst))
        if dst.exists():
            if not dst.is_file() or dst.read_bytes()!=src.read_bytes(): raise ValueError('Conflicting destination config: '+str(dst))
        else: pairs.append((src,dst))
    for src,dst in pairs:
        dst.parent.mkdir(parents=True,exist_ok=True)
        with dst.open('xb') as f: f.write(src.read_bytes())

def suggest_names(root, current):
    leaf=current.rsplit('/',1)[-1]
    match=re.match(r'^([A-Za-z][A-Za-z0-9]*-\d+)-(.*)$',leaf)
    key,short=match.groups() if match else ('',leaf)
    short=re.sub(r'[^A-Za-z0-9_-]+','-',short).strip('-') or 'workspace'
    part=re.search(r'-part(\d+)$',short)
    if part: stem=short[:part.start()]; number=int(part.group(1))+1
    else: stem=short; number=2
    for n in range(number,number+1000):
        candidate=f'{stem}-part{n}'
        leaf='-'.join(filter(None,[key,candidate]))
        if not (root.parent/leaf).exists() and not (root.parent/leaf).is_symlink() and subprocess.call(['git','show-ref','--verify','--quiet','refs/heads/task/'+leaf],cwd=root)==1:
            return key,candidate
    raise ValueError('No free suggested branch name')

def run_logged(root,task,args):
    from terminal_ui import Live
    import time, signal
    live=Live(); start=time.monotonic(); log=task/'workspace-bootstrap.log'
    print('[WORKSPACE] Running:',args[0],flush=True)
    with log.open('ab') as out:
        proc=subprocess.Popen(args,cwd=root,stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
        try:
            while proc.poll() is None:
                live.update(f'Workspace bootstrap | {time.monotonic()-start:.0f}s | Ctrl+C to stop')
                time.sleep(.2)
        except KeyboardInterrupt:
            os.killpg(proc.pid,signal.SIGTERM)
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired: os.killpg(proc.pid,signal.SIGKILL); proc.wait()
            raise
        finally: live.clear()
    if proc.returncode: raise ValueError(f'Bootstrap failed ({proc.returncode}); see {log}')

def referenced_docs(root,task):
    text=(task/'TASK.md').read_text() if (task/'TASK.md').exists() else ''
    # Match actual untracked filenames, not guessed natural-language paths.
    raw=subprocess.check_output(['git','ls-files','--others','--exclude-standard','-z'],cwd=root)
    return [name for name in os.fsdecode(raw).split('\0') if name and Path(name).suffix.lower() in ('.md','.txt','.pdf') and (name in text or Path(name).name in text)]

def copy_inputs(root,target,names):
    for name in names:
        src=root/name; dst=target/name
        if Path(name).is_absolute() or '..' in Path(name).parts or not src.is_file() or src.is_symlink() or not src.resolve().is_relative_to(root.resolve()): raise ValueError('Unsafe input: '+name)
        if not dst.resolve().is_relative_to(target.resolve()) or dst.is_symlink(): raise ValueError('Unsafe destination: '+name)
        if dst.exists():
            if dst.read_bytes()!=src.read_bytes(): raise ValueError('Conflicting input: '+name)
        else:
            dst.parent.mkdir(parents=True,exist_ok=True)
            with dst.open('xb') as f: f.write(src.read_bytes())

def create(root,task,ask=None):
    if ask is None:
        from interactive import read_prompt
        ask=read_prompt
    from interactive import config
    _,cfg=config(root); agent=discover_agent(root,cfg); journal=task/'WORKSPACE_BOOTSTRAP.json'
    if (task/'steps').exists() or (task/'runs').exists(): raise ValueError('Cannot relocate an already planned/executed task')
    if journal.exists():
        data=json.loads(journal.read_text()); target=Path(data['target']); branch=data['branch']; commit=data['commit']
        if not target.exists():
            if subprocess.call(['git','show-ref','--verify','--quiet','refs/heads/'+branch],cwd=root)!=1: raise ValueError('Previous branch exists or Git check failed; inspect manually')
            if ask('Previous workspace absent. Retry setup? [y/N]: ').strip().lower()!='y': return None
            journal.unlink(); return create(root,task,ask)
        print('[WORKSPACE] Recovering existing workspace; no automatic recreation')
    else:
        current=git(root,'branch','--show-current') or git(root,'rev-parse','HEAD')
        base=ask(f'Base branch/ref [C = current: {current}]: ').strip()
        if not base or base.lower()=='c': base=current
        default_key,default_short=suggest_names(root,current)
        key=ask(f'Tracker key [{default_key or "none"}; - = none]: ').strip() or default_key
        if key=='-': key=''
        short=ask(f'Short name [{default_short}]: ').strip() or default_short
        if not base or base.startswith('-') or not re.fullmatch(r'[\w./-]+',base) or not re.fullmatch(r'[A-Za-z0-9_-]+',short) or (key and not re.fullmatch(r'[A-Za-z0-9_-]+',key)): raise ValueError('Invalid branch parameters')
        commit=git(root,'rev-parse','--verify',base+'^{commit}'); branch='task/'+('-'.join(filter(None,[key,short]))); git(root,'check-ref-format','--branch',branch)
        target=root.parent/branch.split('/')[-1]
        if target.exists() or target.is_symlink(): raise ValueError('Target already exists')
        print('[WORKSPACE]',branch,'from',base,commit[:12],'->',target)
        if agent: print('[AGENT]',agent.stem)
        scripts=re.findall(r'(?:\.\.?/)[\w./-]+\.sh',agent.read_text()) if agent else []
        missing=[x for x in dict.fromkeys(scripts) if not (root/x).is_file()]
        for x in missing: print('[WORKSPACE] Missing project script:',x)
        if agent or any('bootstrap' in p.name for p in (root/'.opencode/rules').glob('*.md')):
            print('[WORKSPACE] Project bootstrap contract not automatically executable; standard Git fallback requires explicit approval.')
        if ask('[INPUT REQUIRED] Create workspace using standard Git worktree? [y/N]: ').strip().lower()!='y': return None
        names=referenced_docs(root,task)
        if names:
            print('[WORKSPACE] Untracked task inputs:',*names,sep='\n')
            if ask('Copy these inputs? [Y/n]: ').strip().lower() not in ('','y','yes'): return None
        data={'target':str(target),'branch':branch,'commit':commit,'base':base,'key':key,'short':short,'inputs':names,'method':'git'}; save(journal,data)
        run_logged(root,task,['git','worktree','add','-b',branch,str(target),commit])
    verify(root,target,branch,commit)
    if data.get('method')!='git': raise ValueError('Legacy workspace requires manual verification of project configuration')
    for name in ('AGENTS.md','.opencode','opencode.json','opencode.jsonc'):
        src=root/name; dst=target/name
        if src.exists() and not dst.exists() and not dst.is_symlink():
            # Copy configuration rather than run an unverified script or link mutable source checkout.
            if src.is_dir(): shutil.copytree(src,dst,symlinks=True)
            else: shutil.copy2(src,dst)
    copy_inputs(root,target,data.get('inputs',[]))
    destbase=target/'.forge'; destbase.mkdir(exist_ok=True)
    if destbase.is_symlink(): raise ValueError('Unsafe destination .forge')
    dest=destbase/task.name
    if dest.exists(): raise ValueError('Destination task already exists; resume there instead')
    transfer_configs(root,target)
    with tempfile.TemporaryDirectory(dir=destbase) as temp:
        staged=Path(temp)/task.name; shutil.copytree(task,staged,symlinks=True)
        save(staged/'WORKSPACE.json',{'root':str(target.resolve()),'branch':branch}); staged.rename(dest)
    save(task/'WORKSPACE_REDIRECT.json',{'root':str(target.resolve()),'task':task.name})
    print('[WORKSPACE] Verified; task transferred to',dest)
    return target
