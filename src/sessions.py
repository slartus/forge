"""List FORGE tasks across workspaces known to this user."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from engine import atomic
from terminal_ui import emit
from version_manager import base


def register_workspace(root):
    registry = base() / 'sessions' / 'workspaces'
    registry.mkdir(parents=True, mode=0o700, exist_ok=True)
    path = str(root.resolve())
    key = hashlib.sha256(path.encode()).hexdigest()
    entry = registry / (key + '.json')
    if not entry.exists():
        atomic(entry, json.dumps(path) + '\n')


def remember_workspace(root):
    try:
        register_workspace(root)
    except OSError as exc:
        emit(f'Could not register workspace for forge sessions: {exc}', file=sys.stderr)


def workspace_task(task):
    """Follow FORGE workspace transfers, including transfers made by older releases."""
    seen = set()
    while task not in seen:
        seen.add(task)
        if task.parent.is_symlink() or task.is_symlink() or not (task / 'TASK.md').is_file():
            raise ValueError(f'Task directory unavailable: {task}')
        redirect = task / 'WORKSPACE_REDIRECT.json'
        if not redirect.exists():
            return task
        data = json.loads(redirect.read_text())
        root = data.get('root') if isinstance(data, dict) else None
        if not isinstance(root, str) or not Path(root).is_absolute():
            raise ValueError(f'Invalid workspace destination: {redirect}')
        task = Path(root).resolve() / '.forge' / task.name
    raise ValueError(f'Workspace redirect cycle: {task}')


def cli(args):
    parser = argparse.ArgumentParser(
        prog='forge sessions', description='List FORGE session IDs and their project paths across registered workspaces')
    parser.add_argument('--register', action='store_true',
                        help='Include existing tasks from the current workspace in the registry')
    options = parser.parse_args(args)
    if options.register:
        from engine import project_root
        register_workspace(project_root())

    tasks = set()
    for entry in sorted((base() / 'sessions' / 'workspaces').glob('*.json')):
        try:
            root = json.loads(entry.read_text())
            if not isinstance(root, str) or not Path(root).is_absolute():
                raise ValueError(f'Invalid workspace entry: {entry}')
            workspace = Path(root) / '.forge'
            if workspace.is_symlink():
                raise ValueError(f'Symlink workspace not allowed: {workspace}')
            for task in workspace.glob('*'):
                if not task.is_symlink() and (task / 'TASK.md').is_file():
                    try:
                        tasks.add(workspace_task(task))
                    except (OSError, ValueError) as exc:
                        emit(f'forge sessions: {exc}', file=sys.stderr)
        except (OSError, ValueError) as exc:
            emit(f'forge sessions: {exc}', file=sys.stderr)

    for task in sorted(tasks, key=lambda task: (task.name, str(task))):
        emit(f'{task.name}\t{task.parent.parent}')
    if not tasks:
        emit('No registered FORGE sessions. Include an existing project with forge -C PATH sessions --register.')
    return 0
