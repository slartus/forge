"""Explicitly approved Gradle task catalog; never execute CI snippets."""
import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

SKIP={'.git','.forge','.gradle','build','node_modules','.idea','target_branch'}
TASK=re.compile(r'^([\w.-]+(?::[\w.-]+)*)\s+-\s+.+$',re.ASCII)

def fingerprint(root):
    h=hashlib.sha256()
    for directory, dirs, files in os.walk(root):
        dirs[:]=sorted(d for d in dirs if d not in SKIP and not d.startswith('.'))
        for name in sorted(files):
            p=Path(directory)/name
            rel=p.relative_to(root).as_posix()
            if p.is_symlink(): continue
            if name.endswith(('.gradle','.gradle.kts','.versions.toml')) or name in ('gradle.properties','gradle-wrapper.properties','gradlew') or (rel.startswith(('buildSrc/','build-logic/')) and name.endswith(('.kt','.java','.groovy'))):
                h.update(rel.encode()+b'\0'+hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()

def parse_tasks(text):
    return sorted({':'+m.group(1) for line in text.splitlines() if (m:=TASK.fullmatch(line.strip()))})

def catalog(root, text):
    tasks=parse_tasks(text)
    if not tasks: raise ValueError('No Gradle tasks discovered')
    modules={}
    for t in tasks:
        module,_,name=t[1:].rpartition(':')
        if name in ('testAndroidHostTest','testDebugUnitTest','test','jvmTest','iosSimulatorArm64Test','compileKotlinIosSimulatorArm64','compileDebugKotlin','compileAndroidMain'):
            path=module.replace(':','/') or '.'
            if any((root/path/f).is_file() for f in ('build.gradle','build.gradle.kts')):
                modules.setdefault(path,{})[name]=t
    return {'fingerprint':fingerprint(root),'tasks':tasks,'modules':modules}

def discover_gradle(root, task_file=None):
    if not (root/'gradlew').is_file(): raise ValueError('No Gradle wrapper in project')
    if task_file: return catalog(root,Path(task_file).read_text())
    with tempfile.TemporaryFile() as out:
        result=subprocess.run(['./gradlew','tasks','--all','--console=plain'],cwd=root,stdout=out,stderr=subprocess.STDOUT,timeout=600)
        out.seek(0); text=out.read().decode(errors='replace')
    if result.returncode: raise ValueError('Gradle discovery failed: '+text[-2000:])
    return catalog(root,text)

def changed(root, baseline='HEAD', snapshot=None):
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=root).decode(errors='surrogateescape').split('\0')

    refs = [baseline, snapshot] if snapshot else [baseline]
    paths = git('diff', '--name-only', '--no-renames', '-z', *refs, '--')
    if snapshot is None:
        paths += git('ls-files', '--others', '--exclude-standard', '-z')
    return sorted({path for path in paths if path and not path.startswith('.forge/')})

def select(registry, paths, final=False, dependents=None):
    selected=set(); gaps=[]; affected=set()
    for path in paths:
        if path.startswith('.forge/'): continue
        matches=[m for m in registry['modules'] if m=='.' or path.startswith(m+'/')]
        if not matches:
            if path.endswith(('.kt','.java','.gradle','.gradle.kts','.sq','.sqm')): gaps.append(path)
            continue
        module=max(matches,key=len); tasks=registry['modules'][module]
        if '/src/' not in '/'+path:
            if path.endswith(('.gradle','.gradle.kts')): gaps.append(path)
            continue
        source=('/'+path).split('/src/',1)[1].split('/')[0]
        if not path.endswith(('.kt','.java','.sq','.sqm','.xml')): continue
        if source.startswith('ios'):
            names=('iosSimulatorArm64Test','compileKotlinIosSimulatorArm64')
        elif source.startswith('common'):
            names=('testAndroidHostTest','testDebugUnitTest','jvmTest','test','compileKotlinIosSimulatorArm64')
        else: names=('testAndroidHostTest','testDebugUnitTest','jvmTest','test','compileDebugKotlin','compileAndroidMain')
        affected.add(module)
        available=[tasks[n] for n in names if n in tasks]
        if not available: gaps.append(path)
        selected.update(available)
        if path.endswith(('.sq','.sqm')): gaps.append('Migration verification: '+path)
    # Only explicitly configured edges between approved catalog entries.
    pending = list(affected)
    visited = set()
    while pending:
        for consumer in (dependents or {}).get(pending.pop(), []):
            if consumer not in visited:
                visited.add(consumer)
                selected.update(registry['modules'][consumer].values())
                pending.append(consumer)
    checks=[]
    for t in sorted(selected):
        checks.append({'id':'gradle-'+hashlib.sha256(t.encode()).hexdigest()[:16],'type':'build' if ':compile' in t else 'unit','stage':'final' if final else 'step','required':True,'argv':['./gradlew',t],'timeoutSeconds':1800})
    return checks,sorted(set(gaps))

def require_fresh_catalog(cfg, root):
    registry = cfg.get('gradleDiscovery')
    if registry and registry['fingerprint'] != fingerprint(root):
        raise ValueError(
            f'Gradle catalog stale in {root}. In that workspace run '
            'forge quality refresh, then forge quality configure and resume.'
        )

def effective(cfg,root,paths,final):
    registry=cfg.get('gradleDiscovery')
    if not registry: return cfg,[]
    require_fresh_catalog(cfg, root)
    checks,gaps=select(registry,paths,final,cfg.get('dependentModules'))
    result=dict(cfg,checks=list(cfg['checks']))
    existing = {
        tuple(c.get('argv') or []) for c in result['checks']
        if c.get('stage', 'final') == ('final' if final else 'step')
        and c.get('kind', 'validator') == 'validator' and not c.get('changedPaths')
        and not c.get('steps') and c.get('required', True)
    }
    pending = [c for c in checks if tuple(c['argv']) not in existing]
    if cfg.get('batchGradle') and len(pending) > 1:
        argv = ['./gradlew'] + [check['argv'][1] for check in pending]
        key = hashlib.sha256(json.dumps(argv).encode()).hexdigest()[:16]
        pending = [dict(pending[0], id='batch-'+key, argv=argv, type='build',
                        timeoutSeconds=sum(c['timeoutSeconds'] for c in pending))]
    result['checks'].extend(pending)
    if len({c['id'] for c in result['checks']}) != len(result['checks']):
        raise ValueError('Discovery conflicts with configured quality gate id')
    return result,gaps
