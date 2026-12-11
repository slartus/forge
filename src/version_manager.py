"""Atomic release selection; installed releases are never overwritten or removed."""
import argparse, fcntl, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path
VERSION='1.12.12'

def base(): return Path.home()/'.forge'
def global_config():
    p=Path(__file__).resolve().parent
    return p.parent.parent/'engine/config.json' if p.parent.name=='versions' else p/'config.json'
def valid(root, version):
    return bool(re.fullmatch(r'\d+\.\d+\.\d+',version)) and (root/'versions'/version/'READY').is_file() and (root/'versions'/version/'forge.py').is_file() and (root/'versions'/version/'venv/bin/python').is_file()
def select(root, version):
    if not valid(root,version): raise ValueError('Release not installed: '+version)
    with tempfile.TemporaryDirectory(dir=root) as d:
        link=Path(d)/'current'; link.symlink_to(root/'versions'/version)
        os.replace(link,root/'current')
def cli(args):
    p=argparse.ArgumentParser(); p.add_argument('command',choices=['versions','rollback','upgrade']); p.add_argument('target',nargs='?'); a=p.parse_args(args)
    root=base(); root.mkdir(exist_ok=True)
    if a.command=='upgrade':
        if not a.target: p.error('Provide extracted release directory')
        return subprocess.call(['sh',str(Path(a.target).expanduser().resolve()/'install.sh'),'--no-path'])
    with (root/'install.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        current=(root/'current').resolve().name
        versions=sorted((x.name for x in (root/'versions').glob('*') if valid(root,x.name)),key=lambda x:tuple(map(int,x.split('.'))))
        if a.command=='versions':
            for v in versions: print(v+(' (current)' if v==current else ''))
            print('Running version: '+VERSION); return 0
        target=a.target or next((v for v in reversed(versions) if tuple(map(int,v.split('.')))<tuple(map(int,current.split('.')))),None) if current in versions else a.target
        if not target: raise ValueError('No previous installed release; specify a version')
        select(root,target); print('Selected '+target+' for new processes; running processes unchanged.'); return 0

def install(src,name):
    root=base(); root.mkdir(exist_ok=True); (root/'versions').mkdir(exist_ok=True); (root/'bin').mkdir(exist_ok=True); (root/'engine').mkdir(exist_ok=True)
    with (root/'install.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        dest=root/'versions'/VERSION
        if not dest.exists():
            # Build at final path: venv scripts embed absolute paths. Publish only after success.
            dest.mkdir()
            try:
                for p in src.glob('*.py'):
                    if not p.name.startswith('test_'): shutil.copy2(p,dest/p.name)
                subprocess.check_call([sys.executable,'-m','venv',str(dest/'venv')])
                rc=subprocess.call([str(dest/'venv/bin/python'),'-m','pip','install','prompt_toolkit>=3,<4','rich>=13,<15'])
                if rc: print('Optional UI dependencies unavailable; plain terminal mode.')
                subprocess.check_call([str(dest/'venv/bin/python'),'-c','import forge'],cwd=dest)
                (dest/'READY').touch()
            except BaseException:
                shutil.rmtree(dest); raise
        if not (dest/'READY').is_file(): raise ValueError('Incomplete release directory: '+str(dest))
        cfg=root/'engine/config.json'
        if not cfg.exists():
            with cfg.open('x') as f: f.write((src/'config.json').read_text())
        select(root,VERSION)
        with tempfile.TemporaryDirectory(dir=root/'bin') as d:
            launcher=Path(d)/name
            launcher.write_text('#!/bin/sh\nset -eu\nrelease=$(CDPATH= cd -- "$HOME/.forge/current" && pwd -P)\nexec "$release/venv/bin/python" "$release/forge.py" "$@"\n')
            launcher.chmod(0o755); os.replace(launcher,root/'bin'/name)
        print('Installed FORGE '+VERSION+'; existing processes unchanged.')

if __name__=='__main__': install(Path(__file__).resolve().parent,sys.argv[1])
