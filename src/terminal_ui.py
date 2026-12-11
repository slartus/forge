"""TTY-only presentation; never changes persisted logs or engine state."""
import builtins, os, re, sys, shutil, time, threading, unicodedata
_LOCK=threading.RLock()
_ACTIVE=None

def dynamic(stream=None):
    stream = sys.stdout if stream is None else stream
    return stream.isatty() and os.environ.get("TERM") != "dumb" and "NO_COLOR" not in os.environ and os.environ.get("FORGE_QUIET") != "1" and os.environ.get("FORGE_VERBOSE") != "1"

def enabled(stream=None):
    stream = sys.stdout if stream is None else stream
    return stream.isatty() and 'NO_COLOR' not in os.environ and os.environ.get('TERM') != 'dumb'

def style(message):
    s=message.strip(); u=s.upper()
    if re.search(r'\b(BLOCKED|FAILURE|FAILED|ERROR|CHANGES REQUESTED)\b',u): return '31'
    if re.search(r'\b(ACCEPTED|APPROVED|PASSED|COMPLETED)\b',u) and not s.startswith(('read ','grep ','bash ')): return '32'
    if 'REVIEWER' in u: return '35'
    if 'PLANNER' in u: return '36;1'
    if 'EXECUTOR' in u: return '34;1'
    if re.search(r'RESTRICTED|RETRY|WAITING|CONTEXT|RECOVERY|QUOTA|SAFE PAUSE',u): return '33'
    if s.startswith(('[RULES]','[AGENT]','[WORKSPACE]','[PLAN]')): return '36'
    if s.startswith(('write ','edit ','apply_patch ')): return '33'
    if s.startswith(('read ','grep ','glob ','bash ','shell ','Process running','Agent response')): return '90'
    return ''

def _emit(*args, **kwargs):
    stream=kwargs.get('file') or sys.stdout
    if not enabled(stream) or kwargs.get('end','\n')!='\n': return builtins.print(*args,**kwargs)
    sep=kwargs.get('sep') or ' '; message=sep.join(map(str,args))
    # Do not color machine-readable JSON or interpret markup.
    if message.lstrip().startswith(('{','[')) and message.lstrip()[:2] in ('{"','[{'): return builtins.print(*args,**kwargs)
    color=style(message)
    if color: return builtins.print('\x1b['+color+'m'+message+'\x1b[0m',**kwargs)
    return builtins.print(*args,**kwargs)

def emit(*args, **kwargs):
    with _LOCK:
        live=_ACTIVE
        stream=kwargs.get('file') or sys.stdout
        restore=live is not None and live.stream is stream and live.visible
        if restore: live._erase()
        try: return _emit(*args, **kwargs)
        finally:
            if restore and kwargs.get('end','\n')=='\n': live._draw()

def fit(message,width):
    result=[]; used=0
    for ch in message:
        if unicodedata.category(ch).startswith('C'): continue
        size=0 if unicodedata.combining(ch) else 2 if unicodedata.east_asian_width(ch) in ('W','F') else 1
        if used+size>width: break
        result.append(ch); used+=size
    return ''.join(result)

class Live:
    def __init__(self):
        self.visible=False; self.frame=0; self.stream=sys.stdout; self.message=''
    def _erase(self):
        if self.visible:
            self.stream.write('\r\x1b[2K'); self.stream.flush(); self.visible=False
    def _draw(self):
        width=shutil.get_terminal_size((80,24)).columns
        self.stream.write('\r\x1b[36m'+fit(self.message,max(1,width-2))+'\x1b[0m'); self.stream.flush(); self.visible=True
    def clear(self):
        global _ACTIVE
        with _LOCK:
            self._erase()
            if _ACTIVE is self: _ACTIVE=None
    def update(self, message):
        global _ACTIVE
        if not dynamic(self.stream): return
        with _LOCK:
            if _ACTIVE is not None and _ACTIVE is not self: _ACTIVE._erase()
            self._erase(); _ACTIVE=self
            spinner='|/-\\'[self.frame % 4]; self.frame+=1
            self.message=spinner+' '+message
            self._draw()


def wait(seconds, label):
    from accounting import span
    kind = "quota" if "quota" in label.lower() else "safePause" if "safe pause" in label.lower() else "retry" if "retry" in label.lower() else "spacing"
    with span(kind): return _wait(seconds,label)

def _wait(seconds, label):
    deadline=time.monotonic()+max(0,seconds)
    live=Live()
    if not dynamic() and seconds>0:
        emit(f'{label}: {seconds:.0f}s (no input required)',flush=True)
    try:
        while True:
            remaining=deadline-time.monotonic()
            if remaining<=0: break
            live.update(f'{label} | {duration(remaining)} remaining | Ctrl+C to stop')
            time.sleep(min(0.2 if dynamic() else 1,remaining))
    finally: live.clear()


from contextlib import contextmanager
import threading

@contextmanager
def busy(label):
    """Animate a silent synchronous operation; never overlap prompts or logs."""
    started=time.monotonic()
    live=Live()
    stop=threading.Event()
    animate=dynamic()
    if animate:
        live.update(f'{label} | 0s | Ctrl+C to stop')
    else:
        emit(f'{label} (no input required)',flush=True)
    def tick():
        while not stop.wait(.2):
            elapsed=time.monotonic()-started
            if animate:
                live.update(f'{label} | {duration(elapsed)} | Ctrl+C to stop')
            elif int(elapsed)%30==0 and elapsed>=30:
                emit(f'{label} | {duration(elapsed)}',flush=True)
                if stop.wait(1): break
    worker=threading.Thread(target=tick,daemon=True)
    worker.start()
    try:
        yield
    finally:
        stop.set()
        worker.join()
        live.clear()


def duration(seconds):
    n=max(0,int(seconds)); d,n=divmod(n,86400); h,n=divmod(n,3600); m,s=divmod(n,60)
    if d: return f'{d}d {h:02}h {m:02}m {s:02}s'
    if h: return f'{h}h {m:02}m {s:02}s'
    if m: return f'{m}m {s:02}s'
    return f'{s}s'
