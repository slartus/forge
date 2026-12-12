"""Local quality configuration and explicit, trusted command execution."""
import argparse
import copy
import fcntl
import json
import shlex
import uuid
from functools import lru_cache
from pathlib import Path
from quality_gates import validate, run, failures, resolve, selected_checks


def discover(root):
    candidates = []
    def add(name, kind, argv, source):
        candidates.append(dict(id=name,type=kind,stage='final',required=True,argv=argv,source=source))
    package = root/'package.json'
    if package.is_file():
        scripts = json.loads(package.read_text()).get('scripts', {})
        for name, kind in [('test','unit'),('lint','static-analysis'),('build','build'),('test:e2e','e2e'),('test:ui','ui'),('test:screenshot','screenshot')]:
            if name in scripts: add('npm-'+name.replace(':','-'),kind,['npm','run',name],'package.json')
    # CI snippets may contain variables, multiple tasks or flags. Present them
    # as hints only, never reconstruct an executable command from a fragment.
    unique={}
    for c in candidates: unique.setdefault(tuple(c['argv']),c)
    return list(unique.values())


def cli(root, args, ask=input):
    from interactive import config
    from engine import atomic
    p=argparse.ArgumentParser(prog='forge quality')
    sub=p.add_subparsers(dest='action',required=True)
    help_text = {
        'refresh': 'Discover Gradle tasks in the current workspace and save a candidate catalog',
        'configure': 'Approve the Gradle catalog for automatic checks in the current workspace',
    }
    for name in ('list','status','init','run','add','edit','remove','discover','refresh','configure','preview'):
        q=sub.add_parser(name, help=help_text.get(name))
        if name in ('add','edit','remove'): q.add_argument('id')
        if name in ('add','edit'):
            q.add_argument('--type'); q.add_argument('--stage',choices=['step','final']); q.add_argument('--steps',nargs='+'); q.add_argument('--timeout',type=int); q.add_argument('--optional',action='store_true'); q.add_argument('--required',action='store_true'); q.add_argument('--command'); q.add_argument('--manual',action='store_true')
            q.add_argument('--json-report', metavar='PATH', help='Require a fresh project-relative JSON file with passed=true. Empty string clears the setting.')
            q.add_argument('--kind', choices=['fixer', 'validator'],
                           help='Fixers may edit code; validators check the post-fixer result (default: validator)')
            q.add_argument('--changed-paths', nargs='*', metavar='GLOB',
                           help='Run only for matching changed paths; use {changedFiles} as a command argument to pass matching files. Pass no globs to clear.')
        if name in ('discover','refresh','configure'):
            q.add_argument('--tasks-file')
            q.add_argument('--input',action='append',help='Track a project file or included build directory (repeatable)')
        if name=='preview':
            stage = q.add_mutually_exclusive_group()
            stage.add_argument('--final', action='store_true')
            stage.add_argument('--step', metavar='NN')
        if name in ('init','run','remove','configure'): q.add_argument('--yes',action='store_true')
        if name=='run': q.add_argument('--id'); q.add_argument('--step'); q.add_argument('--final',action='store_true')
    a=p.parse_args(args)
    base=root/'.forge'; target=base/'engine/config.json'
    if any(x.is_symlink() for x in (base, target.parent,target)): raise ValueError('Symlink quality configuration not allowed')
    base.mkdir(exist_ok=True)
    with (base/'project.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        cfg=copy.deepcopy(validate(config(root)[1]['qualityGates']))
        checks=cfg['checks']
        def save():
            validate(cfg); target.parent.mkdir(exist_ok=True)
            raw=json.loads(target.read_text()) if target.exists() else {}
            raw['qualityGates']=cfg; atomic(target,json.dumps(raw,ensure_ascii=False,indent=2)+'\n'); print(target)
        if a.action in ('discover','refresh','configure','preview'):
            from quality_discovery import discover_gradle, effective, changed
            cache=base/'quality/catalog.json'
            if a.action=='preview':
                @lru_cache(maxsize=1)
                def paths():
                    return changed(root)

                if a.step and not __import__('re').fullmatch(r'\d{2}', a.step):
                    raise ValueError('Use two-digit step')
                resolved, gaps = cfg, []
                if cfg['mode'] == 'auto' and cfg.get('gradleDiscovery'):
                    resolved, gaps = effective(cfg, root, paths(), a.final)
                checks = selected_checks(resolved, a.step or '', a.final)
                preview = [dict(check, selection=resolve(check, root, paths)) for check in checks]
                print(json.dumps({'checks': preview, 'uncovered': gaps}, indent=2))
                return 0
            if a.action=='configure' and not a.tasks_file and not a.input and cache.exists():
                found=json.loads(cache.read_text())
                from quality_discovery import fingerprint
                if found['fingerprint']!=fingerprint(root,found.get('inputs',[])): raise ValueError('Catalog stale; refresh first')
            else:
                inputs = a.input or (cfg.get('gradleDiscovery') or {}).get('inputs',[])
                found=discover_gradle(root,a.tasks_file,inputs) if inputs else discover_gradle(root,a.tasks_file)
            print(json.dumps({'modules':found['modules'],'inputs':found.get('inputs',[]),'taskCount':len(found['tasks'])},ensure_ascii=False,indent=2))
            if a.action!='configure':
                cache.parent.mkdir(parents=True,exist_ok=True); atomic(cache,json.dumps(found,indent=2)); print(cache); return 0
            if a.yes or ask('Approve automatic module Gradle tests and compilation? [y/N] ').lower()=='y':
                cfg['gradleDiscovery']=found; save()
            return 0
        if a.action=='list': print(json.dumps(cfg,ensure_ascii=False,indent=2)); return 0
        if a.action=='status':
            paths=sorted([*(base/'quality-runs').glob('*/QUALITY_GATES.json'), *base.glob('*/runs/*/quality-*/QUALITY_GATES.json'), *base.glob('*/runs/*/*/quality-*/QUALITY_GATES.json')],key=lambda x:x.stat().st_mtime,reverse=True)
            if not paths: print('No quality runs'); return 0
            print(paths[0]); print(paths[0].read_text()); return 0
        if a.action=='init':
            found=discover(root); print(json.dumps(found,ensure_ascii=False,indent=2))
            if not found: print('No candidates; use forge quality add'); return 0
            if not a.yes and ask('Save these candidates? [y/N] ').lower()!='y': return 0
            for c in found:
                if any(x.get('argv')==c['argv'] for x in checks): continue
                name=c['id']; i=2
                while any(x['id']==c['id'] for x in checks): c['id']=f'{name}-{i}'; i+=1
                checks.append(c)
            save(); return 0
        if a.action=='run':
            if a.step and a.final: raise ValueError('Choose --step or --final')
            if a.step and not __import__('re').fullmatch(r'\d{2}',a.step): raise ValueError('Use two-digit step')
            def matching(config):
                return [check for check in selected_checks(config, a.step or '', not a.step)
                        if not a.id or check['id'] == a.id]

            def validator_config(paths):
                resolved, gaps = effective(cfg, root, paths(), not a.step)
                print('Uncovered: ' + json.dumps(gaps))
                return dict(resolved, checks=matching(resolved))

            resolved = cfg
            discover_validators = cfg['mode'] == 'auto' and cfg.get('gradleDiscovery')
            if discover_validators:
                from quality_discovery import effective, changed
                resolved, _ = effective(cfg, root, changed(root), not a.step)
            selected = matching(resolved)
            if not selected: raise ValueError('No enabled matching checks')
            print(json.dumps(selected,ensure_ascii=False,indent=2))
            if not a.yes and ask('Execute trusted commands (fixers may edit code)? [y/N] ').lower()!='y': return 0
            path, rows = run(
                dict(cfg, checks=matching(cfg)), root, base/'quality-runs'/uuid.uuid4().hex,
                a.step or '', not a.step, validators=validator_config if discover_validators else None,
            )
            print(path); print(json.dumps(rows,indent=2)); return int(bool(failures(rows)))
        existing=next((c for c in checks if c['id']==a.id),None)
        if a.action=='remove':
            if existing is None: raise ValueError('Unknown gate')
            if a.yes or ask('Remove gate? [y/N] ').lower()=='y': checks.remove(existing); save()
            return 0
        if (existing is None)!=(a.action=='add'): raise ValueError('Unknown gate or duplicate id')
        c=existing if existing is not None else {'id':a.id}
        if a.command is not None and a.manual or a.optional and a.required: raise ValueError('Conflicting options')
        if a.action=='add' and a.command is None and not a.manual:
            a.command=ask('Command (empty for manual check): ').strip() or None
        for key,val in [('type',a.type),('stage',a.stage),('steps',a.steps),('timeoutSeconds',a.timeout),
                        ('kind',a.kind),('changedPaths',a.changed_paths)]:
            if val is not None: c[key]=val
        if a.stage=='final' and a.steps is None: c.pop('steps',None)
        if a.optional or a.required: c['required']=a.required
        if a.command is not None: c['argv']=shlex.split(a.command)
        if a.json_report:
            c['jsonReport'] = a.json_report
        if a.manual or a.json_report == '':
            c.pop('jsonReport', None)
        if a.manual: c.pop('argv',None)
        if existing is None: checks.append(c)
        save(); return 0
