"""Project-neutral quality checks. Only explicitly configured argv are executed."""
import json
import os
import re
import signal
import subprocess
import time
from fnmatch import fnmatchcase
from functools import lru_cache

DEFAULT = {'mode': 'auto', 'checks': []}
CHANGED_FILES = '{changedFiles}'


def validate(cfg):
    if not isinstance(cfg, dict) or cfg.get('mode') not in ('auto', 'off') or not isinstance(cfg.get('checks'), list):
        raise ValueError('Invalid qualityGates configuration')
    registry=cfg.get('gradleDiscovery')
    if registry is not None:
        if not isinstance(registry,dict) or not isinstance(registry.get('fingerprint'),str) or not isinstance(registry.get('modules'),dict): raise ValueError('Invalid Gradle discovery catalog')
        for path,tasks in registry['modules'].items():
            if not isinstance(path,str) or not isinstance(tasks,dict) or any(not isinstance(t,str) or not re.fullmatch(r':[A-Za-z0-9_.-]+(?::[A-Za-z0-9_.-]+)*',t) for t in tasks.values()): raise ValueError('Invalid Gradle catalog task')
    dependents = cfg.get('dependentModules', {})
    modules = (registry or {}).get('modules', {})
    if not isinstance(dependents, dict) or any(
            key not in modules or not isinstance(values, list)
            or any(not isinstance(value, str) or value not in modules for value in values)
            for key, values in dependents.items()):
        raise ValueError('dependentModules must reference approved catalog modules')
    if type(cfg.get('requireFinalValidator', False)) is not bool:
        raise ValueError('Invalid requireFinalValidator flag')
    if type(cfg.get('batchGradle', False)) is not bool:
        raise ValueError('Invalid batchGradle flag')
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
        if check.get('kind', 'validator') not in ('fixer', 'validator'):
            raise ValueError('Invalid gate kind')
        if 'jsonReport' in check:
            report = check['jsonReport']
            if (not isinstance(report, str) or not report or report.startswith('/')
                    or '..' in report.split('/') or '\0' in report or not argv):
                raise ValueError('Invalid jsonReport')
        patterns = check.get('changedPaths', [])
        if not isinstance(patterns, list) or any(
            not isinstance(pattern, str) or not pattern or '\0' in pattern
            or pattern.startswith('/') or '..' in pattern.split('/')
            for pattern in patterns
        ):
            raise ValueError('Invalid gate changedPaths')
        if argv and CHANGED_FILES in argv and (not patterns or argv[0] == CHANGED_FILES):
            raise ValueError('{changedFiles} requires changedPaths and must follow the executable')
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
    return text + ('At final verification resolve every required deferred check; no APPROVED or DONE with unresolved mandatory checks. ' if final else '') + 'FORGE runs configured fixers before validators and independent review. Validators must leave source files unchanged. Do not duplicate configured commands unless needed for diagnosis. Reviewer verifies test adequacy and runner evidence.'


def selected_checks(cfg, step, final):
    return [
        check for check in cfg['checks']
        if cfg['mode'] == 'auto'
        and (check.get('stage', 'final') == 'final') == final
        and (not check.get('steps') or step in check['steps'])
    ]


def resolve(check, root, paths):
    row = {
        'id': check['id'], 'type': check.get('type', 'custom'),
        'kind': check.get('kind', 'validator'), 'required': check.get('required', True),
        'argv': check.get('argv'), 'status': 'READY' if check.get('argv') else 'MANUAL_REQUIRED',
    }
    patterns = check.get('changedPaths')
    if not patterns:
        return row
    try:
        matches = [path for path in paths() if any(fnmatchcase(path, pattern) for pattern in patterns)]
    except (OSError, subprocess.CalledProcessError) as exc:
        return dict(row, status='BLOCKED', reason=f'Cannot determine changed paths: {exc}')
    row['matchedPaths'] = matches
    if not matches:
        return dict(row, status='NOT_APPLICABLE', reason='No changed paths matched')
    if CHANGED_FILES in (row['argv'] or []):
        project = root.resolve()
        files = []
        for path in matches:
            file = project / path
            if file.is_file() and file.resolve() == file:
                files.append('./' + path)
        if not files:
            return dict(row, status='NOT_APPLICABLE', reason='No matching files present')
        row['argv'] = [arg for token in row['argv'] for arg in (files if token == CHANGED_FILES else [token])]
    return row


def report_stamp(path):
    if not path.exists():
        return None
    if not path.is_file() or path.resolve() != path.absolute():
        raise ValueError('Expected regular report inside project')
    stat = path.stat()
    return stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size


def run(cfg, root, folder, step, final, *, changed_paths=None, validators=None, snapshot=None):
    folder.mkdir(parents=True, exist_ok=False)
    rows = []
    checks = selected_checks(cfg, step, final)
    if changed_paths is None:
        from quality_discovery import changed
        changed_paths = lambda: changed(root)

    def execute(check, paths):
        row = resolve(check, root, paths)
        argv = row['argv']
        if row['status'] == 'READY':
            log = folder / (row['id']+'.log'); row['log'] = str(log)
            started = time.monotonic()
            report = root / check['jsonReport'] if 'jsonReport' in check else None
            before = report_stamp(report) if report else None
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
            if report and row['status'] == 'PASSED':
                try:
                    if report_stamp(report) == before:
                        raise ValueError('Report missing or stale')
                    result = json.loads(report.read_text())
                    if not isinstance(result, dict) or result.get('passed') is not True:
                        raise ValueError('Expected passed=true in JSON report')
                    row['verifiedReport'] = check['jsonReport']
                except (ValueError, OSError) as exc:
                    row.update(status='FAILED', reason=str(exc))
            row['durationSeconds']=round(time.monotonic()-started,2)
        return row

    evidence = folder/'QUALITY_GATES.json'
    try:
        for check in checks:
            if check.get('kind') == 'fixer':
                rows.append(execute(check, changed_paths))
        if not failures(rows):
            tree = snapshot() if snapshot else None
            paths = lru_cache(maxsize=1)(changed_paths)
            if validators is not None:
                checks = selected_checks(validators(paths), step, final)
            for check in checks:
                if check.get('kind', 'validator') == 'validator':
                    rows.append(execute(check, paths))
            if tree and any(r['kind']=='validator' and 'log' in r for r in rows) and snapshot() != tree:
                for row in rows:
                    if row['kind'] == 'validator' and row['status'] == 'PASSED':
                        row.update(status='BLOCKED', reason='Workspace changed during validation')
                raise ValueError('Validator changed workspace. Inspect changes and configure mutating commands as fixers.')
            if len({r['id'] for r in rows}) != len(rows):
                raise ValueError('Duplicate gate result')
    finally:
        evidence.write_text(json.dumps(rows, indent=2)+'\n')
    return evidence, rows


def failures(rows):
    return [r for r in rows if r['required'] and r['status'] not in ('PASSED', 'NOT_APPLICABLE')]


def verify_results(checks, rows, evidence):
    """Only explicit path conditions may make a required gate inapplicable."""
    if json.loads(evidence.read_text()) != rows:
        raise ValueError('Quality evidence changed: '+str(evidence))
    actual = {r['id']: r for r in rows}
    if len(actual) != len(rows):
        raise ValueError('Duplicate gate result')
    for check in checks:
        if not check.get('required', True):
            continue
        row = actual.get(check['id'])
        if row and row.get('required'):
            if (row['status'] == 'PASSED' and row.get('exitCode') == 0
                    and row.get('verifiedReport') == check.get('jsonReport')):
                continue
            if (row['status'] == 'NOT_APPLICABLE' and check.get('changedPaths')
                    and (row.get('matchedPaths') == [] or
                         (CHANGED_FILES in (check.get('argv') or []) and
                          row.get('reason') == 'No matching files present'))):
                continue
        raise ValueError('Missing or unsuccessful required gate: '+check['id'])


def verify_receipts(runs, state):
    import hashlib
    for receipt in state.get('qualityEvidence', {}).values():
        step = receipt['step']
        path = runs / receipt['path']
        if (step not in state['accepted'] or path.resolve().parent.parent != (runs / step).resolve()
                or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != receipt['sha256']):
            raise ValueError('Missing or changed accepted quality evidence for step '+step)


def run_stage(cfg, root, folder, step, final, baseline, take_snapshot):
    """Resolve paths once after fixers, using the same snapshot as the validators."""
    from quality_discovery import changed, effective
    expected = selected_checks(cfg, step, final)
    gaps = []
    current = None

    def capture():
        nonlocal current
        current = take_snapshot()
        return current

    def paths():
        if not take_snapshot:
            return changed(root)
        if not baseline:
            raise ValueError('Missing initial Git checkpoint for quality checks')
        return changed(root, baseline, current or take_snapshot())

    def validators(get_paths):
        resolved, uncovered = effective(cfg, root, get_paths(), final)
        gaps.extend(uncovered)
        expected[:] = selected_checks(resolved, step, final)
        return resolved

    path, rows = run(cfg, root, folder, step, final, changed_paths=paths,
                     validators=validators if cfg.get('gradleDiscovery') else None,
                     snapshot=capture if take_snapshot else None)
    if not failures(rows):
        verify_results(expected, rows, path)
    if final and cfg.get('requireFinalValidator') and not failures(rows):
        if not any(r['required'] and r['kind']=='validator' and r['status']=='PASSED' for r in rows):
            raise ValueError('No required final validator ran. Check masks, stages and catalog. See '+str(path))
    return path, rows, expected, gaps, current
