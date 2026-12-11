"""Explicit project onboarding; never silently grant permissions."""
import json, os
from pathlib import Path

def read_config(path):
    try:
        value=json.loads(Path(path).read_text())
    except (OSError, ValueError) as exc:
        raise ValueError(f'[CONFIG ERROR] {path}: {exc}') from None
    if not isinstance(value,dict): raise ValueError(f'[CONFIG ERROR] {path}: expected JSON object')
    for key in ('projectOrchestration','projectRules','models','qualityGates','recovery'):
        if key in value and not isinstance(value[key],dict): raise ValueError(f'[CONFIG ERROR] {path}: {key} must be an object')
    cfg=value.get('projectOrchestration',{})
    if 'allowScopedAgents' in cfg and type(cfg['allowScopedAgents']) is not bool: raise ValueError(f'[CONFIG ERROR] {path}: projectOrchestration.allowScopedAgents must be boolean')
    if 'agents' in cfg and (not isinstance(cfg['agents'],dict) or not all(isinstance(v,str) for v in cfg['agents'].values())): raise ValueError(f'[CONFIG ERROR] {path}: projectOrchestration.agents must map roles to names')
    return value

def ensure(root, plan_only=False):
    from interactive import config, can_prompt, read_prompt
    from terminal_ui import emit
    from engine import atomic
    root=Path(root).resolve(); path=root/'.forge/engine/config.json'
    _, effective=config(root); cfg=effective.get('projectOrchestration',{})
    missing=not cfg.get('allowScopedAgents',False) or (not plan_only and not cfg.get('agents',{}).get('executor'))
    if not missing: return True
    proposal={'allowScopedAgents':True,'agents':{'executor':cfg.get('agents',{}).get('executor') or 'build'}}
    emit(f'[CONFIG] Workspace: {root}\n[CONFIG] Missing project permissions or executor. Proposed defaults in {path}:\n'+json.dumps({'projectOrchestration':proposal},indent=2))
    emit('[CONFIG] Scoped planner/reviewer: artifact-only writes; executor: edit and bash allowed except explicit denials. Models and quality gates inherit existing configuration.')
    if not can_prompt():
        emit('[CONFIG ERROR] Explicit setup required. Run forge setup interactively or merge the proposed settings manually.'); return False
    if read_prompt('[CONFIG] Apply defaults? [y/N]: ').strip().lower() not in ('y','yes'): return False
    if any(p.is_symlink() for p in (root/'.forge',path.parent,path)): raise ValueError(f'[CONFIG ERROR] Refusing symlink config: {path}')
    local=read_config(path) if path.exists() else {}; target=local.setdefault('projectOrchestration',{})
    target['allowScopedAgents']=True
    if not target.setdefault('agents',{}).get('executor'): target['agents']['executor']=proposal['agents']['executor']
    path.parent.mkdir(parents=True,exist_ok=True); atomic(path,json.dumps(local,indent=2)+'\n')
    emit(f'[CONFIG] Saved {path}'); return True

def wizard(root, force=False):
    """Called under project lock; consent before running project build scripts."""
    import copy, subprocess
    from interactive import config, can_prompt, read_prompt
    from terminal_ui import emit
    from engine import atomic
    from quality_gates import validate
    from quality_cli import discover
    from quality_discovery import discover_gradle
    from orchestration import select_agent
    from agent_policy import executor_launch
    root=Path(root).resolve(); path=root/'.forge/engine/config.json'
    if any(p.is_symlink() for p in (root/'.forge',path.parent,path)):
        raise ValueError('Symlink setup configuration not allowed')
    local=read_config(path) if path.exists() else {}
    _, effective=config(root)
    policy=effective.get('projectOrchestration',{})
    ready=policy.get('allowScopedAgents') and policy.get('agents',{}).get('executor')
    models_ready=all(effective['models'][r].get('primary') for r in ('executor','reviewer'))
    if not force and models_ready and (local.get('setupVersion')==1 or (ready and (path.exists() or (root/'.forge/config.json').exists()))): return True
    if not can_prompt():
        emit('[CONFIG ERROR] Run forge setup interactively first.'); return False
    gradle=(root/'gradlew').is_file()
    emit('[SETUP] '+str(root)+' | '+('Gradle' if gradle else 'npm' if (root/'package.json').is_file() else 'Other'))
    from project_rules import discover as rules_discover
    entries=rules_discover(root,effective['projectRules'])
    emit(f'[SETUP] Discovered {len(entries)} rule files. Existing project rules remain active.')
    proposed=copy.deepcopy(policy); proposed['allowScopedAgents']=True
    agents=proposed.setdefault('agents',{})
    default=agents.get('executor') or 'build'
    emit('[SETUP] Scoped planning/review: artifact-only writes. Executor: edit/bash allowed except explicit denials.')
    name=read_prompt(f'Executor [{default}] (empty keeps default): ').strip() or default
    agents['executor']=name
    select_agent(root,'executor',proposed)
    models=copy.deepcopy(effective['models'])
    if not models_ready:
        import re
        from engine import provider_allowed
        result=subprocess.run(['opencode','models'],cwd=root,text=True,capture_output=True,timeout=60)
        if result.returncode: raise ValueError('OpenCode model discovery failed; configure a provider first')
        available=sorted({x.strip() for x in result.stdout.splitlines() if re.fullmatch(r'[^\s/]+/[^\s]+',x.strip()) and provider_allowed(effective,x.strip())})
        if not available: raise ValueError('No permitted OpenCode models; configure a provider first')
        for i,model in enumerate(available,1): emit(f'{i}. {model}')
        for role in ('executor','reviewer'):
            if models[role].get('primary'): continue
            choice=read_prompt(f'Select {role} model number (Q cancels): ').strip()
            if not choice.isdigit() or not 1<=int(choice)<=len(available): return False
            models[role]['primary']=available[int(choice)-1]
    emit('[SETUP] Models: '+json.dumps(models,ensure_ascii=False))
    emit('[SETUP] Quota: '+('no scheduled restriction' if not effective.get('days') and not effective.get('exceptions') else 'configured schedule')+'; recovery inherits current settings.')
    if read_prompt('Approve agent permissions and inherited settings? [y/N]: ').strip().lower() not in ('y','yes'): return False
    quality=copy.deepcopy(validate(effective['qualityGates']))
    if gradle and read_prompt('Run Gradle task discovery? Executes project build configuration, may download dependencies. [y/N]: ').strip().lower() in ('y','yes'):
        try:
            found=discover_gradle(root)
            emit(json.dumps(found['modules'],ensure_ascii=False,indent=2))
            if read_prompt('Approve automatic module tests and compilation? [y/N]: ').strip().lower() in ('y','yes'):
                quality['gradleDiscovery']=found
        except (ValueError,OSError,subprocess.TimeoutExpired) as exc:
            from agent_policy import safe_stderr
            emit('[QUALITY ERROR] '+safe_stderr(str(exc).encode()))
            if read_prompt('Continue without new Gradle gates? [y/N]: ').strip().lower() not in ('y','yes'): return False
    elif not gradle:
        candidates=discover(root)
        if candidates:
            emit(json.dumps(candidates,ensure_ascii=False,indent=2))
            if read_prompt('Approve these quality commands? [y/N]: ').strip().lower() in ('y','yes'):
                for c in candidates:
                    if not any(x['id']==c['id'] or x.get('argv')==c['argv'] for x in quality['checks']): quality['checks'].append(c)
    validate(quality)
    emit('[SETUP] Checking executor configuration (no model call).')
    executor_launch(root,name,proposed,set())
    local.update(projectOrchestration=proposed,qualityGates=quality,setupVersion=1)
    if not models_ready: local['models']=models
    path.parent.mkdir(parents=True,exist_ok=True); atomic(path,json.dumps(local,ensure_ascii=False,indent=2)+'\n')
    emit('[SETUP] Saved '+str(path)+'; ready for task input.'); return True

def locked_wizard(root, force=False):
    import fcntl
    root=Path(root).resolve(); base=root/'.forge'
    if base.is_symlink(): raise ValueError('Symlink workspace not allowed')
    base.mkdir(exist_ok=True)
    with (base/'project.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        return wizard(root,force)
