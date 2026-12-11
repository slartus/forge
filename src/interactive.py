from version_manager import VERSION, global_config
"""Interactive foreground shell; engine retains ownership of execution and state."""
import json, os, re, shlex, subprocess, sys
from contextvars import ContextVar
from datetime import datetime

_reader = ContextVar("forge_reader", default=None)
def can_prompt(): return os.environ.get("FORGE_UNATTENDED")!="1" and (_reader.get() is not None or sys.stdin.isatty())
def read_prompt(prompt):
    if os.environ.get("FORGE_UNATTENDED")=="1": raise ValueError("Unattended: input required")
    reader = _reader.get()
    return (reader if reader is not None else input)(prompt)
def _menu_app(title, choices, **kwargs):
    from prompt_toolkit.application import Application
    from prompt_toolkit.layout import Layout, Window
    from prompt_toolkit.layout.controls import FormattedTextControl
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.mouse_events import MouseEventType
    from prompt_toolkit.styles import Style
    selected = 0
    kb = KeyBindings()
    def move(delta):
        nonlocal selected
        selected = (selected + delta) % len(choices)
    def fragments():
        rows = [('', title + '\n')]
        for i, (key, label) in enumerate(choices):
            def click(event, index=i):
                nonlocal selected
                if event.event_type == MouseEventType.MOUSE_UP:
                    selected = index
                    app.invalidate()
            rows.append(('class:selected' if i == selected else '',
                         ('❯ ' if i == selected else '  ') + label + ' [' + key.upper() + ']\n', click))
        rows.append(('', '↑ ↓ выбор · Enter подтвердить · Esc отменить'))
        return rows
    @kb.add('up')
    def up(event): move(-1)
    @kb.add('down')
    def down(event): move(1)
    @kb.add('enter')
    def enter(event): event.app.exit(result=choices[selected][0])
    @kb.add('escape')
    @kb.add('c-c')
    def cancel(event): event.app.exit(result='q')
    for key, _ in choices:
        def shortcut(event, value=key): event.app.exit(result=value)
        kb.add(key.lower())(shortcut)
        if key.upper() != key.lower(): kb.add(key.upper())(shortcut)
    control = FormattedTextControl(fragments, focusable=True, show_cursor=False)
    app = Application(layout=Layout(Window(control, height=len(choices)+2, wrap_lines=False)),
                      key_bindings=kb, full_screen=False, mouse_support=True,
                      erase_when_done=True, style=Style.from_dict({'selected': 'reverse bold'}), **kwargs)
    return app

def menu(title, choices):
    if os.environ.get("FORGE_UNATTENDED")=="1": raise ValueError("Unattended: menu requires input")
    if not choices: return 'q'
    # Critical choices must remain visible in scrollback, independent of ANSI rendering.
    print('\n'+title, flush=True)
    for key,label in choices: print(f'[{key.upper()}] {label}', flush=True)
    allowed={key.lower():key for key,_ in choices}
    while True:
        try:
            # Avoid the shell PromptSession renderer for real terminal input.
            reader=input if sys.stdin.isatty() else read_prompt
            value=reader('Выберите действие ('+'/'.join(k.upper() for k in allowed)+'): ').strip().lower()
        except (EOFError, KeyboardInterrupt): return 'q'
        if value in allowed: return allowed[value]
        print('Введите букву нужного действия. Enter не подтверждает выбор.', flush=True)


def view_text(title, content):
    if sys.stdin.isatty() and sys.stdout.isatty():
        import shutil
        if shutil.which('less'):
            env = dict(os.environ, LESS='', LESSSECURE='1', LESSOPEN='', LESSCLOSE='')
            try:
                result = subprocess.run(['less', '-R'], input=title+'\n\n'+content,
                                        text=True, env=env)
                if result.returncode == 0: return
            except OSError:
                pass
    print(title+'\n\n'+content, flush=True)
    if can_prompt():
        read_prompt('Enter — вернуться к согласованию плана: ')


def edit_text(title):
    if os.environ.get("FORGE_UNATTENDED")=="1": raise ValueError("Unattended: text input required")
    if not sys.stdin.isatty(): return None
    try:
        from prompt_toolkit import PromptSession
        from prompt_toolkit.key_binding import KeyBindings
        kb=KeyBindings()
        @kb.add('c-s')
        def submit(event): event.app.exit(result=event.app.current_buffer.text)
        @kb.add('escape', eager=True)
        def cancel(event): event.app.exit(result=None)
        return PromptSession(multiline=True,key_bindings=kb,mouse_support=True).prompt(title+' (Ctrl+S отправить, Esc отменить)\n')
    except ImportError:
        print('Multiline input requires prompt_toolkit; no task submitted.')
        return None

from pathlib import Path
from terminal_ui import emit as print, enabled
from engine import DEFAULTS, restricted, project_root, has_git

COMMANDS = ['/setup','/quality','/help','/new','/tasks','/sessions','/resume','/plan','/status','/stats','/models','/config','/quota','/logs','/diff','/report','/exit','/file','/plan-only','/doctor','/rules','/verbose','/agents','/skills','/workspace']

def root_path():
    return project_root()

def config(root):
    c=json.loads(json.dumps(DEFAULTS))
    paths=[global_config(),root/'.forge/config.json',root/'.forge/engine/config.json']
    p=paths[0]
    def merge(a,b):
        for k,v in b.items():
            if isinstance(v,dict) and isinstance(a.get(k),dict): merge(a[k],v)
            else: a[k]=v
    for path in paths:
        if path.exists():
            from project_setup import read_config
            merge(c,read_config(path)); p=path
    return p,c

def tasks(root):
    base=root/'.forge'
    return sorted((p for p in base.iterdir() if p.is_dir() and not p.is_symlink() and (p/'TASK.md').is_file()),key=lambda p:p.stat().st_mtime,reverse=True) if base.is_dir() else []

def choose(root, name, ask):
    items=tasks(root)
    if name:
        from forge import resolve_task
        return resolve_task(items,name)
    return choose_task(items, ask)

def choose_task(items, ask, *, show_progress=False):
    if len(items)==1: return items[0]
    if not items: return None
    for i, task in enumerate(items, 1):
        label = f'{i}. {task.name}'
        if show_progress:
            label += f' · {resume_details(task, include_completed=True)}'
        print(label)
    v=ask('Task number (empty cancels): ').strip()
    return items[int(v)-1] if v.isdigit() and 1<=int(v)<=len(items) else None

def resume_details(task, *, include_completed=False):
    try:
        return _progress_details(task, include_completed)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return 'Прогресс недоступен · PROGRESS.md: —'

def _progress_details(task, include_completed):
    redirect = task/'WORKSPACE_REDIRECT.json'
    if redirect.exists():
        task = Path(json.loads(redirect.read_text())['root'])/'.forge'/task.name
        if not task.is_dir():
            return 'Рабочая копия недоступна · PROGRESS.md: —'
    plan = task
    steps = sorted(plan.glob('steps/[0-9][0-9]-step.md'))
    planning = not steps and not (task/'PROGRESS.md').is_file()
    if planning:
        progress = max(task.glob('planning/*/PROGRESS.md'),
                       key=lambda p: p.stat().st_mtime_ns, default=None)
        if progress is not None:
            plan = progress.parent
    progress = plan/'PROGRESS.md'
    try:
        with progress.open() as stream:
            modified = datetime.fromtimestamp(os.fstat(stream.fileno()).st_mtime)
            content = stream.read()
    except FileNotFoundError:
        modified, content = None, ''
    date = modified.strftime('%Y-%m-%d %H:%M:%S') if modified else '—'
    header = re.search(r'^Текущий шаг:\s*(\d{2}|—)\.\s*Статус:\s*(\w+)', content, re.M)
    statefile = plan/'runs/state.json'
    state = json.loads(statefile.read_text()) if statefile.is_file() else {}
    current = (state.get('current') or {}).get('step')
    if not planning:
        pending = [step.name[:2] for step in steps if step.name[:2] not in state.get('accepted', [])]
        completed = (steps and state and not current and not pending) or (
            not state and header and header[2] == 'COMPLETED'
        )
        if completed:
            return f'Завершена · PROGRESS.md: {date}' if include_completed else None
        next_step = next(iter(pending), None)
        reported_step = header[1] if header and header[1] != '—' else None
        step = current or (next_step if state else reported_step) or next_step or '—'
        label = f'Шаг {step}'
    else:
        step = current or (header[1] if header and header[1] != '—' else None)
        label = f'Планирование, шаг {step}' if step else 'Планирование'
    return f'{label} · PROGRESS.md: {date}'

def choose_unfinished(items):
    choices = []
    for task in items:
        details = resume_details(task)
        if details is not None:
            choices.append((task, details))
    if not choices:
        print('В проекте нет незавершённых задач.')
        return None
    if len(choices) == 1:
        return choices[0][0]
    for i, (task, details) in enumerate(choices, 1):
        print(f'{i}. {task.name} · {details}')
    if not can_prompt():
        raise ValueError('Укажите ID задачи: forge resume ID')
    try:
        value = read_prompt('Номер задачи (Enter — отмена): ').strip()
    except (EOFError, KeyboardInterrupt):
        return None
    return next((task for i, (task, _) in enumerate(choices, 1) if str(i) == value), None)

def shell(run, ask=None):
    root=root_path()
    try:
        from rich.console import Console
        from rich.panel import Panel
        console=Console(no_color=not enabled(), color_system=None if not enabled() else "auto")
        emit=lambda s: console.print(s,markup=False,highlight=False)
        console.print(Panel(f'{root}\nType a task or /help',title=f'FORGE v{VERSION}',border_style='cyan'))
    except ImportError:
        emit=print; emit(f'FORGE v{VERSION} | {root}')
    if ask is None:
        try:
            from prompt_toolkit import PromptSession
            from prompt_toolkit.completion import WordCompleter
            from prompt_toolkit.history import InMemoryHistory
            from prompt_toolkit.styles import Style
            from prompt_toolkit.formatted_text import FormattedText
            session=PromptSession(history=InMemoryHistory(),completer=WordCompleter(COMMANDS,sentence=True))
            ask=lambda prompt: session.prompt(FormattedText([('class:prompt',prompt)]),style=Style.from_dict({'prompt':'ansicyan bold'})) if 'NO_COLOR' not in os.environ else session.prompt(prompt)
        except ImportError: ask=input
    def invoke(args):
        token=_reader.set(ask)
        try:
            rc=run(args)
            if rc: emit(f'Command ended with status {rc}; use /resume to continue.')
        except (SystemExit, ValueError, OSError) as e: emit(f'Command ended: {e}')
        finally: _reader.reset(token)
    while True:
        try:
            root=root_path()
            line=ask(f'forge ({root.name}) ❯ ').strip()
            if not line: continue
            if not line.startswith('/'):
                # Explicit task mode avoids collisions with legacy command words.
                invoke(['--task',line]); continue
            cmd,_,tail=line.partition(' '); tail=tail.strip()
            if cmd=='/exit': return 0
            if cmd=='/verbose':
                verbose_enabled = os.environ.get('FORGE_VERBOSE') != '1'
                os.environ['FORGE_VERBOSE'] = '1' if verbose_enabled else '0'
                emit('Verbose output: ' + ('on' if verbose_enabled else 'off')); continue
            if cmd=='/help':
                from help_text import HELP
                emit(HELP); continue
            if cmd=='/doctor' and not tail:
                from diagnostics import doctor
                doctor(); continue
            if cmd=='/new':
                text=tail or edit_text('Новая задача')
                if text: invoke(['--task',text])
                continue
            if cmd=='/file': invoke(['--file',*shlex.split(tail)]); continue
            if cmd=='/plan-only': invoke(['--plan-only','--task',tail or ask('Task: ')]); continue
            if cmd=='/workspace':
                emit(str(root)); subprocess.run(['git','status','--short','--branch'],cwd=root) if has_git(root) else None; continue
            if cmd in ('/rules','/agents','/skills'):
                from project_rules import discover, manifest
                _,c=config(root); entries=discover(root,c['projectRules']); emit(manifest(entries if cmd=='/rules' else [e for e in entries if 'conditional '+cmd[1:] in e['scope']])); continue
            if cmd=='/setup': invoke(['setup']); continue
            if cmd=='/quality': invoke(['quality',*shlex.split(tail)]); continue
            if cmd=='/tasks': invoke(['tasks']); continue
            if cmd=='/sessions': invoke(['sessions',*shlex.split(tail)]); continue
            if cmd=='/diff' and not has_git(root): emit('Git unavailable.'); continue
            if cmd=='/diff': subprocess.run(['git','status','--short'],cwd=root); subprocess.run(['git','--no-pager','diff','HEAD','--stat'],cwd=root); continue
            if cmd in ('/config','/quota'):
                p,c=config(root); emit(str(p) if cmd=='/config' else ('RESTRICTED' if restricted(c) else 'UNRESTRICTED')); continue
            if cmd=='/models' and not tasks(root): subprocess.run(['opencode','models'],cwd=root); continue
            if cmd=='/resume': invoke(['resume', *shlex.split(tail)]); continue
            if cmd in ('/recover','/status','/stats','/models','/doctor','/report','/plan','/logs'):
                task=choose(root,tail,ask)
                if task is None: emit('No task selected.'); continue
                if cmd=='/plan':
                    for p in [task/'README.md',task/'ARCHITECTURE.md',*sorted((task/'steps').glob('*.md'))]:
                        if p.is_file(): emit(f'\n{p.name}\n{p.read_text()}')
                elif cmd=='/logs':
                    logs=sorted(task.rglob('output-*.log'),key=lambda p:p.stat().st_mtime)
                    if logs: emit(str(logs[-1])); emit('\n'.join(logs[-1].read_text(errors='replace').splitlines()[-40:]))
                    else: emit('No logs yet.')
                else: invoke([cmd[1:],task.name])
                continue
            emit('Unknown command. /help')
        except EOFError: return 0
        except KeyboardInterrupt: emit('\nInterrupted. Task state retained by engine; /resume to continue.')
        except (OSError,ValueError,RuntimeError,subprocess.CalledProcessError) as e: emit(str(e))
