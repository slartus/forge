"""Heuristic release scan; private denylist stays outside the repository."""
import argparse
import re
import zipfile
from pathlib import Path

PATTERNS = {
    'private key': r'-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----',
    'credential token': r'\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|sk-[A-Za-z0-9_-]{20,}|AKIA[A-Z0-9]{16})\b',
    'personal home path': r'/(?:Users|home)/[A-Za-z0-9._-]+/',
}

def scan(path, terms=()):
    with zipfile.ZipFile(path) as archive:
        for item in archive.infolist():
            if item.is_dir(): continue
            parts=Path(item.filename).parts
            if any(p in ('.git','.forge','.opencode','__pycache__','venv','.venv') or p.startswith('.env') for p in parts) or Path(item.filename).suffix in ('.log','.pem','.key','.pyc'):
                yield item.filename, 'runtime or sensitive file'
                continue
            try: content=archive.read(item).decode('utf-8')
            except UnicodeDecodeError:
                yield item.filename, 'non-text file requires manual review'; continue
            for label,pattern in PATTERNS.items():
                if re.search(pattern,content): yield item.filename,label
            for term in terms:
                if term.casefold() in (item.filename+'\n'+content).casefold(): yield item.filename,'private denylist match'

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path); parser.add_argument('--denylist',type=Path)
    args=parser.parse_args(); terms=[s.strip() for s in args.denylist.read_text().splitlines() if s.strip()] if args.denylist else []
    findings=list(scan(args.archive,terms))
    for name,label in findings: print(f'{name}: {label}')
    print(f'{len(findings)} findings')
    raise SystemExit(bool(findings))
