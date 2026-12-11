"""Project-neutral quality checks. Only explicitly configured argv are executed."""
import json
import os
import re
import signal
import subprocess
import time
from pathlib import Path

DEFAULT = {'mode': 'auto', 'checks': []}


def validate(cfg):
    if not isinstance(cfg, dict) or cfg.get('mode') not in ('auto', 'off') or not isinstance(cfg.get('checks'), list):
        raise ValueError('Invalid qualityGates configuration')
    registry=cfg.get('gradleDiscovery')
    if registry is not None:
        if not isinstance(registry,dict) or not isinstance(registry.get('fingerprint'),str) or not isinstance(registry.get('modules'),dict): raise ValueError('Invalid Gradle discovery catalog')
        for path,tasks in registry['modules'].items():
            if not isinstance(path,str) or not isinstance(tasks,dict) or any(not isinstance(t,str) or not re.fullmatch(r':[A-Za-z0-9_.-]+(?::[A-Za-z0-9_.-]+)*',t) for t in tasks.values()): raise ValueError('Invalid Gradle catalog task')
    seen = set()
    for check in cfg['checks']:
        if not isinstance(check, dict): raise ValueError('Invalid quality gate')
        name = check.get('id')
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', name) or name in seen:
            raise ValueError('Invalid or duplicate quality gate id')
        seen.add(name)
        stage = check.get('stage', 'final')
        if stage not in ('step', 'final'): raise ValueError('Invalid quality gate stage')
        steps = check.get('steps', [])
        if not isinstance(steps, list) or any(not isinstance(s,str) or not re.fullmatch(r'\d{2}',s) for s in steps): raise ValueError('Invalid quality gate steps')
        if stage == 'final' and steps: raise ValueError('Final gate cannot specify steps')
        if type(check.get('required', True)) is not bool: raise ValueError('Invalid required flag')
        if type(check.get('timeoutSeconds', 1800)) is not int or check.get('timeoutSeconds',1800) < 1: raise ValueError('Invalid gate timeout')
        argv = check.get('argv')
        if argv is not None and (not isinstance(argv,list) or not argv or any(not isinstance(x,str) or not x or '\0' in x for x in argv)): raise ValueError('Invalid gate argv')
        if not isinstance(check.get('type', 'custom'), str): raise ValueError('Invalid gate type')
    return cfg


def instructions(cfg, planning=False, final=False):
    if cfg['mode'] == 'off': return '\nFollow all mandatory project validation rules even when FORGE quality gates are off.'
    text = ('\nQUALITY GATES: follow project rules. Assess applicable unit, integration, UI behavior, screenshot, E2E, contract, build, static analysis, security and custom checks. '
            'Do not invent frameworks or commands. Plan test creation/update and execution where applicable; group checks by dependencies. '
            'Never weaken assertions, delete failing tests or regenerate visual baselines merely to pass. Expected visual changes require independent review under project rules. '
            'Document each applicable check, actual command/result or reason for NOT_APPLICABLE, BLOCKED, MANUAL_REQUIRED or DEFERRED. '
            'Required checks cannot be skipped; deferred checks must identify a later step. ')
    if cfg.get('gradleDiscovery'): text += 'Approved Gradle module discovery selects tests and compilation from actual changed paths; review uncovered checks separately. '
    if planning: return text + 'Plan reviewer verifies coverage and feasibility. Configured runner checks: '+json.dumps(cfg['checks'],ensure_ascii=False)
    return text + ('At final verification resolve every required deferred check; no APPROVED or DONE with unresolved mandatory checks. ' if final else '') + 'FORGE executes configured checks separately; do not duplicate them unless needed for diagnosis. Reviewer verifies test adequacy and runner evidence.'


def run(cfg, root, folder, step, final):
    folder.mkdir(parents=True, exist_ok=False)
    rows = []
    for check in cfg['checks'] if cfg['mode'] == 'auto' else []:
        if (check.get('stage','final') == 'final') != final: continue
        if check.get('steps') and step not in check['steps']: continue
        row = {'id':check['id'], 'type':check.get('type','custom'), 'required':check.get('required',True), 'argv':check.get('argv'), 'status':'MANUAL_REQUIRED'}
        argv = row['argv']
        if argv:
            log = folder / (row['id']+'.log'); row['log'] = str(log)
            started = time.monotonic()
            with log.open('wb') as out:
                try:
                    p = subprocess.Popen(argv,cwd=root,stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
                    try:
                        row['exitCode'] = p.wait(timeout=check.get('timeoutSeconds',1800))
                        row['status'] = 'PASSED' if row['exitCode']==0 else 'FAILED'
                    except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
                        try: os.killpg(p.pid,signal.SIGKILL)
                        except ProcessLookupError: pass
                        p.wait()
                        if isinstance(exc,KeyboardInterrupt): raise
                        row['status']='BLOCKED'; row['reason']='timeout'
                except OSError as exc:
                    row['status']='BLOCKED'; row['reason']=str(exc)
            row['durationSeconds']=round(time.monotonic()-started,2)
        rows.append(row)
    evidence = folder/'QUALITY_GATES.json'
    evidence.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n')
    return evidence, rows


def failures(rows):
    return [r for r in rows if r['required'] and r['status']!='PASSED']
