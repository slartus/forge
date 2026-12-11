"""Idempotent shell PATH setup, also usable independently of installation."""
import os, subprocess, shutil, sys
from pathlib import Path
LINE='export PATH="$HOME/.forge/bin:$PATH"'
BLOCK='\n# FORGE executable path\ncase ":$PATH:" in\n  *":$HOME/.forge/bin:"*) ;;\n  *) '+LINE+' ;;\nesac\n'
def profiles(home, shell, zdot=None):
    if shell=='zsh':
        root=Path(zdot or home); return [root/'.zshrc',root/'.zprofile']
    if shell=='bash':
        login=next((home/n for n in ('.bash_profile','.bash_login','.profile') if (home/n).exists()),home/'.bash_profile')
        return [home/'.bashrc',login]
    return []
def configure(home, shell, zdot=None):
    for p in profiles(home,shell,zdot):
        old=p.read_text() if p.exists() else ''
        if LINE in [s.strip() for s in old.splitlines()] or '# FORGE executable path' in old:
            print(f'PATH already configured: {p}'); continue
        p.parent.mkdir(parents=True,exist_ok=True)
        with p.open('a') as f: f.write(BLOCK)
        print(f'PATH configured: {p}')
def check(shell,name):
    exe=shutil.which(shell)
    if not exe: return
    for flag,label in [('-ic','interactive'),('-lc','login')]:
        try:
            r=subprocess.run([exe,flag,'command -v "$1"','forge-check',name],capture_output=True,text=True,timeout=15)
            expected=str(Path.home()/'.forge/bin'/name)
            ok=r.returncode==0 and expected in r.stdout.splitlines()
            print(f'{label} shell: '+('OK' if ok else 'WARNING: command not resolved to installed launcher'))
            if r.stderr.strip(): print(f'{label} shell startup messages: {r.stderr.strip()[:500]}')
        except (OSError,subprocess.TimeoutExpired) as e: print(f'{label} shell check unavailable: {e}')
if __name__=='__main__':
    shell=Path(os.environ.get('SHELL','')).name
    if shell not in ('zsh','bash'): print('Unsupported shell; add manually: '+LINE)
    else:
        configure(Path.home(),shell,os.environ.get('ZDOTDIR')); check(shell,sys.argv[1])
