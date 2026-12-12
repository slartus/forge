#!/usr/bin/env python3
from version_manager import global_config
import argparse, fcntl, json, os, re, subprocess, sys, time, uuid, shutil
from pathlib import Path
from terminal_ui import emit as print
from orchestration import workspace
from engine import plan_digest, atomic, validate_plan, project_root, has_git, queue_feedback
HOME=Path(__file__).resolve().parent
PLANNING_GRANULARITY = {
    'compact': 'Default to one implementation step for the whole task. Split it only when a distinct result needs independent acceptance before work continues.',
    'balanced': 'Start with one implementation step. Split it only when an independently verifiable result warrants acceptance before continuing because of a concrete dependency, risk, or execution constraint.',
    'granular': 'Prefer smaller checkpoints when each delivers an independently verifiable result that warrants acceptance before continuing.',
}

def progress(path, count):
    path.write_text('# Progress\n\nТекущий шаг: 01. Статус: TODO.\n\n| Step | Status | Paths | Tests | Notes |\n|---|---|---|---|---|\n'+''.join(f'| {i:02} | TODO | — | — | — |\n' for i in range(1,count+1)))

def engine(root, plan, command, approval=False, once=False, planning=False):
    config=global_config()
    overrides=[arg for path in (root/'.forge/config.json',root/'.forge/engine/config.json') for arg in ('--project-config',str(path))]
    return subprocess.call([sys.executable,str(HOME/'engine.py'),command,'--plan',str(plan),'--config',str(config)]+overrides+(['--approval'] if approval else [])+(['--once'] if once else [])+(['--planning'] if planning else []),cwd=root)

def draft_files(target):
    files=[target/n for n in ('AUDIT.md','README.md','ARCHITECTURE.md','PROTOCOL.md')]
    steps=sorted((target/'steps').glob('*.md'))
    for p in files+steps:
        if not p.is_file() or p.is_symlink() or not p.read_text().strip(): raise ValueError(f'Invalid draft file: {p}')
    if not 1<=len(steps)<=98 or [p.name for p in steps]!=[f'{i:02}-step.md' for i in range(1,len(steps)+1)]: raise ValueError(f'Invalid step numbering or count: {target}/steps')
    return files,steps

def resolve_task(tasks, name):
    exact=[p for p in tasks if p.name==name]
    matches=exact or [p for p in tasks if p.name.endswith('-'+name)]
    if len(matches)>1: raise ValueError('Ambiguous task ID: '+', '.join(p.name for p in matches))
    return matches[0] if matches else None

def find_recovery(task):
    stages=sorted((p for p in (task/'planning').glob('*') if p.is_dir() and not p.is_symlink() and not p.name.startswith('.')),key=lambda p:p.stat().st_mtime,reverse=True)
    if stages: print(f'[RECOVERY] Found {len(stages)} planning runs')
    for stage in stages:
        try:
            state=json.loads((stage/'runs/state.json').read_text())
        except (OSError,ValueError) as e:
            print(f'[RECOVERY] {stage.name}: missing/invalid state: {e}'); continue
        if state.get('accepted')!=['01'] or state.get('current') is not None:
            print(f'[RECOVERY] {stage.name}: not accepted, skipped'); continue
        # Never silently fall back to another run if an accepted run is damaged.
        verdicts=sorted((stage/'runs/01').glob('reviewer-*/verdict.json'),key=lambda p:p.stat().st_mtime_ns)
        if not verdicts: raise ValueError(f'{stage.name}: accepted state but reviewer verdict missing')
        verdict=json.loads(verdicts[-1].read_text())
        if verdict.get('status')!='APPROVED' or not str(verdict.get('summary','')).strip():
            raise ValueError(f'{stage.name}: latest reviewer verdict is not APPROVED')
        target=stage/'draft'
        if (stage/'DRAFT.json').exists():
            target=Path(json.loads((stage/'DRAFT.json').read_text())['path'])
        if not target.is_dir(): raise ValueError(f'{stage.name}: reviewed draft missing: {target}')
        if not target.resolve().is_relative_to(stage.resolve()) or target.is_symlink():
            raise ValueError(f'{stage.name}: draft must be inside its planning run')
        files,steps=draft_files(target)
        print(f'[RECOVERY] {stage.name}: APPROVED; {len(steps)} steps; no model calls')
        if (stage/'REVIEW_DIGEST.json').exists():
            from context_manifest import digest
            if digest(target)!=json.loads((stage/'REVIEW_DIGEST.json').read_text())['sha256']: raise ValueError('Reviewed draft digest mismatch')
        else: print('[RECOVERY] Legacy review has no content digest; verify plan before user approval')
        return target
    return None

def recover(task):
    if (task/'WORKSPACE_REDIRECT.json').exists(): raise ValueError('Task moved; run recover in destination workspace')
    if (task/'steps').exists() or (task/'runs/state.json').exists(): raise ValueError('Published plan or execution already exists; use resume')
    target=find_recovery(task)
    if target is None: raise ValueError('No accepted planning run found; no model calls made')
    publish_plan(task,target)
    print('[RECOVERY] Published; WAITING_FOR_APPROVAL. Run forge resume '+task.name)
    return 0

def prepare(root, task, feedback=''):
    from interactive import config
    root=root.resolve(); task=task.resolve()
    stages=sorted((p for p in (task/'planning').glob('*') if p.is_dir() and not p.is_symlink() and not p.name.startswith('.')),key=lambda p:p.stat().st_mtime,reverse=True)
    if not feedback:
        recovered=find_recovery(task)
        if recovered:
            return publish_plan(task,recovered)
    stage=stages[0] if stages and not feedback else None
    if stage and (stage/'runs/state.json').exists():
        target=Path(json.loads((stage/'DRAFT.json').read_text())['path']) if (stage/'DRAFT.json').exists() else (stage/'draft' if (stage/'draft').exists() else task/'draft')
        atomic(stage/'DRAFT.json',json.dumps({'path':str(target)}))
        if engine(root,stage,'resume',once=True,planning=True): return False
    else:
        stage=task/'planning'/uuid.uuid4().hex[:10]; (stage/'steps').mkdir(parents=True)
        target=stage/'draft'; target.mkdir()
        if feedback:
            old=stage/'previous'
            old.mkdir(); (old/'steps').mkdir()
            for name in ('AUDIT.md','README.md','ARCHITECTURE.md','PROTOCOL.md'):
                shutil.copyfile(task/name,old/name)
            published=sorted((task/'steps').glob('*.md'))
            for item in published[:-1]: shutil.copyfile(item,old/'steps'/item.name)
            draft_files(old)
            (target/'steps').mkdir()
            shutil.copyfile(old/'AUDIT.md',target/'AUDIT.md')
            atomic(stage/'REVISION.json',json.dumps({'previous':str(old),'feedback':feedback,'baseDigest':plan_digest(task)}))
        atomic(stage/'DRAFT.json',json.dumps({'path':str(target)}))
        probe=target/'.write-probe'; probe.write_text('ok'); probe.unlink()
        for n in ('README.md','ARCHITECTURE.md','PROTOCOL.md'):
            (stage/n).write_text('Planning only. No source changes. Review plan artifacts, not implementation.\n')
        progress(stage/'PROGRESS.md',1)
        mode=config(root)[1].get('planningGranularity','balanced')
        if mode not in PLANNING_GRANULARITY: raise ValueError('Invalid planningGranularity')
        (stage/'steps/01-step.md').write_text(f'''# {'PLAN REVISION' if feedback else 'Planning and independent plan review'}
Read original task at {task/'TASK.md'}. Project: {root}.
Write plan ONLY under absolute path {target}. Do not inspect FORGE internals or modify source, Git index or dependencies. Preserve existing audit and draft when revising. User feedback: {feedback or 'none'}.
{('Previous reviewed plan (read only): '+str(stage/'previous')+'. Read its four documents and steps directly. Do not glob task history. Preserve audit unless evidence requires changes. The NEW draft starts with audit only and an empty steps directory. Write the new documents and numbered steps directly; no deletion or shell discovery is needed. Reviewer compares old and new coverage, verifies changed claims and overall integrity.') if feedback else ''}
Create AUDIT.md, README.md, ARCHITECTURE.md, PROTOCOL.md and contiguous steps/01-step.md through NN-step.md (1–98).

Planner. Granularity {mode}. {PLANNING_GRANULARITY[mode]}
Keep code, tests, configuration, packaging and documentation for the same result together across files, layers and modules. Investigate existing behavior and contracts in AUDIT.md during planning. A layer boundary, research alone, or a repeated build/check for the same result is insufficient reason for a step. For each boundary in a multi-step plan, explain in README.md what can be accepted independently and why acceptance matters before moving on.
Each step specifies goal, scope, acceptance, tests, dependencies and handoff. Estimate files, components, independent criteria, dependency chains, test cost and context per step. Split oversized results at independently verifiable boundaries. Reviewer checks these estimates. Avoid empty steps and separate commits/PRs unless requested. The runner adds the final integration step.

Independent reviewer. Check coverage, factual claims and feasibility. Apply the same granularity rule to every boundary. Return CHANGES_REQUESTED if the plan splits one result without a concrete reason for independent acceptance. Name the steps to merge and the result they should deliver together. User-facing comments in Russian.\n''')
        if engine(root,stage,'run',once=True,planning=True):
            if feedback: print('[PLAN] REVISION_FAILED; previous published plan retained')
            return False
    files,steps=draft_files(target)
    return publish_plan(task,target)

def publish_plan(task,target):
    files,steps=draft_files(target)
    if (task/'steps').exists():
        history=task/'plan-history'/uuid.uuid4().hex[:10]; history.mkdir(parents=True)
        for p in [task/'steps']+[task/x.name for x in files]+[task/'PROGRESS.md',task/'APPROVAL.json']:
            if p.exists(): shutil.move(str(p),history/p.name)
    for p in files: shutil.copyfile(p,task/p.name)
    shutil.copytree(target/'steps',task/'steps')
    (task/'steps'/f'{len(steps)+1:02}-step.md').write_text('# Final integration verification\nVerify original TASK.md against actual implementation, run relevant integration/regression checks, fix only defects within approved scope, write FINAL_REPORT.md with results, limitations and commands. Independent reviewer must verify the whole task, not just this step.\n')
    progress(task/'PROGRESS.md',len(steps)+1)
    print(f'[PLAN] {len(steps)} implementation steps + final verification', flush=True)
    return True

def approve(task, yes):
    from interactive import can_prompt, menu, edit_text, view_text
    from accounting import span
    while True:
        digest=plan_digest(task)
        if (task/'APPROVAL.json').exists() and json.loads((task/'APPROVAL.json').read_text()).get('sha256')==digest: return True
        print('\n=== PLAN ===\n'+(task/'README.md').read_text())
        for p in sorted((task/'steps').glob('*.md')): print(p.name, p.read_text().splitlines()[0])
        print('Full plan:',task)
        if yes: choice='a'
        elif not can_prompt(): return False
        else:
            with span('userInput',task/'timing.jsonl'): choice=menu('Согласование плана', [('v','Посмотреть полный план'),('f','Отправить на корректировку'),('a','Утвердить и начать выполнение'),('q','Сохранить и выйти')])
        if choice=='a':
            if digest!=plan_digest(task): continue
            atomic(task/'APPROVAL.json',json.dumps({'sha256':digest,'approvedAt':time.time()})+'\n'); return True
        if choice=='v':
            files=[task/name for name in ('TASK.md','AUDIT.md','README.md','ARCHITECTURE.md','PROTOCOL.md')]
            files+=sorted((task/'steps').glob('*.md'))
            content='\n\n'.join(f'=== {p.relative_to(task)} ===\n'+p.read_text() for p in files if p.is_file())
            with span('userInput',task/'timing.jsonl'): view_text('Полный план — q: вернуться',content)
        elif choice=='f':
            if (task/'runs/state.json').exists(): raise ValueError('Replanning after execution requires a new task; existing progress preserved')
            with span('userInput',task/'timing.jsonl'): feedback=edit_text('Замечания к плану')
            if not feedback: continue
            if menu('Запустить корректировку?', [('n','Нет'),('y','Да')])!='y': continue
            if not prepare(task.parent.parent,task,feedback):
                print('[PLAN] Previous plan remains available; choose resume to review it')
                return False
        elif choice=='q': return False

def main(argv=None):
    args=list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == 'sessions':
        from sessions import cli
        return cli(args[1:])
    if args and args[0] in ("versions", "rollback", "upgrade"):
        from version_manager import cli
        return cli(args)
    if args and args[0]=="quality":
        from quality_cli import cli
        from interactive import read_prompt
        return cli(project_root(),args[1:],ask=read_prompt)
    if args and args[0] == 'feedback':
        parser = argparse.ArgumentParser(
            prog='forge feedback', description='Queue a code correction for the next unaccepted step')
        parser.add_argument('id', metavar='ID', nargs='?',
                            help='Task ID. Omit to use the only task or choose from a list with steps and PROGRESS.md modification times.')
        parser.add_argument('message', metavar='TEXT', help='Feedback text as one argument')
        feedback = parser.parse_args(args[1:])
        from interactive import can_prompt, choose_task, read_prompt, tasks
        root = project_root()
        base = root / '.forge'
        if base.is_symlink(): raise ValueError('Symlink workspace not allowed')
        items = tasks(root)
        if feedback.id is not None:
            task = resolve_task(items, feedback.id)
            if task is None: raise ValueError('Task not found; use forge tasks')
        else:
            if not items: raise ValueError('No tasks found in this project')
            if len(items) > 1 and not can_prompt():
                raise ValueError('Multiple tasks found; use forge tasks and specify an ID: forge feedback ID TEXT')
            try:
                task = choose_task(items, read_prompt, show_progress=True)
            except (EOFError, KeyboardInterrupt):
                task = None
            if task is None:
                print('No task selected.')
                return 1
        redirect = task / 'WORKSPACE_REDIRECT.json'
        if redirect.exists():
            task = Path(json.loads(redirect.read_text())['root']) / '.forge' / task.name
        step = queue_feedback(task, feedback.message)
        print(f'[{task.name}] Feedback queued for step {step}', flush=True)
        return 0
    p=argparse.ArgumentParser(description='FORGE autonomous task runner'); p.add_argument('text',nargs='?'); p.add_argument('id',nargs='?'); p.add_argument('--latest',action='store_true',help=argparse.SUPPRESS); p.add_argument('--task'); p.add_argument('--file',type=Path); p.add_argument('--unattended',action='store_true'); p.add_argument('--yes',action='store_true'); p.add_argument('--plan-only',action='store_true'); p.add_argument('--once',action='store_true'); p.add_argument('--watch',action='store_true'); p.add_argument('--anonymous',action='store_true',help='Export numeric performance data with forge stats'); a=p.parse_args(argv)
    if a.anonymous and a.text != 'stats': p.error('--anonymous requires stats')
    if a.unattended: os.environ['FORGE_UNATTENDED']='1'
    if os.environ.get('FORGE_UNATTENDED')=='1': a.yes=True
    if a.text=='setup' and not a.id:
        from project_setup import locked_wizard
        return 0 if locked_wizard(project_root(),force=True) else 1
    if a.text=='permissions' and not a.id:
        from interactive import config
        from orchestration import select_agent
        from agent_policy import executor_launch
        root=project_root(); cfg=config(root)[1].get('projectOrchestration',{})
        executor_launch(root,select_agent(root,'executor',cfg),cfg,set())
        print('Permission verification finished'); return 0
    if a.text=='doctor' and not a.id and not a.task and not a.file:
        from diagnostics import doctor
        return doctor()
    root=project_root(); base=root/'.forge'
    if not a.task and not a.file and a.text in ('status','stats','report','tasks'):
        from observer import observe
        return observe(base,a.text,a.id,a.latest,a.watch,anonymous=a.anonymous)
    if a.watch: p.error('--watch requires status')
    base.mkdir(exist_ok=True)
    if base.is_symlink(): raise ValueError('Symlink workspace not allowed')
    exclude=None
    if has_git(root):
        exclude=root/Path(subprocess.check_output(['git','rev-parse','--git-path','info/exclude'],cwd=root,text=True).strip()); exclude.parent.mkdir(parents=True,exist_ok=True)
    with (base/'project.lock').open('a') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: raise ValueError(f'Project is busy: {root}. Use forge status --watch to observe.')
        if exclude is not None and '/.forge/' not in (exclude.read_text().splitlines() if exclude.exists() else []):
            with exclude.open('a') as f: f.write('\n/.forge/\n')
        tasks=sorted([x for x in base.iterdir() if x.is_dir() and not x.is_symlink() and (x/'TASK.md').is_file()],key=lambda x:x.stat().st_mtime,reverse=True)
        if a.text=='tasks' and not a.task:
            for x in tasks: print(x.name, ('MOVED → '+json.loads((x/'WORKSPACE_REDIRECT.json').read_text())['root']) if (x/'WORKSPACE_REDIRECT.json').exists() else '')
            return 0
        if a.text in ('resume','recover','status','stats','report','models','doctor') and not a.file and not a.task:
            if a.id: task=resolve_task(tasks,a.id)
            elif tasks and getattr(a,'latest',False): task=tasks[0]
            elif a.text=='resume' and not a.latest:
                from interactive import choose_unfinished
                task=choose_unfinished(tasks)
                if task is None: return 0
            elif len(tasks)==1: task=tasks[0]
            else: raise ValueError('Specify task ID; use forge tasks')
            if task is None: raise ValueError('Task not found')
            if a.text in ('resume', 'recover'):
                from sessions import remember_workspace
                remember_workspace(root)
            if a.text=='recover': return recover(task)
            if a.text=='report': print((task/'FINAL_REPORT.md').read_text()); return 0
            if a.text!='resume': return engine(root,task,a.text)
        else:
            text=a.file.read_text() if a.file else (a.task if a.task is not None else a.text)
            if not text or not text.strip(): p.error('Provide a task or --file')
            from sessions import remember_workspace
            remember_workspace(root)
            slug=re.sub(r'[^a-z0-9]+','-',text.lower()).strip('-')[:55].rstrip('-') or 'task'
            task=base/(slug+'-'+uuid.uuid4().hex[:8]); task.mkdir(); (task/'TASK.md').write_text(text+'\n')
        print('Task:',task.name,flush=True)
        redirect=task/'WORKSPACE_REDIRECT.json'
        if redirect.exists():
            destination=Path(json.loads(redirect.read_text())['root'])
        else:
            destination=workspace(root,task,a.yes)
        if not destination: print('WAITING_FOR_WORKSPACE'); return 1 if os.environ.get('FORGE_UNATTENDED')=='1' else 0
        if isinstance(destination,Path):
            os.chdir(destination)
            return main(['resume',task.name]+(['--yes'] if a.yes else [])+(['--once'] if a.once else [])+(['--plan-only'] if a.plan_only else []))
        from project_setup import wizard
        if not wizard(root): return 1
        if not a.plan_only:
            from interactive import config
            from orchestration import select_agent
            from agent_policy import executor_launch
            cfg=config(root)[1].get('projectOrchestration',{})
            print('[PREFLIGHT] Checking executor configuration before planning/approval',flush=True)
            try:
                executor_launch(root,select_agent(root,'executor',cfg),cfg,set())
            except (ValueError,OSError,subprocess.TimeoutExpired) as exc:
                from agent_policy import safe_stderr
                message=safe_stderr(str(exc).encode())
                log=task/'executor-preflight.log'
                atomic(log,message+'\n')
                print(f'[CONFIG ERROR] {message}\n[PREFLIGHT] Log: {log.resolve()}\nFix OpenCode/project configuration and resume; existing plan preserved.',flush=True)
                return 1
        if not (task/'steps').exists() and not prepare(root,task): return 1
        if a.plan_only: return 0
        if not approve(task,a.yes): print('WAITING_FOR_APPROVAL'); return 0
        if not workspace(root,task,a.yes): print('WAITING_FOR_WORKSPACE'); return 0
        return engine(root,task,'resume',approval=True,once=a.once)
def launch(argv=None):
    args=list(sys.argv[1:] if argv is None else argv)
    parser=argparse.ArgumentParser(add_help=False,allow_abbrev=False)
    parser.add_argument('-C','--directory',type=Path)
    parser.add_argument('--prompt')
    parser.add_argument('--verbose',action='store_true')
    parser.add_argument('--quiet',action='store_true')
    parser.add_argument('--no-color',action='store_true')
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--continue',dest='latest',action='store_true')
    group.add_argument('--resume',action='store_true')
    opts,rest=parser.parse_known_args(args)
    if rest in (['--help'],['-h']):
        from help_text import HELP
        print(HELP); return 0
    if opts.no_color: os.environ['NO_COLOR']='1'
    if opts.quiet: os.environ['FORGE_QUIET']='1'
    if opts.verbose: os.environ["FORGE_VERBOSE"]="1"
    directory=opts.directory
    if directory is None and rest and rest[0] != 'sessions' and not rest[0].startswith('-'):
        candidate=Path(rest[0]).expanduser()
        if candidate.is_dir() or rest[0].startswith(('/', './', '../', '~')):
            directory=candidate; rest.pop(0)
    if directory is not None:
        directory=directory.expanduser().resolve()
        if not directory.is_dir(): parser.error(f'Directory not found: {directory}')
        os.chdir(directory)
    if opts.prompt is not None:
        if opts.latest or opts.resume: parser.error('--prompt conflicts with resume options')
        rest.extend(['--task',opts.prompt])
    if opts.latest: rest=['resume','--latest',*rest]
    if opts.resume and '--unattended' in rest: parser.error('Use resume TASK_ID --unattended or --continue --unattended')
    if opts.resume:
        rest=['resume',*rest]
    if not rest and sys.stdin.isatty():
        from interactive import shell
        from project_setup import locked_wizard
        if not locked_wizard(project_root()): return 1
        return shell(main)
    return main(rest)

if __name__=='__main__':
    try: sys.exit(launch())
    except KeyboardInterrupt: sys.exit(130)
    except (OSError,ValueError,RuntimeError,subprocess.CalledProcessError) as e: sys.exit(str(e))
