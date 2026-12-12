#!/usr/bin/env python3
"""Sequential OpenCode runner; Python 3.9+, macOS/Linux, no dependencies."""
import argparse
import hashlib
import fcntl
import json
import os
from pathlib import Path
from terminal_ui import duration, emit as print, Live, enabled, dynamic, wait, busy
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
import time
import signal
import selectors
import random
from contextlib import contextmanager, nullcontext
from datetime import datetime
from zoneinfo import ZoneInfo
from recovery import error_kind, quota_error, retry_after

import artifact_paths
import quality_gates
import evidence as bundles
from project_rules import inventory, publish_registry
from version_manager import VERSION
from orchestration import select_agent, activity
from optimization import extend_default_deadline, LaunchSpacing, Progress, recovery_mode, role_context, budget, summarize, revision_diff
from accounting import span, timing, task_root, comparison
from project_rules import DEFAULT_RULES, discover_cached as discover_rules, instructions as rules_instructions, acknowledged

DEFAULTS = {'timezone': 'UTC', 'days': [], 'from': '00:00', 'to': '23:59', 'exceptions': {}, 'quotaGroup': 'default', 'rpm': None, 'tpm': None, 'reservePercent': 0, 'quotaPolicy': 'WAIT', 'quotaWaitSeconds': 60, 'maxQuotaWaitSeconds': 86400, 'restricted': {'retries': 12, 'retry_delay': 65, 'min_gap': 20, 'idle_timeout': 1200}, 'unrestricted': {'retries': 8, 'retry_delay': 10, 'min_gap': 0, 'idle_timeout': 600}, 'stepDelaySeconds': 0}

DEFAULTS["projectRules"] = DEFAULT_RULES
DEFAULTS["qualityGates"] = quality_gates.DEFAULT
DEFAULTS["notifications"] = {'enabled': True, 'macosNotification': True, 'terminalBell': True, 'bellCount': 3, 'windowTitle': True, 'voice': False, 'onStepAccepted': True, 'onBlocked': True, 'onCompleted': True, 'onQuotaExhausted': True}

DEFAULTS['models'] = {'executor': {'primary': '', 'fallbacks': []}, 'reviewer': {'primary': '', 'fallbacks': []}, 'preferDifferentModels': False, 'reloadBetweenSteps': True, 'quotaGroups': {}, 'fallbackAfterFailures': 2, 'healthTtlSeconds': 1800, 'healthCheckTimeout': 120, 'allowedProviders': []}

DEFAULTS['recovery'] = dict(softContextTokens=80000, hardContextTokens=100000, lengthRetries=1, freshSessions=3, artifactRetries=2, progressInterval=40, stalledIterations=40, repeatThreshold=8, compressionThreshold=3)

def artifact_check(verdict, report, role, *, normalize=True):
    errors = []
    v = None
    if verdict.is_symlink() or report.is_symlink():
        raise ValueError('Refusing symlink artifact')
    try:
        raw = verdict.read_text()
        fenced = re.fullmatch(r'\s*```(?:json)?\s*\n(.*?)\n```\s*', raw, re.DOTALL)
        v = json.loads(fenced.group(1) if fenced and normalize else raw)
        allowed = {'DONE','BLOCKED'} if role == 'executor' else {'APPROVED','CHANGES_REQUESTED','BLOCKED'}
        if not isinstance(v, dict) or not isinstance(v.get('status'), str) or v.get('status') not in allowed or not isinstance(v.get('summary'), str) or not v['summary'].strip():
            errors.append('verdict.json: invalid status or summary')
        elif fenced:
            atomic(verdict, fenced.group(1)+'\n')
    except (OSError, ValueError) as e: errors.append('verdict.json: '+(e.strerror or type(e).__name__ if isinstance(e,OSError) else str(e)))
    try:
        if not report.read_text().strip(): errors.append('report.md: empty')
    except (OSError, ValueError) as e: errors.append('report.md: '+(e.strerror or type(e).__name__ if isinstance(e,OSError) else str(e)))
    return v, errors

def recover_delegation(folder, previous, step, require_ack=False):
    """Reuse only the exact blocked attempt, never mark it accepted."""
    reason = previous.get('recoveryReason', previous.get('reason', ''))
    if previous.get('step') == step and previous.get('status') == 'BLOCKED' and reason == "'task'":
        matches = []
        for log in folder.glob('executor-*/output-*.log'):
            candidate = dict(previous, reason=f'PERMISSION_DENIED: legacy reviewer preflight; Log: runs/{step}/{log.parent.name}/{log.name}')
            candidate.pop('recoveryReason', None)
            result = recover_delegation(folder, candidate, step, require_ack)
            if result is not None: matches.append((result, candidate['reason']))
        if len(matches) == 1:
            previous['recoveryReason'] = matches[0][1]
            return matches[0][0]
        return None
    if previous.get('step') != step or previous.get('status') != 'BLOCKED' or not reason.startswith('PERMISSION_DENIED:'):
        return None
    match = re.search(r'Log: runs/\d{2}/(executor-[a-f0-9]{12})/(output-\d+\.log)$', reason)
    if not match or not (folder/'baseline-tree.txt').is_file(): return None
    attempt = folder/match[1]; log = attempt/match[2]
    try:
        metrics = json.loads((attempt/('metrics-'+log.stem.split('-')[-1]+'.json')).read_text())
        if metrics.get('exitCode') != 0 or metrics.get('artifactErrors') != []: return None
        if metrics.get('role') != 'executor' or metrics.get('step') != step: return None
        from context_manifest import permission_denied
        denied = []
        for line in log.read_text().splitlines():
            try: event = json.loads(line)
            except ValueError: continue
            if isinstance(event,dict) and permission_denied(event): denied.append(event['part'].get('tool'))
        if 'task' not in denied or any(t not in ('task','bash','glob','grep','list','read') for t in denied): return None
        report = attempt/'report.md'
        v, errors = artifact_check(attempt/'verdict.json', report, 'executor', normalize=False)
        if errors or v['status'] != 'DONE' or (require_ack and not acknowledged(report)): return None
        return v, report, metrics.get('requestedModel')
    except (OSError, ValueError, TypeError, KeyError): return None


def has_git(root):
    return subprocess.run(['git','rev-parse','--show-toplevel'],cwd=root,capture_output=True).returncode == 0 if shutil.which('git') else False

def project_root():
    if has_git(Path.cwd()):
        return Path(subprocess.check_output(['git','rev-parse','--show-toplevel'],text=True).strip()).resolve()
    return Path.cwd().resolve()

def role_labels(planning=False, final=False):
    if planning: return {'executor': 'PLANNER', 'reviewer': 'PLAN REVIEWER'}
    if final: return {'executor': 'FINAL EXECUTOR', 'reviewer': 'FINAL REVIEWER'}
    return {'executor': 'EXECUTOR', 'reviewer': 'REVIEWER'}


def implementation_review(final_step):
    scope = (
        'На финальном ревью сопоставь исходную задачу и согласованный план со всеми изменениями задачи. '
        'Проверь также файлы предыдущих этапов, даже если на финальном этапе они не менялись. '
        'Для поиска изменений используй diff, список новых файлов и отчёты принятых этапов. '
        'Сверь итоговый отчёт с фактическим кодом и результатами проверок.'
        if final_step else
        'Проверь код и diff текущего этапа, включая новые файлы, и проследи затронутые вызовы до точки входа.'
    )
    return f'''
{scope}
Проверь реализацию независимо от списка критериев этапа:
- Найди реальные потребители новых свойств, функций, параметров и конфигурации. Это касается и объявлений, прямо указанных в плане. Учитывай публичные контракты и неявное использование через фреймворк, регистрацию или генерацию кода. Если применение неочевидно, установи его по исходникам, конфигурации или контракту.
- Проверь, что изменённый путь достижим через обычную точку входа, а затронутые вызывающие места и прежние поддерживаемые данные по-прежнему работают. Для изменённых веток проверь граничные значения и ошибки, включая частичное выполнение и повторный запуск, где это применимо.
- Проверь, что тесты подтверждают изменённое поведение наблюдаемыми результатами и способны поймать регрессию. Сверь заявленные проверки с доступными результатами и укажи непроверенные сценарии.
При подтверждённом дефекте, включая новое неиспользуемое объявление без обоснованного контракта, верни CHANGES_REQUESTED. Укажи файл, объявление или сценарий и требуемое исправление.'''

def checkpoint(root, folder, runs):
    # Private temporary Git index: snapshot tracked and nonignored untracked files,
    # excluding runner history. Never modifies the real index or creates commits.
    ref = folder / 'baseline-tree.txt'
    if ref.exists(): return ref.read_text().strip()
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp)/'index'))
        def git(*args):
            return subprocess.check_output(['git', *args], cwd=root, env=env, text=True).strip()
        # Seed from the actual index, including staged additions and gitlinks.
        index = Path(subprocess.check_output(['git','rev-parse','--git-path','index'], cwd=root, text=True).strip())
        if not index.is_absolute(): index = root / index
        if index.exists(): shutil.copyfile(index, env['GIT_INDEX_FILE'])
        else: git('read-tree','--empty')
        excluded = (runs.relative_to(root).as_posix(), 'bootstrap.py', 'bootstrap.config.json', '.opencode.json', '.forge')
        def is_excluded(p):
            return any(os.fsdecode(p)==x or os.fsdecode(p).startswith(x+'/') for x in excluded)
        def paths(*args):
            return [p for p in subprocess.check_output(['git','ls-files','-z',*args], cwd=root, env=env).split(b'\0') if p]
        # Update tracked entries without explicitly naming ignored paths.
        git('add','-u')
        selected = sorted(set(p for p in paths('--others','--exclude-standard') if not is_excluded(p)))
        if selected:
            subprocess.run(['git','--literal-pathspecs','add','--pathspec-from-file=-','--pathspec-file-nul'], cwd=root, env=env, input=b'\0'.join(selected)+b'\0', check=True)
        # Remove runner paths even if they were previously tracked.
        removed = sorted(set(p for p in paths('--cached') if is_excluded(p)))
        if removed:
            subprocess.run(['git','update-index','--force-remove','-z','--stdin'], cwd=root, env=env, input=b'\0'.join(removed)+b'\0', check=True)
        tree = git('write-tree')
    atomic(ref, tree+'\n')
    return tree

def model_group(c, model):
    groups = c['models']['quotaGroups']
    return groups.get(model, groups.get(model.split('/')[0]+'/*', c['quotaGroup']))

def provider_allowed(c, model):
    allowed = c['models']['allowedProviders']
    return not allowed or model.split('/')[0] in allowed

def candidates(c, role, override, available, avoid=None):
    cfg = c['models'][role]
    models = list(dict.fromkeys([override or cfg['primary']] + cfg['fallbacks']))
    models = [x for x in models if x in available and provider_allowed(c, x)]
    if avoid and c['models']['preferDifferentModels']:
        models.sort(key=lambda x: x == avoid)
    if not models: raise RuntimeError('No available configured models for '+role+'; run forge setup to select models')
    return models

def read_metrics(log):
    from visibility import Metrics, ToolOutcomes
    usage = Metrics()
    tools = 0
    outcomes = ToolOutcomes()
    with log.open(errors='replace') as stream:
        for line in stream:
            try: e = json.loads(line)
            except ValueError: continue
            if not isinstance(e, dict): continue
            usage.feed(e)
            if e.get('type') == 'tool_use':
                tools += 1
                outcomes.feed(e)
    return dict(toolEvents=tools, compactions=usage.compactions, **outcomes.summary(),
                tokens=usage.totals if usage.steps else None, measuredSteps=usage.steps,
                initialInputEstimate=usage.initial, lastInputEstimate=usage.current, peakInputEstimate=usage.peak)


def notify(c, event, message, *, root, plan, planning=False):
    n = c['notifications']
    title_only = event == 'onStepStarted'
    if not n['enabled'] or not (n['windowTitle'] if title_only else n.get(event)): return
    task = task_root(plan) if planning else plan
    # Keep path text on one line and out of terminal control sequences.
    project = re.sub(r'[\x00-\x1f\x7f-\x9f]', ' ', root.name or str(root))
    task_label = re.sub(r'[\x00-\x1f\x7f-\x9f]', ' ', task.name or str(task))
    title = f'FORGE · {project}'
    message = f'Planning · {message}' if planning else message
    summary = f'{task_label} · {message}'
    if sys.stdout.isatty():
        if not title_only and n['terminalBell']:
            print('\a' * max(0, min(10, int(n['bellCount']))), end='', flush=True)
        if n['windowTitle']:
            print('\033]0;' + re.sub(r'[\x00-\x1f\x7f-\x9f]', '', f'{title} · {summary}') + '\007', end='', flush=True)
    if title_only: return
    if sys.platform == 'darwin':
        def launch(cmd):
            try:
                subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
                return True
            except OSError:
                return False

        if n['macosNotification']:
            notifier = shutil.which('terminal-notifier')
            if not notifier or not launch([
                notifier, '-title', title, '-subtitle', f'Task · {task_label}',
                '-message', message, '-open', task.as_uri(),
            ]):
                launch([
                    'osascript', '-e', 'on run argv',
                    '-e', 'display notification (item 1 of argv) with title (item 2 of argv) subtitle (item 3 of argv)',
                    '-e', 'end run', message, title, f'Task · {task_label}',
                ])
        if n['voice']:
            launch(['say', f'{project} · {summary}'])

def validate_plan(steps, state, progress_text):
    ids = {int(x.name[:2]) for x in steps}
    accepted = state.get('accepted', [])
    if not isinstance(accepted, list) or any(not isinstance(x,str) or not re.fullmatch(r'\d{2}',x) for x in accepted):
        raise ValueError('PLAN INTEGRITY ERROR: invalid accepted state')
    rows = {int(x) for x in re.findall(r'(?m)^\|\s*(\d{2})\s*\|', progress_text)}
    expected = set(range(1, max(ids | rows | {int(x) for x in accepted} | {0})+1))
    missing = expected - ids
    if missing or 0 in ids:
        raise ValueError('PLAN INTEGRITY ERROR: missing steps: ' + ', '.join(f'{x:02}' for x in sorted(missing)) + ('; invalid step 00' if 0 in ids else ''))
    if accepted != [f'{x:02}' for x in range(1,len(accepted)+1)]:
        raise ValueError('PLAN INTEGRITY ERROR: accepted steps are not a contiguous prefix')
    marked = set(re.findall(r'(?m)^\|\s*(\d{2})\s*\|\s*ACCEPTED\s*\|', progress_text))
    if marked - set(accepted):
        raise ValueError('PLAN INTEGRITY ERROR: PROGRESS.md contains ACCEPTED absent from state.json: ' + ', '.join(sorted(marked-set(accepted))))


def restricted(c, now=None):
    now = now or datetime.now(ZoneInfo(c["timezone"]))
    work = c["exceptions"].get(now.date().isoformat(), now.isoweekday() in c["days"])
    return work and c["from"] <= now.strftime("%H:%M") < c["to"]

class QuotaPause(Exception): pass



def atomic(path, content):
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as f:
        f.write(content)
        tmp = f.name
    os.replace(tmp, path)


@contextmanager
def feedback_lock(runs):
    with (runs / 'feedback.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def step_feedback(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return []


def queue_feedback(task, message):
    runs = task / 'runs'
    statefile = runs / 'state.json'
    if not message.strip():
        raise ValueError('Feedback must contain text')
    if not statefile.is_file():
        raise ValueError('Task execution has not started yet')
    with feedback_lock(runs):
        state = json.loads(statefile.read_text())
        pending = next((p.name[:2] for p in sorted((task / 'steps').glob('[0-9][0-9]-step.md'))
                        if p.name[:2] not in state['accepted']), None)
        if pending is None:
            raise ValueError('All steps are accepted; create a new task for this feedback')
        path = runs / f'feedback-{pending}.json'
        atomic(path, json.dumps([*step_feedback(path), message.strip()], ensure_ascii=False))
        return pending


def run_process(cmd, root, log, timeout, idle, context=None, launch_env=None, activity_label="OpenCode", progress=None):
    verbose = os.environ.get("FORGE_VERBOSE") == "1"
    last_heartbeat = time.monotonic()
    live = Live()
    from visibility import Metrics
    live_metrics = Metrics()
    warned = False
    calls = 0
    last_activity = time.monotonic()
    session = None
    reason = ''
    denied = False
    optional_denied = False
    with log.open('wb') as out:
        proc = subprocess.Popen(cmd, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True, env={**os.environ, "OPENCODE_DISABLE_CLAUDE_CODE": "true", **(launch_env or {})})
        start = last = time.monotonic()
        explicit_timeout = timeout is not None
        timeout = timeout if explicit_timeout else 7200
        last_write = None
        pending = b''
        def consume(line):
            nonlocal session, reason, warned, calls, last_activity, denied, optional_denied, last_write
            try:
                event = json.loads(line)
                if isinstance(event, dict):
                    live_metrics.feed(event)
                    part = event.get('part') or {}
                    if (event.get('type') == 'tool_use' and part.get('tool') in ('write','edit','apply_patch')
                            and (part.get('state') or {}).get('status') == 'completed'):
                        last_write = time.monotonic()-start
                    if progress and progress.feed(event):
                        atomic(log.with_suffix('.progress.json'), json.dumps(progress.snapshot()))
                        if progress.steps and progress.steps % progress.interval == 0:
                            live.clear()
                            print(f'[PROGRESS] iterations={progress.steps} repeated reads={progress.repeated}', flush=True)
                    last_activity = time.monotonic()
                    from context_manifest import permission_denied
                    if permission_denied(event):
                        if (event.get('part') or {}).get('tool') in ('bash','glob','grep','list','read','task'): optional_denied = True
                        else: denied = True
                    if not verbose and os.environ.get('FORGE_QUIET') != '1':
                        detail = activity(event, root)
                        if event.get('type') == 'tool_use': calls += 1
                        if detail:
                            print('  '+detail, flush=True)
                        state=(event.get('part') or {}).get('state') or {}
                        if event.get('type')=='tool_use' and state.get('status')=='error':
                            print('  Tool error: '+" ".join(str(state.get('error') or state.get('output') or 'see log').split())[:400],flush=True)
                    sid = event.get('sessionID')
                    if isinstance(sid, str) and sid: session = sid
                    if event.get('type') == 'error': reason = json.dumps(event, ensure_ascii=False)
                    elif event.get('type') == 'step_finish':
                        part = event.get('part') or {}
                        if quota_error(reason): reason = ''
                        if part.get('reason') == 'length' and not reason: reason = 'generation_length'
                        elif reason == 'generation_length': reason = ''
                        if context:
                            t = part.get('tokens') or {}; cache = t.get('cache') or {}
                            peak = sum(x for x in (t.get('input'),cache.get('read'),cache.get('write')) if isinstance(x,(int,float)))
                            if peak >= context['softContextTokens'] and (verbose or not warned):
                                warned = True
                                live.clear(); print(f'[CONTEXT] estimated input {peak}', flush=True)
                    elif event.get('type') == 'text' and quota_error(reason): reason = ''
            except (ValueError, UnicodeError): pass
            if not line.lstrip().startswith(b'{') and re.search(rb'(?i)HTTP\s*429|rate limit exceeded|too many requests|quota exceeded', line): reason = line.decode(errors='replace')
            if b'session not found' in line.lower(): reason = 'session not found'
        try:
            with selectors.DefaultSelector() as sel:
                sel.register(proc.stdout, selectors.EVENT_READ)
                while True:
                    now = time.monotonic()
                    deadline = extend_default_deadline(now-start, timeout, last_write, explicit_timeout)
                    if deadline != timeout:
                        print('[PROGRESS] Recent write. Extending default deadline once by 15 minutes.',flush=True)
                        timeout = deadline
                    if now-start >= timeout or now-last >= (idle() if callable(idle) else idle):
                        reason = reason if quota_error(reason) else ('hard timeout' if now-start >= timeout else 'idle timeout')
                        break
                    if not verbose and os.environ.get('FORGE_QUIET') != '1' and dynamic():
                        age=int(now-last_activity)
                        live.update(activity_label+f" | {'OpenCode running' if age<10 else 'OpenCode running; no recent events'} | {duration(now-start)} | last event {duration(age)} | {calls} tools | {live_metrics.label(context)} | no input required")
                    if not verbose and os.environ.get('FORGE_QUIET') != '1' and not dynamic() and now-last_heartbeat >= 60:
                        print(f"  Process running: {duration(now-start)}; last event {duration(now-last_activity)} ago; {calls} tool events; no input required | {live_metrics.label(context)}", flush=True)
                        last_heartbeat = now
                    if not sel.select(timeout=0.2 if dynamic() else 1): continue
                    chunk = os.read(proc.stdout.fileno(), 65536)
                    if not chunk: break
                    last = time.monotonic(); out.write(chunk); out.flush()
                    if verbose:
                        sys.stdout.buffer.write(chunk); sys.stdout.buffer.flush()
                    pending += chunk
                    while b'\n' in pending:
                        line, pending = pending.split(b'\n', 1); consume(line)
                if pending: consume(pending)
            if proc.poll() is None and not reason:
                try: proc.wait(timeout=5)
                except subprocess.TimeoutExpired: reason = 'process did not exit'
        finally:
            live.clear()
            if proc.poll() is None:
                try: os.killpg(proc.pid, signal.SIGTERM)
                except ProcessLookupError: pass
                try: proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    try: os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError: pass
                    proc.wait()
            proc.stdout.close()
    return proc.returncode, session, ('PERMISSION_DENIED: OpenCode rejected a tool call; inspect output log and agent permissions' if denied and not quota_error(reason) else ('OPTIONAL_PERMISSION_DENIED' if optional_denied and not reason else reason))


def plan_digest(plan):
    h = hashlib.sha256()
    for p in sorted([plan / n for n in ('TASK.md','README.md','ARCHITECTURE.md','PROTOCOL.md','AUDIT.md')] + list((plan/'steps').glob('*.md'))):
        if p.is_symlink(): raise ValueError('Symlink in plan')
        h.update(str(p.relative_to(plan)).encode()+b'\0'+p.read_bytes()+b'\0')
    return h.hexdigest()

def main():
    spacing = LaunchSpacing()
    successful_probes = set()
    executor_approvals=set()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=['run', 'status', 'resume', 'doctor', 'stats', 'models'])
    p.add_argument('--approval', action='store_true')
    p.add_argument('--planning', action='store_true')
    p.add_argument('--plan', default='docs/ai-workflow')
    p.add_argument('--model', default=os.getenv('OPENCODE_MODEL'))
    p.add_argument('--review-model', default=os.getenv('OPENCODE_REVIEW_MODEL'))
    p.add_argument('--max-reviews', type=int, default=3)
    p.add_argument('--once', action='store_true')
    p.add_argument('--timeout', type=int, help='Hard limit in seconds. Default 7200 plus one 900s grace period for recent writes.')
    p.add_argument('--retries', type=int, default=None, help='Technical retries per agent')
    p.add_argument('--idle-timeout', type=int, default=None)
    p.add_argument('--retry-delay', type=int, default=None)
    p.add_argument('--min-gap', type=int, default=None)
    p.add_argument('--config', default='bootstrap.config.json')
    p.add_argument('--project-config', action='append', default=[])
    p.add_argument('--quota-policy', choices=['WAIT','PAUSE','ASK_USER'])
    p.add_argument('--step-delay', type=int, default=None, help='Safe pause in seconds between accepted steps (0 disables)')
    p.add_argument('--check', action='store_true')
    p.add_argument('--check-all', action='store_true')
    a = p.parse_args()
    config = Path(a.config).resolve()
    def load_config():
        c = json.loads(json.dumps(DEFAULTS))
        def merge(dst, src):
            for k,v in src.items():
                if isinstance(v,dict) and isinstance(dst.get(k),dict): merge(dst[k],v)
                else: dst[k]=v
        for path in [config, *map(Path,a.project_config)]:
            if path.exists():
                from project_setup import read_config
                merge(c,read_config(path))
        if a.quota_policy: c['quotaPolicy']=a.quota_policy
        if c['quotaPolicy'] not in ('WAIT','PAUSE','ASK_USER'): raise ValueError('Unsupported quota policy')
        if type(c['stepDelaySeconds']) is not int or c['stepDelaySeconds']<0: raise ValueError('Invalid step delay')
        for role in ('executor','reviewer'):
            cfg=c['models'][role]
            if not isinstance(cfg['primary'],str) or not isinstance(cfg['fallbacks'],list) or not all(isinstance(x,str) for x in cfg['fallbacks']): raise ValueError('Invalid model configuration')
        if type(c['models']['fallbackAfterFailures']) is not int or c['models']['fallbackAfterFailures']<1: raise ValueError('Invalid fallback threshold')
        for k,v in c['recovery'].items():
            if type(v) is not int or v < 1: raise ValueError('Invalid recovery setting: '+k)
        if c['recovery']['softContextTokens'] > c['recovery']['hardContextTokens']: raise ValueError('Invalid context thresholds')
        quality_gates.validate(c["qualityGates"])
        return c
    try: c = load_config()
    except (ValueError, TypeError, KeyError, OSError) as exc: p.error(f"[CONFIG ERROR] {exc}; layers: {config}, {a.project_config}")
    step_delay = a.step_delay if a.step_delay is not None else c['stepDelaySeconds']
    if step_delay < 0: p.error('Invalid step delay')
    last_mode = restricted(c)
    def setting(k):
        nonlocal last_mode
        mode = restricted(c)
        if mode != last_mode:
            print('[QUOTA] ' + ('RESTRICTED' if last_mode else 'UNRESTRICTED') + ' -> ' + ('RESTRICTED' if mode else 'UNRESTRICTED'), flush=True)
            last_mode = mode
        override = getattr(a,k)
        return override if override is not None else c['restricted' if restricted(c) else 'unrestricted'][k]
    for mode in ('restricted','unrestricted'):
        for k in ('idle_timeout','retry_delay','retries','min_gap'):
            v = getattr(a,k) if getattr(a,k) is not None else c[mode][k]
            if not isinstance(v,int) or v < (1 if k in ('idle_timeout','retry_delay') else 0): p.error('Invalid retry settings')
    if c['quotaWaitSeconds'] <= 0 or c['maxQuotaWaitSeconds'] <= 0: p.error('Invalid quota wait settings')
    print('Quota mode: ' + ('RESTRICTED' if restricted(c) else 'UNRESTRICTED'), flush=True)
    if a.max_reviews < 1 or (a.timeout is not None and a.timeout < 1):
        p.error('Limits must be positive')
    with busy("Resolving project workspace"):
        root = project_root()
        plan = (root / a.plan).resolve()
    def announce(event, message):
        notify(c, event, message, root=root, plan=plan, planning=a.planning)
    def discover_steps():
        return sorted((plan / 'steps').glob('[0-9][0-9]-step.md'))
    os.environ["FORGE_TIMING_FILE"]=str(task_root(plan)/"timing.jsonl")
    steps = discover_steps()
    if not steps or not (plan / 'PROGRESS.md').is_file():
        p.error(f'Plan not found: {plan}')
    if a.command == 'doctor':
        if not shutil.which('opencode'): p.error('opencode not found')
        subprocess.run(['opencode','--version'], check=True)
        subprocess.run(['opencode','run','--help'], check=True)
        print(f'Plan: {plan}; steps: {len(steps)}')
        return
    runs = plan / 'runs'
    runs.mkdir(exist_ok=True)
    if a.command == 'stats':
        rows=[]
        for f in sorted(runs.glob('*/**/metrics-*.json')):
            try:
                row=json.loads(f.read_text()); row['scope']=str(f.relative_to(plan).parts[1]) if f.relative_to(plan).parts[0]=='planning' else 'execution'; rows.append(row)
            except (OSError,ValueError): continue
        for f in sorted(plan.glob('planning/*/runs/*/**/metrics-*.json')):
            try:
                row=json.loads(f.read_text()); row['scope']=str(f.relative_to(plan).parts[1]) if f.relative_to(plan).parts[0]=='planning' else 'execution'; rows.append(row)
            except (OSError,ValueError): continue
        print(json.dumps({'attempts':rows,'count':len(rows),'agentSeconds':sum(r.get('durationSeconds',0) for r in rows),'summary':summarize(rows),'timing':timing(task_root(plan)),'comparison':comparison(rows),'elapsedSinceTaskFileSeconds':max(0,time.time()-(plan/'TASK.md').stat().st_mtime) if (plan/'TASK.md').exists() else None},ensure_ascii=False,indent=2)); return 0
    healthfile = runs / 'model-health.json'
    def load_health():
        try: return json.loads(healthfile.read_text())
        except (OSError, ValueError): return {}
    health = load_health()
    def mark(model, status):
        health[model] = {'status':status,'checkedAt':time.time()}
        atomic(healthfile,json.dumps(health,indent=2)+'\n')
    def healthy(model):
        row=health.get(model,{})
        return row.get('status') not in ('model_missing','forbidden','permanent') or time.time()-row.get('checkedAt',0)>=c['models']['healthTtlSeconds']
    def catalog():
        with busy('Discovering available OpenCode models'):
            listing=subprocess.run(['opencode','models'],cwd=root,text=True,capture_output=True,timeout=60)
        if listing.returncode: raise RuntimeError('opencode models failed')
        return {x.strip() for x in listing.stdout.splitlines() if re.fullmatch(r'[^\s/]+/[^\s]+',x.strip())}
    statefile = runs / 'state.json'
    with (runs / 'runner.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if a.command == 'models':
            available=catalog()
            configured=set(sum(([c['models'][r]['primary']]+c['models'][r]['fallbacks'] for r in ('executor','reviewer')),[]))
            for model in sorted((available | configured) - {''}):
                allowed=provider_allowed(c, model)
                if (a.check_all or (a.check and model in configured)) and allowed and model in available:
                    try:
                        result=subprocess.run(['opencode','run','--dir',str(root.resolve()),'--format','json','--model',model,'Reply only OK. Do not use tools or read files.'],cwd=root,text=True,capture_output=True,timeout=c['models']['healthCheckTimeout'])
                        events=[]
                        for line in result.stdout.splitlines():
                            try: events.append(json.loads(line))
                            except ValueError: pass
                        errors=[e for e in events if isinstance(e,dict) and e.get('type')=='error']
                        status=error_kind(json.dumps(errors[-1])) if errors else ('ok' if result.returncode==0 and any(isinstance(e,dict) and e.get('type')=='text' for e in events) else 'unknown')
                    except subprocess.TimeoutExpired: status='timeout'
                    mark(model,status)
                    print(model, status,flush=True)
                    if status in ('quota','auth'): break
                    wait(setting('min_gap'), 'Rate limit spacing')
                else: print(model, 'not allowed' if not allowed else ('not listed' if model not in available else health.get(model,{}).get('status','unchecked')),flush=True)
            return 0
        state = json.loads(statefile.read_text()) if statefile.exists() else {'accepted': [], 'current': None}
        def save(): atomic(statefile, json.dumps(state, ensure_ascii=False, indent=2)+'\n')
        def progress():
            path = plan / 'PROGRESS.md'
            s = path.read_text()
            for step in steps:
                n = step.name[:2]
                if n in state['accepted']:
                    s = re.sub(rf'(?m)^\| {n} \| [^|]+\|', f'| {n} | ACCEPTED |', s)
            missing = [f'| {x.name[:2]} | TODO | — | — | — |' for x in steps if not re.search(rf'(?m)^\|\s*{x.name[:2]}\s*\|', s)]
            if missing:
                rows = list(re.finditer(r'(?m)^\|\s*\d{2}\s*\|.*$', s))
                if not rows: raise RuntimeError('Progress table not found')
                pos = rows[-1].end()
                s = s[:pos] + '\n' + '\n'.join(missing) + s[pos:]
            pending = next((x.name[:2] for x in steps if x.name[:2] not in state['accepted']), None)
            s = re.sub(r'(?m)^Текущий шаг:.*$', f'Текущий шаг: {pending or "—"}. Статус: {"IN_PROGRESS" if pending else "COMPLETED"}.', s)
            atomic(path, s)
        validate_plan(steps, state, (plan / 'PROGRESS.md').read_text())
        if a.command == 'status':
            print(json.dumps(state, ensure_ascii=False, indent=2)); print(f'{len(state["accepted"])}/{len(steps)} accepted'); return
        if not shutil.which('opencode'): p.error('opencode not found')
        while True:
            if a.approval and json.loads((plan/'APPROVAL.json').read_text())['sha256'] != plan_digest(plan):
                raise ValueError('Plan changed; approval required')
            if c['models']['reloadBetweenSteps']:
                updated = load_config()
                if updated != c:
                    print('[CONFIG] Configuration changed, reloaded successfully.',flush=True)
                    for role in ('executor','reviewer'):
                        old,new=c['models'][role]['primary'],updated['models'][role]['primary']
                        if old!=new: print(f'[MODEL] {role}: {old} -> {new}',flush=True)
                c = updated
                step_delay = a.step_delay if a.step_delay is not None else c['stepDelaySeconds']
            refreshed = discover_steps()
            added = sorted(set(refreshed) - set(steps))
            if added:
                print('New steps discovered: ' + ', '.join(x.name[:2] for x in added), flush=True)
            steps = refreshed
            if not steps: raise RuntimeError('No steps found; plan directory disappeared')
            validate_plan(steps, state, (plan / 'PROGRESS.md').read_text())
            step = next((x for x in steps if x.name[:2] not in state['accepted']), None)
            if not a.planning and c['qualityGates']['mode'] == 'auto':
                from quality_discovery import require_fresh_catalog
                require_fresh_catalog(c['qualityGates'], root)
            if not a.planning:
                quality_gates.verify_receipts(runs, state, c['qualityGates'])
                if step is None and steps:
                    last = state.get('qualityIndex',{}).get(steps[-1].name[:2],{})
                    if last and last['config'] != quality_gates.digest(c['qualityGates']):
                        raise ValueError('Quality inputs changed after final acceptance. Restore the reviewed inputs or start a fresh reviewed run.')
                    if last.get('tree') and bundles.snapshot(root,runs) != last['tree']:
                        raise ValueError('Workspace changed after final acceptance. Restore the reviewed tree or start a fresh reviewed run.')
                if c['qualityGates']['mode'] == 'auto':
                    ids = {x.name[:2] for x in steps}
                    if steps[-1].read_text().startswith('# Final integration verification'):
                        ids.discard(steps[-1].name[:2])
                    for check in c['qualityGates']['checks']:
                        if check.get('required', True) and set(check.get('steps', [])) - ids:
                            raise ValueError('Required gate targets absent implementation step: '+check['id'])
            progress()
            if step is None: break
            n = step.name[:2]
            feedback_path = runs / f'feedback-{n}.json'
            available = {m for m in catalog() if healthy(m)}
            executor_models = candidates(c,'executor',a.model,available)
            reviewer_models = candidates(c,'reviewer',a.review_model,available,executor_models[0])
            final_step = step.read_text().startswith('# Final integration verification')
            if final_step and step != steps[-1] and not a.planning:
                raise ValueError('Final integration verification must be the last step')
            run_final = final_step or (step == steps[-1] and not a.planning)
            stages = [True] if final_step else ([False, True] if run_final else [False])
            labels = role_labels(a.planning, final_step)
            if a.planning and (plan/'REVISION.json').exists(): labels={'executor':'PLAN REVISION','reviewer':'REVISION REVIEWER'}
            prefix = '[PLAN]' if a.planning else f'[{n}/{len(steps):02}]'
            print(f'{prefix} {labels["executor"]}: {executor_models[0]}; {labels["reviewer"]}: {reviewer_models[0]}',flush=True)
            folder = runs / n; folder.mkdir(exist_ok=True)
            # Keep each attempt distinct; resume never trusts stale verdicts.
            previous = state.get('current') or {}
            feedback = previous.get('feedback', '') if previous.get('step') == n else ''
            state.pop('completedAt', None)
            state['current'] = {'step': n, 'status': 'RUNNING', 'feedback': feedback}; save()
            announce('onStepStarted', f'Step {n}/{len(steps):02} RUNNING')
            rules_cfg = c["projectRules"]
            def agent(role, models, prompt):
                models = [m for m in models if healthy(m)]
                if not models: raise RuntimeError('All configured models unavailable; update config or wait for health TTL')
                model_index = 0
                model = models[0]
                failures = 0
                attempt = folder / (role + '-' + uuid.uuid4().hex[:12]); attempt.mkdir()
                verdict = attempt / 'verdict.json'
                report = attempt / 'report.md'
                if a.planning and (plan/'DRAFT.json').exists():
                    from context_manifest import instructions
                    prompt += instructions(plan,role)
                    if role=='reviewer' and (plan/'REVISION.json').exists():
                        target=Path(json.loads((plan/'DRAFT.json').read_text())['path'])
                        diff=attempt/'revision.diff'; atomic(diff,revision_diff(plan/'previous',target))
                        prompt += f'\nRead deterministic revision diff {diff}. Independently verify changed claims and full coverage; do not repeat unchanged audit unless evidence requires it.'
                prompt += quality_gates.instructions(c["qualityGates"], a.planning, run_final)
                if role == 'executor' and not a.planning:
                    automatic = [check['argv'] for stage in stages
                                 for check in quality_gates.selected_checks(c['qualityGates'], n, stage) if check.get('argv')]
                    if automatic:
                        gate_plan = attempt/'runner-commands.json'
                        atomic(gate_plan, json.dumps(automatic, indent=2))
                        prompt += f'\nСверь команды {gate_plan}. FORGE запустит применимые проверки. Не отмечай их успешными заранее.'
                manifest_data=role_context(plan,step,role,a.planning,final_step,baseline)
                manifest_data.update(rules=inventory(entries) if entries is not None else None,
                                     workload=workload, externalTokens=None, configuredResources=config_counts if role=='executor' else None)
                atomic(attempt/'context.json',json.dumps(manifest_data,ensure_ascii=False,indent=2))
                if not a.planning:
                    prompt += '\nReference documents: '+json.dumps(manifest_data['documents'][1:],ensure_ascii=False)+'\nDo not search runner history.'
                prompt += rules_instructions(rules_path, rules_cfg, role)
                prompt += f'\nРабочая директория уже является корнем проекта. Для дополнительных проверок Git работай без -C, конвейеров и перенаправлений. При отказе необязательной команды используй read/glob/grep; при отказе обязательной операции верни BLOCKED. Не изучай внутренности FORGE, конфиги engine или старые логи. Комментарии пользователю на русском.\nЗапиши подробный отчёт в {report}. Последним действием запиши JSON в {verdict} с полями status и summary (оба строки, summary непустая). Затем заверши работу. Не изменяй другие файлы runs и state.json.\n'
                prompt += f'\nКаждые {c["recovery"]["progressInterval"]} итераций и перед compress кратко обновляй черновик report.md: сделано, доказательства проверок, остаток. Не пиши verdict до завершения. Не перечитывай неизменённые диапазоны без причины.'
                if role == 'executor' and not a.planning:
                    prompt += '\nДо дорогих сборок сопоставь требования текущего шага и ARCHITECTURE.md с изменёнными объявлениями и потребителями. Исправь расхождения в рамках шага, запиши результат в отчёт. Выполни все обязательные проверки.'
                (attempt / 'prompt.md').write_text(prompt)
                session = None
                retry = 0
                launch = 0
                quota_started = None
                quota_deadline = 0
                immediate = False
                fresh = lengths = repairs = 0
                recovery = ''
                repair_status = None
                probed_model = None
                repair_tree = None
                repair_paths = [report, verdict]
                resume_mode = 'initial'
                progress_file = None
                prior = previous.get('progressIndex', '')
                if (role == 'executor' and previous.get('step') == n and isinstance(prior, str)
                        and re.fullmatch(r'executor-[a-f0-9]{12}/output-[0-9]+[.]progress[.]json', prior)):
                    candidate = folder / prior
                    if candidate.is_file() and candidate.resolve() == candidate:
                        progress_file = candidate
                limits = budget(c,model)
                while quota_deadline or retry <= setting("retries"):
                    launch += 1
                    limits=budget(c,model)
                    wait_started=time.monotonic()
                    if quota_deadline:
                        wait(max(0, quota_deadline-time.time()), "Quota wait")
                        quota_deadline = 0
                    elif immediate:
                        immediate = False
                    elif retry:
                        delay = min(900, setting("retry_delay") * 2 ** min(retry-1, 4)) + random.uniform(0, 5)
                        print(f'[{n}] Retry {retry}/{setting("retries")} in {duration(delay)}', flush=True)
                        wait(delay, "Retry backoff")
                    message = prompt if not session else f'Продолжи исходное задание без повторного аудита. Отчёт: {report}; вердикт: {verdict}.'
                    if recovery: message = recovery + '\n' + (prompt if not session else f'Артефакты: {report}, {verdict}. Допустимые статусы указаны в исходном задании. Не повторяй аудит.')
                    if repair_status:
                        message = recovery
                    elif progress_file:
                        message += f'\nИндекс предыдущей попытки {progress_file} содержит пути и статусы инструментов, не доказательства. Сверь изменения, продолжи с оставшихся критериев. Не повторяй успешные проверки без изменения входов.'
                    if not repair_status and role == 'executor' and not a.planning:
                        from agent_policy import ORCHESTRATION_NOTICE
                        message = ORCHESTRATION_NOTICE + '\n\n' + message
                        message += '\nНе используй rm -rf, sudo, git reset --hard, git clean -fd или force push. Для временных файлов используй новую директорию mktemp -d, если разрешено. Для ZIP используй unzip -l или unzip -t, только если политика разрешает команду. Не обходи запреты через другие инструменты. Запиши обязательные артефакты до итогового сообщения.\n'
                    if not repair_status:
                        message += '\nДля compress обязателен непустой topic с этапом и сохраняемым контекстом. Исправляй ошибки аргументов, выполняй обязательные проверки.\n'
                        message += '\nПри ошибке edit (oldString not found) перечитай актуальный файл, найди точный фрагмент с пробелами и переносами, повтори edit и проверь результат чтением. Успешная запись другого файла не исправляет исходную ошибку. Не заявляй об исправлении без проверки. Не обходи отказы разрешений.\n'
                    if not repair_status and (a.planning or role == 'reviewer'):
                        from agent_policy import DIAGNOSTIC_NOTICE, tool_inventory
                        message += '\nPATH inventory (availability only): '+json.dumps(tool_inventory())+'\n'
                    from orchestration import verify_workspace, agent_mode
                    verify_workspace(root, plan)
                    from agent_policy import scoped_agent, executor_launch, revalidate_launch
                    launch_env = None
                    if a.planning or role == 'reviewer':
                        selected, launch_env = scoped_agent(root, plan, attempt, role, a.planning, final_step, c.get('projectOrchestration',{}))
                    else:
                        selected, launch_env = executor_prepared
                    if repair_status:
                        from agent_policy import repair_environment
                        selected, launch_env = repair_environment(root, selected, launch_env, repair_paths)
                    if role == 'executor' and not a.planning:
                        policy=json.loads(launch_env.get('OPENCODE_CONFIG_CONTENT','{}')).get('agent',{}).get(selected,{}).get('permission',{})
                        denies={k:([p for p,v in val.items() if v=='deny'] if isinstance(val,dict) else ['*'] if val=='deny' else []) for k,val in policy.items()}
                        message += '\nEffective explicit denials (not exhaustive): '+json.dumps({k:v for k,v in denies.items() if v},ensure_ascii=False)+'\n'
                    if launch > 1 or progress_file:
                        if report.is_file() and not report.is_symlink() and report.stat().st_size:
                            draft = attempt / f'report-before-{launch}.md'
                            message += f'\nЧерновик предыдущей попытки доступен для чтения в {draft}.'
                        else:
                            message += '\nПредыдущая попытка не оставила черновика в этом каталоге. Не ищи его.'
                        message += f' Новый отчёт запиши в {report}. Не читай этот файл до первой записи.\n'
                    implementation = role == 'executor' and not a.planning and not repair_status
                    if implementation:
                        from agent_policy import compact_notice
                        native = json.loads(launch_env.get('OPENCODE_CONFIG_CONTENT','{}')).get('agent',{}).get(selected,{})
                        message = compact_notice(message, native.get('prompt'), ORCHESTRATION_NOTICE)
                        message += f'\nЗаписывай артефакты только по абсолютным путям {report} и {verdict}. Не создавай runs/ в корне проекта.\n'
                    (attempt / f'launch-{launch}-prompt.md').write_text(message)
                    from agent_policy import check_artifact_permissions
                    check_artifact_permissions(root,launch_env,selected,[report,verdict])
                    print(f'[AGENT] requested primary: {selected}', flush=True)
                    wait_seconds = time.monotonic() - wait_started
                    # Remove stale verdict before retry, retain reports for diagnosis.
                    if verdict.exists(): verdict.rename(attempt / f'verdict-before-{launch}.json')
                    if report.exists(): report.rename(attempt / f'report-before-{launch}.md')
                    cached_probe = False
                    key = None
                    if launch_env and (launch == 1 or repair_status or model != probed_model or (not a.planning and role == 'executor')):
                        from agent_policy import probe, executor_probe, executor_probe_key
                        probed_model = model
                        scoped = a.planning or role == 'reviewer' or bool(repair_status)
                        key = None if scoped else executor_probe_key(root, selected, launch_env, model, attempt)
                        cached_probe = key is not None and key in successful_probes
                        if not cached_probe:
                            wait_seconds += spacing.before(setting('min_gap'), wait)
                            with span('permissionProbe'), busy('Checking actual OpenCode write permissions'):
                                if scoped:
                                    from agent_policy import check_source
                                    check_source(root,launch_env)
                                else:
                                    revalidate_launch(root,selected,launch_env)
                                (probe if scoped else executor_probe)(root, selected, launch_env, model, attempt)
                            if key is not None:
                                successful_probes.add(key)
                    wait_seconds += spacing.before(setting('min_gap'), wait)
                    revalidate_launch(root,selected,launch_env)
                    cmd = ['opencode','run','--dir',str(root.resolve()),'--format','json'] + (['--agent',selected] if selected else []) + (['--model',model] if model else []) + (['--session',session] if session else []) + [message]
                    print(f'{prefix} {labels[role]} — attempt {launch} ({model})', flush=True)
                    log = attempt / f'output-{launch}.log'
                    misplaced = artifact_paths.candidates(root, attempt) if implementation else {}
                    if role == 'executor' and not repair_status:
                        state['current']['progressIndex'] = str(log.with_suffix('.progress.json').relative_to(folder))
                    state['current'].update(role=labels[role], model=model, pid=os.getpid(), forgeVersion=VERSION, agentStartedAt=time.time())
                    save()
                    started = time.monotonic()
                    progress = Progress(limits['progressInterval'])
                    progress_file = log.with_suffix('.progress.json')
                    try:
                        with span('agent'):
                            rc, found, reason = run_process(cmd, root, log, a.timeout, lambda: setting("idle_timeout"), limits, launch_env, activity_label=f"{prefix} {labels[role]}", progress=progress)
                    except KeyboardInterrupt:
                        partial = read_metrics(log) if log.is_file() else {}
                        partial.update(role=role, roleLabel=labels[role], step=n, launch=launch,
                                       durationSeconds=round(time.monotonic()-started,2), classification='interrupted',
                                       iterations=progress.steps, repeatedReads=progress.repeated,
                                       repeatedCommands=progress.repeated_commands, recoveryMode=resume_mode)
                        atomic(attempt / f'metrics-{launch}.json', json.dumps(partial))
                        raise
                    finally:
                        atomic(progress_file, json.dumps(progress.snapshot()))
                    metrics = read_metrics(log)
                    definition = json.loads((launch_env or {}).get('OPENCODE_CONFIG_CONTENT','{}')).get('agent',{}).get(selected,{})
                    metrics.update(repeatedCommands=progress.repeated_commands,
                                   iterationsSinceWrite=progress.steps-progress.last_write,
                                   observedToolSeconds=progress.tool_seconds(),
                                   agentPromptBytes=len((definition.get('prompt') or '').encode()),
                                   resumedSession=bool(session), iterations=progress.steps, repeatedReads=progress.repeated,
                                   recoveryMode=resume_mode, probeCacheHit=cached_probe, probeCacheEligible=key is not None)
                    print(f"[METRICS] {labels[role]} | {duration(time.monotonic()-started)} | peak: {metrics.get('peakInputEstimate')} | tokens: {metrics.get('tokens')} | compactions: {metrics.get('compactions')} | tool errors: {metrics.get('toolErrors')} (recovered: {metrics.get('recoveredToolErrors')}, unresolved/other: {metrics.get('otherToolErrors')})", flush=True)
                    if metrics.get('tokens'):
                        t=metrics['tokens']; denominator=t['input']+t['cacheRead']+t['cacheWrite']
                        metrics['cacheReadShareEstimate']=t['cacheRead']/denominator if denominator else None
                    metrics.update(forgeVersion=VERSION,step=n,role=role,roleLabel=labels[role],waitSeconds=round(wait_seconds,2),promptBytes=len(message.encode()),requestedModel=model,quotaGroup=model_group(c,model),durationSeconds=round(time.monotonic()-started,2),exitCode=rc,quotaError=quota_error(reason),attempt=attempt.name,launch=launch)
                    atomic(attempt / f'metrics-{launch}.json',json.dumps(metrics,indent=2)+'\n')
                    session = found or session
                    if session: atomic(attempt / 'session.txt', session+'\n')
                    if repair_tree and bundles.snapshot(root, runs) != repair_tree:
                        raise RuntimeError('Workspace changed during artifact repair; inspect changes before resume')
                    if misplaced and rc == 0 and reason in ('', 'OPTIONAL_PERMISSION_DENIED'):
                        restored = artifact_paths.reconcile(misplaced, log, session)
                        if restored:
                            metrics['relocatedArtifacts'] = restored
                            print(f'{prefix} Relocated executor artifacts into {attempt}: {restored}', flush=True)
                    v, errors = artifact_check(verdict, report, role)
                    if role == 'executor' and not a.planning and final_step and not errors and v['status'] == 'DONE' and not bundles.final_report(plan):
                        errors.append('FINAL_REPORT.md: missing or empty')
                    if not errors and repair_status and repair_status != 'ASSESS' and v['status'] not in (repair_status, 'BLOCKED'):
                        errors.append('Repair cannot change the prior verdict')
                    if (not repair_status and errors and isinstance(v, dict) and v.get('status') == 'BLOCKED'):
                        raise RuntimeError('Agent blocked work: '+str(v.get('summary') or errors))
                    if not errors and repair_status and v['status'] == repair_status:
                        original = json.loads(repair_verdict.read_text())
                        if v['summary'] != original['summary']:
                            v['summary'] = original['summary']
                            atomic(verdict, json.dumps(v, ensure_ascii=False))
                    if (not errors and repair_status == 'ASSESS' and v['status'] == 'BLOCKED'
                            and v['summary'].startswith('INCOMPLETE:') and rc == 0 and not reason):
                        metrics.update(classification='incomplete', finishReason=reason, artifactErrors=errors)
                        atomic(attempt / f'metrics-{launch}.json', json.dumps(metrics,indent=2))
                        repair_status = repair_tree = None
                        repair_paths = [report, verdict]
                        recovery = 'Заверши только оставшиеся критерии. '+v['summary']
                        session = None
                        resume_mode = 'implementation'
                        immediate = True
                        repairs += 1
                        if repairs > limits['artifactRetries']: raise RuntimeError('Incomplete implementation: '+v['summary'])
                        continue
                    if not errors and rules_cfg["enabled"] and rules_cfg["requireAcknowledgement"] and v["status"] != "BLOCKED" and not acknowledged(report, entries): errors.append("Missing PROJECT_RULES acknowledgement in report")
                    recoverable = (role == 'executor' and not a.planning and errors and not repair_status
                                   and reason in ('', 'OPTIONAL_PERMISSION_DENIED', 'generation_length')
                                   and (rc == 0 or reason == 'generation_length'))
                    changed_tree = bundles.snapshot(root, runs) if recoverable and baseline else None
                    metrics['classification'] = bundles.classify(reason, errors, changed_tree and changed_tree != baseline, report, verdict)
                    if quota_error(reason):
                        metrics['classification'] = 'quota'
                    elif reason and metrics['classification'] == 'interrupted_or_provider':
                        metrics['classification'] = error_kind(reason)
                    if not errors and not reason and v['status'] in ('BLOCKED','CHANGES_REQUESTED'):
                        metrics['classification'] = v['status'].lower()
                    metrics.update(artifactErrors=errors, finishReason=reason, recoverySessions=fresh, artifactRecoveries=repairs)
                    atomic(attempt / f'metrics-{launch}.json',json.dumps(metrics,indent=2)+'\n')
                    if reason=='OPTIONAL_PERMISSION_DENIED' and not errors:
                        print('[DIAGNOSTICS] Optional tool denied; required artifacts validated. See '+str(log), flush=True)
                        reason=''
                    if not errors and not quota_error(reason) and (v['status']=='BLOCKED' or (rc==0 and reason in ('','generation_length'))):
                        if rules_cfg['enabled'] and v['status'] != 'BLOCKED':
                            if rules_cfg['requireAcknowledgement']:
                                print(f'[RULES] {labels[role]}: acknowledgement present (agent report)', flush=True)
                            if role == 'reviewer' and rules_cfg['reviewCompliance']:
                                print(f'[RULES] {labels[role]} verdict: {v["status"]} (see report)', flush=True)
                        mark(model,'ok'); return v, report, model
                    if reason=='OPTIONAL_PERMISSION_DENIED' and rc==0 and errors:
                        print('[RECOVERY] Optional tool denied; recovering missing artifacts without expanding permissions.', flush=True)
                        reason='optional_artifact_recovery'
                    elif reason=='OPTIONAL_PERMISSION_DENIED':
                        raise RuntimeError('Tool permission denied; inspect '+str(log.relative_to(plan)))
                    if reason.startswith('PERMISSION_DENIED:'):
                        raise RuntimeError(reason+'; no automatic retry. Log: '+str(log.relative_to(plan)))
                    print(f'[{n}] Failure: exit={rc}; {reason}; '+ '; '.join(errors), flush=True)
                    if reason == 'generation_length' or (rc == 0 and reason in ('','optional_artifact_recovery') and errors):
                        if reason == 'generation_length':
                            lengths += 1
                            recovery = 'Лимит генерации исчерпан. Продолжи с существующих изменений, выполни только оставшиеся критерии и тесты. Не исследуй весь проект заново.'
                            if role == 'executor' and not a.planning and not repair_status:
                                remaining = bundles.continuation(attempt, launch, step, progress_file, changed_tree)
                                recovery += f' Сверь непроверенные критерии {remaining}. Сохрани границы и зависимости этапа.'
                        else:
                            repairs += 1
                            if repairs > limits['artifactRetries']: raise RuntimeError('Artifact recovery limit: '+ '; '.join(errors))
                            recovery = 'Не повторяй запрещённые команды и не обходи ограничения. Используй безопасные разрешённые альтернативы; если обязательная проверка недоступна, сообщи BLOCKED. Восстановление артефактов: '+ '; '.join(errors)+'. Проверь фактическую готовность задачи, не заявляй DONE/APPROVED без доказательств. Создай корректные отчёт и verdict.'
                        mode = recovery_mode(metrics, session, limits, reason, lengths)
                        if not repair_status and errors == ['Missing PROJECT_RULES acknowledgement in report']:
                            repair_tree = changed_tree
                            repair_status = v['status']
                            repair_report = attempt / f'report-before-{launch+1}.md'
                            repair_verdict = attempt / f'verdict-before-{launch+1}.json'
                        if (recoverable and not repair_status and
                                (changed_tree and changed_tree != baseline or report.is_file() or verdict.is_file()
                                 or not baseline and progress.changed)):
                            repair_status = 'ASSESS'
                            if final_step and not bundles.final_report(plan):
                                repair_paths = [report, verdict, plan/'FINAL_REPORT.md']
                            repair_inputs = [str(attempt / f'{p.stem}-before-{launch+1}{p.suffix}') for p in (report, verdict) if p.is_file()]
                            repair_tree = changed_tree
                            repair_bundle = bundles.bundle(root, attempt, task_tree if final_step else baseline, changed_tree, step, feedback, repair_inputs)
                            repair_inputs.append(str(repair_bundle))
                            if reason == 'generation_length':
                                repair_inputs.append(str(remaining))
                        if repair_status == 'ASSESS':
                            final_instruction = f'Восстанови {repair_paths[-1]} по фактам. ' if len(repair_paths) > 2 else ''
                            recovery = (f'Проверь только готовность этапа {step} по фактам. Документы {manifest_data["documents"]}. '
                                        f'{final_instruction}'
                                        f'Ошибки {errors}. Предыдущие материалы {repair_inputs}. Индекс {progress_file}. '
                                        f'Запиши доказательства в {report}, затем JSON status и непустой summary в {verdict}. '
                                        'DONE только при выполнении всех критериев и обязательных проверок. Не выдумывай результаты. '
                                        'При незавершённой реализации BLOCKED с summary INCOMPLETE: и остатком. При отказе или нехватке доказательств BLOCKED. '
                                        'Не меняй исходники, не запускай команды.' + rules_instructions(rules_path, rules_cfg, role))
                            mode = 'fresh'
                        elif repair_status:
                            recovery = (f'Исправь только отчёт {repair_report} и вердикт {repair_verdict}. '
                                        f'Прочитай реестр {rules_path} и применимые правила. Сохрани доказательства, добавь раздел PROJECT_RULES с прочитанными путями, ограничениями и конфликтами. '
                                        f'Запиши полный отчёт в {report}, затем JSON в {verdict} с исходным статусом {repair_status} и непустым summary. '
                                        'При недостатке доказательств верни BLOCKED с причиной. Не запускай сборки, не меняй код и не обходи запреты.' + rules_instructions(rules_path, rules_cfg, role))
                            mode = 'fresh' if resume_mode != 'repair' else mode
                        resume_mode = 'repair' if repair_status else mode
                        if mode == 'fresh':
                            fresh += 1
                            if fresh > limits['freshSessions']: raise RuntimeError('Fresh session recovery limit reached')
                            session = None
                        print(f'[{n}] RECOVERY: {resume_mode}; {recovery}',flush=True)
                        immediate = True
                        continue
                    if not repair_status:
                        recovery = ''
                    kind = error_kind(reason)
                    if kind in ('model_missing','forbidden','permanent','auth'):
                        if kind == 'auth': raise RuntimeError('Provider authentication failed; check credentials')
                        mark(model,kind)
                        available.discard(model)
                        model_index += 1
                        while model_index < len(models) and not healthy(models[model_index]): model_index += 1
                        if model_index >= len(models): raise RuntimeError('No healthy fallback models; update config or wait for health TTL')
                        model=models[model_index]; session=None; failures=0; immediate=True
                        print(f'[{n}] Immediate fallback ({kind}): {model}',flush=True)
                        continue
                    if quota_error(reason):
                        if quota_started is None: announce('onQuotaExhausted', f'Step {n}: shared quota exhausted')
                        quota_started = quota_started or time.time()
                        policy = 'WAIT' if os.environ.get('FORGE_UNATTENDED')=='1' else c['quotaPolicy']
                        if policy == 'ASK_USER':
                            if not sys.stdin.isatty(): policy = 'PAUSE'
                            else:
                                from interactive import menu
                                with span('userInput'):
                                    policy = 'WAIT' if menu('Quota exhausted', [('n','Pause'),('y','Wait')]) == 'y' else 'PAUSE'
                        delay = max(c['quotaWaitSeconds'], retry_after(reason))
                        if policy == 'PAUSE' or time.time()+delay-quota_started > c['maxQuotaWaitSeconds']:
                            raise QuotaPause('Quota exhausted; resume after reset')
                        quota_deadline = time.time()+delay
                        print(f'[{n}] Shared quota exhausted; waiting {duration(delay)}', flush=True)
                        continue
                    quota_started = None
                    retry += 1
                    failures += 1
                    if failures >= c['models']['fallbackAfterFailures'] and model_index+1 < len(models) and retry <= setting('retries'):
                        model_index += 1; model = models[model_index]; session = None; failures = 0
                        print(f'[{n}] {role} fallback: {model}',flush=True)
                    if reason == 'session not found': session = None
                raise RuntimeError(f'Technical retry limit reached: {attempt}')
            common = f'''Репозиторий: {root}. План: {plan}. Текущий этап: {step}.
Прочитай текущий этап и исходники в его области. Остальные документы плана открывай только для уточнения требований, архитектуры и критериев; не перечитывай уже известные документы. Учитывай незавершённые изменения предыдущих попыток; не откатывай их. Не переходи к другим этапам. Не делай commit, push, reset или очистку чужих изменений. Не выставляй ACCEPTED: это делает runner. При необходимости ответа пользователя верни BLOCKED с конкретным вопросом. Не меняй файлы плана, кроме требуемых отчётов и записей PROGRESS.md; не меняй bootstrap.py.'''
            if a.planning:
                if (plan/'REVISION.json').exists():
                    labels={'executor':'PLAN REVISION','reviewer':'REVISION REVIEWER'}
                common = f'Рабочий каталог: {root}. Прочитай только {step} и указанные там документы. Не изучай служебные файлы FORGE. Не меняй исходники. Используй абсолютные пути. Сохраняй готовые части черновика.'
            try:
                entries = None
                workload = bundles.workload(step, folder)
                rules_path = plan / 'PROJECT_RULES.md'
                if rules_cfg['enabled']:
                    if rules_cfg['reloadBetweenSteps'] or not rules_path.exists() or not (plan/'rule-index.json').is_file():
                        print("[RULES] Discovering project instructions…", flush=True)
                        with span('rules'), busy("Discovering project instructions"):
                            entries = discover_rules(root, rules_cfg, task_root(plan)/"rules-cache.json")
                            publish_registry(rules_path, entries)
                            atomic(plan/'rule-index.json', json.dumps(entries))
                        print(f'[RULES] {len(entries)} instruction files discovered', flush=True)
                        for entry in entries if os.environ.get("FORGE_VERBOSE") == "1" else [e for e in entries if not e["scope"].startswith("conditional")]:
                            path = Path(entry['path'])
                            try: display = str(path.relative_to(root))
                            except ValueError: display = str(path)
                            print(f'  {display} ({entry["scope"]})', flush=True)
                        print(f"[RULES] Conditional catalog: {sum(e['scope'].startswith('conditional') for e in entries)}; /rules for details", flush=True)
                    else:
                        entries = json.loads((plan/'rule-index.json').read_text())
                executor_prepared=None
                config_counts = {}
                if not a.planning:
                    from agent_policy import executor_launch
                    from orchestration import verify_workspace
                    verify_workspace(root, plan)
                    selected_executor = select_agent(root, 'executor', c.get('projectOrchestration',{}))
                    executor_prepared=executor_launch(root, selected_executor, c.get('projectOrchestration',{}), executor_approvals, inventory=config_counts)
                git_available = has_git(root)
                if git_available: print("[GIT] Preparing checkpoint… (no input required)", flush=True)
                with span('checkpoint'), busy("Preparing Git checkpoint"):
                    baseline = checkpoint(root, folder, runs) if git_available else None
                first = runs / steps[0].name[:2] / 'baseline-tree.txt'
                task_tree = first.read_text().strip() if baseline and first.is_file() else None
                if not a.planning and task_tree:
                    if state.get('taskBaseline', task_tree) != task_tree:
                        raise ValueError('Initial Git checkpoint changed. Restore it before resuming.')
                    state['taskBaseline'] = task_tree
                elif not a.planning and state.get('taskBaseline'):
                    raise ValueError('Initial Git checkpoint unavailable. Restore it before resuming.')
                if not a.planning:
                    print('[CONTEXT] Original executor retained. OpenCode system, tools and history token shares unknown. See context.json.', flush=True)
                if os.environ.get('FORGE_VERBOSE') == '1': print(f'[{n}] Git baseline: {baseline}', flush=True)
                if baseline and not a.planning:
                    common += f'\nGit baseline {task_tree if final_step else baseline}. Учитывай новые файлы. Не меняй Git index.'
                elif not a.planning: common += '\nGit недоступен: проверяй фактические файлы и тесты без Git diff; не инициализируй Git без запроса.'
                recovered = recover_delegation(folder, previous, n, rules_cfg['enabled'] and rules_cfg['requireAcknowledgement']) if not a.planning else None
                if (workload['priorAttempts'] or workload['large']) and not a.planning:
                    common += f'\nПредыдущая нагрузка {workload}. Раздели остаток на проверяемые части в черновике отчёта, сохрани все критерии и утверждённый план.'
                review_tree = previous.get('reviewTree') if previous.get('step') == n else None
                if review_tree:
                    state['current']['reviewTree'] = review_tree
                for i in range(1, a.max_reviews+1):
                    notes = [] if a.planning else step_feedback(feedback_path)
                    user_prompt = ''
                    if notes:
                        print(f'{prefix} Applying {len(notes)} user feedback message(s)', flush=True)
                        user_prompt = '\nЗамечания пользователя к реализации в порядке поступления:\n' + '\n'.join(f'- {note}' for note in notes)
                        user_prompt += '\nУчти замечания к уже изменённому коду в рамках утверждённой задачи, даже если этот код относится к принятому этапу. Если замечание требует изменить план или выйти за его рамки, верни BLOCKED с объяснением.'
                    if not a.planning and (feedback or i > 1 or workload['priorAttempts']):
                        current = bundles.snapshot(root, runs) if baseline else None
                        change_index = bundles.bundle(root, folder, task_tree if final_step else baseline,
                                                     current, step, feedback, previous=review_tree)
                        user_prompt += f'\nПродолжение. Проверь остаток и регрессии по {change_index}. Не повторяй неизменившиеся проверки без причины.'
                    if recovered is not None and not notes:
                        v, report, used_model = recovered
                        used_model = used_model or executor_models[0]
                        state['current']['recoveryReason'] = previous.get('recoveryReason', previous.get('reason', '')); save()
                        recovered = None
                        print(f'{prefix} RECOVERED executor artifacts; independent review required', flush=True)
                    else:
                        recovered = None
                        if a.planning:
                            user_prompt += (
                                '\nВ PROGRESS.md обнови существующую строку этапа планирования. '
                                'При DONE строка должна начинаться буквально с `| 01 | DONE |`. '
                                'Оставь в ячейке Step только 01, без пояснений. '
                                'Пояснения запиши в Notes. Не добавляй строки этапов реализации.'
                            )
                        v, report, used_model = agent('executor', executor_models, common + f'\nВыполни только этап {n}, проверь критерии, запусти тесты, обнови PROGRESS.md без ACCEPTED. Предыдущие замечания: {feedback or "нет"}. Допустимые status: DONE, BLOCKED.' + user_prompt)
                    if v['status'] != 'DONE': raise RuntimeError(v['summary'])
                    if final_step and not a.planning and not bundles.final_report(plan):
                        raise RuntimeError('Missing FINAL_REPORT.md')
                    if not a.planning and step_feedback(feedback_path) != notes:
                        print(f'{prefix} New user feedback; retrying execution', flush=True)
                        continue
                    if a.planning and (plan/'DRAFT.json').exists():
                        from forge import draft_files
                        draft_files(Path(json.loads((plan/'DRAFT.json').read_text())['path']))
                    if a.planning and (plan/'DRAFT.json').exists():
                        from context_manifest import digest as draft_digest
                        reviewed_target=Path(json.loads((plan/'DRAFT.json').read_text())['path'])
                        reviewed_digest=draft_digest(reviewed_target)
                    else: reviewed_target=None
                    validation_prompt = ''
                    if reviewed_target is not None:
                        from validation import validate_revision
                        with tempfile.TemporaryDirectory() as tmp:
                            evidence = validate_revision(root,plan,reviewed_target,baseline,lambda: checkpoint(root,Path(tmp),runs))
                        atomic(plan/'VALIDATION.json',json.dumps(evidence,ensure_ascii=True,indent=2))
                        if evidence['sourceChanges']:
                            raise RuntimeError('Planning modified project files; see VALIDATION.json')
                        if not evidence['progressValid']:
                            raise RuntimeError(
                                'Planning progress invalid. Expected exactly one step row in '
                                f'{evidence["progressPath"]}, starting with | 01 | DONE |. '
                                'See VALIDATION.json for parsed statuses.'
                            )
                        validation_prompt = '\nMechanical checks already performed by FORGE: '+json.dumps(evidence,ensure_ascii=True)+'\nDo not repeat file discovery, numbering, audit byte comparison, progress or Git status checks. Null means unavailable, not passed. Independently review semantic coverage, architecture, acceptance criteria and changed factual claims.'
                    receipts = []
                    gate_failures = []
                    validated_tree = None
                    gate_cfg = c['qualityGates']
                    if not a.planning and gate_cfg['mode'] == 'auto':
                        for gate_final, phase, fixer_only in quality_gates.phases(gate_cfg, n, stages):
                            if not (quality_gates.selected_checks(phase, n, gate_final)
                                    or phase.get('gradleDiscovery') or gate_final and phase.get('requireFinalValidator')):
                                continue
                            with span('qualityGates'):
                                evidence_path, gate_rows, expected, gaps, stage_tree = quality_gates.run_stage(
                                    phase, root, folder / ('quality-' + uuid.uuid4().hex[:12]), n, gate_final,
                                    task_tree if gate_final else baseline,
                                    (lambda: bundles.snapshot(root, runs)) if baseline else None)
                            if not stage_tree and not quality_gates.failures(gate_rows):
                                raise ValueError('Quality evidence requires a Git snapshot')
                            if not fixer_only:
                                if validated_tree and validated_tree != stage_tree:
                                    raise ValueError('Workspace changed between validation stages')
                                validated_tree = stage_tree
                            else:
                                # The final post-fixer tree is captured below.
                                validated_tree = None
                            if gaps:
                                validation_prompt += '\nCoverage decisions (independently verify relevance): '+json.dumps(gaps,ensure_ascii=False)
                            gate_failures = quality_gates.failures(gate_rows)
                            validation_prompt += '\nFORGE quality evidence: '+str(evidence_path)+' '+json.dumps(
                                {r['id']: r['status'] for r in gate_rows})
                            print('[QUALITY] '+', '.join(r['id']+': '+r['status'] for r in gate_rows),flush=True)
                            if any(r['status'] in ('BLOCKED','MANUAL_REQUIRED') for r in gate_failures):
                                raise RuntimeError('Required quality gate unavailable; see '+str(evidence_path))
                            if gate_failures:
                                feedback = 'Required quality gates failed: '+str(evidence_path)+' '+json.dumps(gate_failures,ensure_ascii=False)
                                state['current']['feedback']=feedback; save()
                                break
                            receipts.append((expected, gate_rows, evidence_path, gaps, stage_tree))
                        if gate_failures:
                            continue
                    if not a.planning and not any(item[1] for item in receipts):
                        validation_prompt += '\nNo automated runner checks selected. Independently verify applicability and all mandatory evidence.'
                        print('[QUALITY] No automated checks selected. Project validation rules still apply.', flush=True)
                    if not a.planning:
                        current = validated_tree or (bundles.snapshot(root, runs) if baseline else None)
                        bundle_path = bundles.bundle(root, folder, task_tree if final_step else baseline,
                                                     current, step, feedback, [report],
                                                     [item[2] for item in receipts], review_tree)
                        validation_prompt += f'\nСводка и Git diff {bundle_path}. Проверь фактический код и доказательства независимо.'
                        if review_tree:
                            validation_prompt += ' Перепроверь замечания и все затронутые критерии, включая потребителей и новые регрессии. Не полагайся на старые выводы.'
                        review_tree = current
                        state['current']['reviewTree'] = current
                        save()
                    review_notes = user_prompt + '\nПроверь, что каждое замечание учтено, прежде чем вернуть APPROVED.' if notes else ''
                    implementation_checks = '' if a.planning else implementation_review(run_final)
                    v, review, _ = agent('reviewer', candidates(c,'reviewer',a.review_model,available,used_model), common + validation_prompt + implementation_checks + f'\nНезависимо проверь фактические результаты, критерии этапа и применимые тесты. Отчёт исполнителя: {report}. Не изменяй код или PROGRESS.md. Допустимые status: APPROVED, CHANGES_REQUESTED, BLOCKED. APPROVED только если все критерии выполнены.' + review_notes)
                    if v['status'] == 'BLOCKED': raise RuntimeError(v['summary'])
                    with nullcontext() if a.planning else feedback_lock(runs):
                        if not a.planning and step_feedback(feedback_path) != notes:
                            print(f'{prefix} New user feedback; retrying execution', flush=True)
                            continue
                        if v['status'] == 'APPROVED':
                            if reviewed_target is not None:
                                if draft_digest(reviewed_target)!=reviewed_digest: raise RuntimeError('Draft changed during review')
                                atomic(plan/'REVIEW_DIGEST.json',json.dumps({'sha256':reviewed_digest}))
                            if final_step and not a.planning and not bundles.final_report(plan):
                                raise RuntimeError('Missing FINAL_REPORT.md after review')
                            if review_tree and bundles.snapshot(root, runs) != review_tree:
                                raise RuntimeError('Workspace changed during review. Resume for fresh checks.')
                            if not a.planning and load_config()['qualityGates'] != c['qualityGates']:
                                raise RuntimeError('Quality configuration changed during step. Resume for fresh checks.')
                            if a.approval and json.loads((plan/'APPROVAL.json').read_text())['sha256'] != plan_digest(plan):
                                raise RuntimeError('Plan changed during step. Approval required.')
                            quality_gates.verify_receipts(runs, state, c['qualityGates'])
                            if not a.planning:
                                if gate_cfg['mode'] == 'auto':
                                    require_fresh_catalog(gate_cfg,root)
                                quality_gates.record_acceptance(runs, state, gate_cfg, n, review_tree, receipts)
                            state['accepted'].append(n)
                            state['current'] = None
                            if step == steps[-1]:
                                state['completedAt'] = time.time()
                            save()
                    if v['status'] == 'APPROVED':
                        progress()
                        print(f'{prefix} ACCEPTED', flush=True); break
                    if v['status'] != 'CHANGES_REQUESTED': raise RuntimeError(v['summary'])
                    print(f'[{n}] CHANGES REQUESTED: {v["summary"][:240]}', flush=True)
                    state['current'].pop('recoveryReason', None)
                    feedback = f'{v["summary"]}\nПодробности: {review}'
                    state['current']['feedback'] = feedback; save()
                else:
                    if not a.planning and step_feedback(feedback_path):
                        raise RuntimeError('Review iteration limit reached; feedback retained. Use forge resume to continue.')
                    raise RuntimeError('Review iteration limit reached')
            except (Exception, KeyboardInterrupt) as e:
                if state['current'] is None: raise
                state['current']['status'] = 'PAUSED' if isinstance(e, QuotaPause) else 'BLOCKED'; state['current']['reason'] = str(e) or 'Interrupted'; save()
                print(f'[{n}] {state["current"]["status"]}: {state["current"]["reason"]}', file=sys.stderr)
                announce('onBlocked', f'Step {n}: {state["current"]["status"]}')
                return 1
            announce('onStepAccepted', f'Step {n} ACCEPTED' + (f' — next step in {step_delay}s; Ctrl+C to stop' if not a.once and step_delay and any(x.name[:2] not in state['accepted'] for x in discover_steps()) else ''))
            if a.once: return 0
            if step_delay and any(x.name[:2] not in state['accepted'] for x in discover_steps()):
                print(f'[{n}] Safe pause: {step_delay}s before next step. Ctrl+C to stop safely.', flush=True)
                deadline = time.monotonic() + step_delay
                try:
                    wait(max(0, deadline-time.monotonic()), "Safe pause before next step")
                    print(flush=True)
                except KeyboardInterrupt:
                    print('\nStopped safely between steps. Run bootstrap.py resume to continue.', flush=True)
                    return 130
        print('All steps accepted.')
        announce('onCompleted', 'All steps accepted')
    return 0

if __name__ == '__main__':
    try: sys.exit(main())
    except BlockingIOError: sys.exit('Another runner is active')
    except ValueError as e: sys.exit(str(e))
