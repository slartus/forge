"""Reconcile executor writes made relative to the workspace instead of the task."""
import json
import os
import stat
import tempfile
from pathlib import Path


def candidates(root, attempt):
    """Only consider paths that were absent before this launch."""
    folder = root / 'runs' / attempt.parent.name / attempt.name
    if folder == attempt or any(p.is_symlink() for p in (root/'runs', folder.parent, folder)):
        return {}
    return {folder / name: attempt / name for name in ('report.md', 'verdict.json')
            if not os.path.lexists(folder / name)}


def reconcile(paths, log, session):
    if not session or not paths or log.is_symlink() or not log.is_file():
        return []
    writes = {}
    root = next(iter(paths)).parents[3]
    try:
        with log.open('rb') as stream:
            for line in stream:
                try:
                    event = json.loads(line)
                    if event['type'] != 'tool_use' or event['sessionID'] != session:
                        continue
                    part = event['part']
                    state = part['state']
                    data = state['input']
                    src = root / data['filePath']
                    if src in paths and part['tool'] in ('write','edit'):
                        writes[src] = (data.get('content') if part['tool'] == 'write'
                                       and state['status'] == 'completed' else None)
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        return []
    restored = []
    for src, content in writes.items():
        dst = paths[src]
        if not isinstance(content, str) or os.path.lexists(dst):
            continue
        try:
            if src.resolve() != src or dst.parent.resolve() != dst.parent:
                continue
            info = src.lstat()
            data = content.encode()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or src.read_bytes() != data:
                continue
            # Publish immutable event bytes exclusively. A surviving misplaced
            # file must not alias the accepted artifact after an interruption.
            with tempfile.NamedTemporaryFile(dir=dst.parent) as tmp:
                tmp.write(data)
                tmp.flush()
                if not unchanged(src, info, data):
                    continue
                os.link(tmp.name, dst, follow_symlinks=False)
            restored.append(dst.name)
            if unchanged(src, info, data):
                src.unlink()
        except (OSError, UnicodeError, RuntimeError):
            continue
    return restored


def unchanged(path, info, data):
    current = path.lstat()
    return (os.path.samestat(info,current) and current.st_nlink == 1
            and current.st_ctime_ns == info.st_ctime_ns and path.read_bytes() == data)
