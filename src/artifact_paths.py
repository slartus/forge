"""Reconcile executor writes made relative to the workspace instead of the task."""
import json
import os
import stat


def candidates(root, attempt):
    """Only consider paths that were absent before this launch."""
    folder = root / 'runs' / attempt.parent.name / attempt.name
    if folder == attempt or any(p.is_symlink() for p in (root/'runs', folder.parent, folder)):
        return {}
    return {folder / name: attempt / name for name in ('report.md', 'verdict.json')
            if not os.path.lexists(folder / name)}


def reconcile(paths, log, session):
    if not session:
        return []
    missing = {str(src): src for src, dst in paths.items()
               if not os.path.lexists(dst) and src.is_file() and src.resolve() == src}
    if not missing:
        return []
    writes = {}
    with log.open(errors='replace') as stream:
        for line in stream:
            try:
                event = json.loads(line)
                if event['type'] != 'tool_use' or event['sessionID'] != session:
                    continue
                part = event['part']
                state = part['state']
                if part['tool'] == 'write' and state['status'] == 'completed':
                    data = state['input']
                    if data['filePath'] in missing:
                        writes[missing[data['filePath']]] = data.get('content')
            except (ValueError, KeyError, TypeError):
                continue
    restored = []
    for src, content in writes.items():
        dst = paths[src]
        if not isinstance(content, str) or dst.parent.resolve() != dst.parent:
            continue
        info = src.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or src.read_bytes() != content.encode():
            continue
        # Link exclusively so a concurrent writer cannot lose a canonical file.
        try:
            os.link(src, dst, follow_symlinks=False)
        except OSError:
            continue
        if os.path.samestat(info, src.lstat()):
            src.unlink()
        restored.append(dst.name)
    return restored
