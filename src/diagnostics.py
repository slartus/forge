from version_manager import global_config
import os, shutil, sys
from pathlib import Path
from terminal_ui import emit as print

def doctor():
    print('FORGE environment'); print('Shell: '+os.environ.get('SHELL','unknown')); print('Python: '+sys.executable)
    for name in ('forge','opencode','git'):
        print(name+': '+(shutil.which(name) or 'NOT FOUND'))
    path=str(Path.home()/'.forge/bin'); print('FORGE bin in PATH: '+str(path in os.environ.get('PATH','').split(os.pathsep)))
    print('Config: '+str(global_config()))
    return 0 if shutil.which('opencode') else 1
