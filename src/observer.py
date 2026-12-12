"""Read-only snapshots, including unpublished planning runs; no runner locks."""
import json, time, os
from pathlib import Path
from terminal_ui import emit, duration
from accounting import timing, comparison, performance
from optimization import summarize

def snapshot(task):
    stages=sorted((task/'planning').glob('*/runs/state.json'),key=lambda p:p.stat().st_mtime,reverse=True)
    statefile=task/'runs/state.json'
    if not statefile.exists() and stages: statefile=stages[0]
    plan=statefile.parent.parent
    state=json.loads(statefile.read_text()) if statefile.exists() else {'accepted': [], 'current': None}
    logs=sorted(plan.glob('runs/*/*/output-*.log'),key=lambda p:p.stat().st_mtime,reverse=True)
    result={'task':task.name,'phase':'planning' if plan!=task else 'execution' if statefile.exists() else 'not started / awaiting approval','steps':len(list(plan.glob('steps/[0-9][0-9]-step.md'))),**state}
    if logs:
        log=logs[0]; result['lastLog']=str(log); result['lastLogAgeSeconds']=max(0,int(time.time()-log.stat().st_mtime)); result['lastLoggedRole']=log.parent.name.split('-')[0]
    return result

def observe(base,command,task_id=None,latest=False,watch=False,anonymous=False):
    if watch and command!='status': raise ValueError('--watch requires status')
    if base.is_symlink(): raise ValueError('Symlink workspace not allowed')
    tasks=sorted((p for p in base.glob('*') if p.is_dir() and not p.is_symlink() and (p/'TASK.md').is_file()),key=lambda p:p.stat().st_mtime,reverse=True)
    if command=='tasks':
        for p in tasks: emit(p.name)
        return 0
    if task_id:
        matches=[p for p in tasks if p.name==task_id] or [p for p in tasks if p.name.endswith('-'+task_id)]
        if len(matches)!=1: raise ValueError('Task not found or ambiguous: '+task_id)
        task=matches[0]
    elif tasks and (latest or len(tasks)==1 or command=='status'): task=tasks[0]
    else: raise ValueError('Specify task ID; use forge tasks')
    if command=='report':
        report=task/'FINAL_REPORT.md'
        emit(report.read_text() if report.exists() else 'Final report not available yet.'); return 0
    if command=='stats':
        rows=[]
        for f in sorted(task.glob('runs/*/**/metrics-*.json'))+sorted(task.glob('planning/*/runs/*/**/metrics-*.json')):
            try:
                row=json.loads(f.read_text()); parts=f.relative_to(task).parts; row['scope']=parts[1] if parts[0]=='planning' else 'execution'; rows.append(row)
            except (OSError,ValueError): continue
        intervals = timing(task)
        profile = performance(rows, intervals)
        statefile = task/'runs/state.json'
        if statefile.is_file():
            state = json.loads(statefile.read_text())
            end = state.get('completedAt')
            if type(end) in (float,int):
                profile['taskFileToCompletionSeconds'] = max(0, end-(task/'TASK.md').stat().st_mtime)
        if anonymous:
            emit(json.dumps(profile, indent=2))
            return 0
        emit(json.dumps({'performance':profile,'attempts':rows,'count':len(rows),'agentSeconds':sum(r.get('durationSeconds',0) for r in rows),'summary':summarize(rows),'timing':intervals,'comparison':comparison(rows),'elapsedSinceTaskFileSeconds':max(0,time.time()-(task/'TASK.md').stat().st_mtime)},ensure_ascii=False,indent=2)); return 0
    try:
        while True:
            try:
                state=snapshot(task)
                emit(json.dumps(state,ensure_ascii=False,indent=2),flush=True)
                emit(f'{len(state["accepted"])}/{state["steps"]} accepted',flush=True)
            except (OSError,ValueError) as e:
                if not watch: raise
                emit(f'Snapshot temporarily unavailable: {e}',flush=True)
            if not watch: return 0
            time.sleep(5)
    except KeyboardInterrupt: return 0
