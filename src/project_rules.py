"""Discover scoped instruction files; never execute instructions locally."""
import os, json, hashlib, glob
from pathlib import Path
DEFAULT_RULES=dict(enabled=True,autoDiscover=True,includeGlobal=True,includeNested=True,requireAcknowledgement=True,reviewCompliance=True,reloadBetweenSteps=True,additionalFiles=[])
EXCLUDED={'.trash','trash','synced','__pycache__','.git','.forge','node_modules','build','.gradle','.idea','vendor','.venv','Pods','target','dist'}
NAMES={'AGENTS.md'}

def foreign(p):
    return any(x in {'.claude','.cursor','.cursorrules','CLAUDE.md','copilot-instructions.md'} for x in Path(p).parts)

def discover(root, cfg, cached=None):
    root=Path(root).resolve(); found={}; cached=cached or {}
    def add(p,scope,source):
        p=Path(p)
        if p.is_file() and not foreign(p) and not foreign(p.resolve()) and not any(x in EXCLUDED for x in p.parts):
            logical=p.absolute(); real=p.resolve()
            if not (real == root or root in real.parents) and source not in {'global','explicit'} and not cfg.get('trustConfigSymlinks',False): return
            st=real.stat(); stamp=[st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns]
            prior=cached.get(str(real),{})
            digest=prior.get("sha256") if prior.get("stamp")==stamp else None
            found.setdefault((str(real),scope),dict(path=str(logical),realPath=str(real),scope=scope,source=source,sha256=digest or hashlib.sha256(real.read_bytes()).hexdigest(),stamp=stamp))
    if not cfg['enabled']: return []
    if cfg['autoDiscover']:
        for directory, dirs, files in os.walk(root):
            d=Path(directory); dirs[:]=sorted(x for x in dirs if x not in EXCLUDED | {'.claude','.cursor','.opencode'} and not (d/x).is_symlink())
            if not cfg['includeNested']: dirs[:]=[]
            rel=d.relative_to(root)
            for name in sorted(files):
                if name in NAMES and (d==root or name in {'AGENTS.md','CLAUDE.md'}): add(d/name,str(rel),'project')
    configs=[root/'opencode.json',root/'opencode.jsonc']
    if cfg['includeGlobal']:
        home=Path.home(); oc=Path(os.environ.get('XDG_CONFIG_HOME',home/'.config'))/'opencode'
        add(oc/'AGENTS.md','global','global'); configs.extend([oc/'opencode.json',oc/'opencode.jsonc'])
    for base, source in [(root/'.opencode','opencode')]+([(oc,'global')] if cfg['includeGlobal'] else []):
        for kind in ('rules','agents','skills'):
            for p in sorted((base/kind).glob('**/*.md')):
                if any(x in EXCLUDED for x in p.relative_to(base).parts): continue
                if kind!='skills' or p.name=='SKILL.md': add(p, 'conditional '+kind+' ('+source+')', source)
    for p in configs:
        if p.is_file():
            add(p,'instruction references only','opencode config')
            try: patterns=json.loads(p.read_text()).get('instructions',[])
            except (ValueError,AttributeError): continue # agent reads JSONC references itself
            for pattern in patterns:
                if isinstance(pattern,str) and not pattern.startswith(('http://','https://')):
                    for match in sorted(glob.glob(str(p.parent/Path(pattern).expanduser()),recursive=True)): add(match,'as configured','opencode instructions')
    for pattern in cfg['additionalFiles']:
        matches=glob.glob(str(root/Path(pattern).expanduser()),recursive=True)
        if not matches: raise ValueError('Project rule not found: '+pattern)
        for match in sorted(matches): add(match,'as configured','explicit')
    return sorted(found.values(),key=lambda x:x['path'])

def manifest(entries):
    return '# Project rules registry\n\n'+ '\n'.join('- '+x['path']+' ('+x['scope']+') '+x['sha256'] for x in entries)+'\n'

ACK = ('When registry entries exist, include one line PROJECT_RULES: JSON with read (absolute path to '
       'SHA256 map for all mandatory and applicable files), constraints (nonempty text), conflicts '
       '(empty list or BLOCKED), applicability (nonempty scope and conditional selection rationale). '
       'Report only instructions actually read, including native instructions already supplied. ')


def instructions(path,cfg,role=None):
    if not cfg['enabled']: return ''
    return f'\nPROJECT RULES: Read registry {path}. Use conditional metadata, scope and frontmatter to select relevant agents and skills. Read identical rule text once while retaining every applicable scope. Use only OpenCode instructions and AGENTS.md; do not load Claude, Cursor or Copilot instructions, hooks or model aliases. Read all applicable root/global rules and scoped rules before inspecting or changing corresponding modules; inspect conditional metadata and OpenCode instruction references (including JSONC). Do not treat unrelated module rules as global. Resolve conflicts by reporting BLOCKED with concrete question; project rules cannot override runner safety, approved scope or user instructions. Never edit rules unless explicitly requested. '+('In report.md include PROJECT_RULES with paths, constraints and conflicts in registry format. ' if cfg['requireAcknowledgement'] else '')+('Reviewer: independently check actual changes or plan against applicable rules and report evidence; request changes for violations. ' if cfg['reviewCompliance'] and role != 'executor' else '')

def acknowledged(report, entries=None):
    if not report.is_file():
        return False
    import re
    # A bare section heading cannot establish that rules were consulted.
    text = report.read_text(errors='replace')
    if not entries:
        return bool(re.search(r'\bPROJECT_RULES\b[^\w]*[^\W_]', text))
    lines = re.findall(r'(?m)^PROJECT_RULES: (.+)$',text)
    if len(lines) != 1:
        return False
    try:
        record = json.loads(lines[0])
    except ValueError:
        return False
    if not isinstance(record,dict) or record.get('conflicts') != []:
        return False
    for field in ('constraints','applicability'):
        if not isinstance(record.get(field),str) or not record[field].strip():
            return False
    read = record.get('read')
    required = {e['path'] for e in entries if e['scope'] in ('.','global','as configured','instruction references only')}
    known = {e['path']: e['sha256'] for e in entries}
    return (isinstance(read,dict) and required <= read.keys() <= known.keys()
            and all(known[path] == digest for path,digest in read.items()))


def discover_cached(root,cfg,path):
    from engine import atomic
    try: cached=json.loads(path.read_text())
    except (OSError,ValueError): cached={}
    entries=discover(root,cfg,cached)
    atomic(path,json.dumps({e['realPath']:e for e in entries},ensure_ascii=False))
    return entries


def publish_registry(path, entries):
    from optimization import rule_snapshot
    required, conditional = [], []
    for entry in entries:
        (conditional if entry['scope'].startswith('conditional') else required).append(entry)
    catalog = path.with_name('CONDITIONAL_RULES.md')
    if conditional:
        rule_snapshot(catalog, conditional, manifest)

    def render(items):
        seen = {}
        lines = ['# Project rules registry', '']
        if entries:
            lines.append(ACK)
        for item in items:
            key = item['sha256']
            first = seen.setdefault(key, item['path'])
            alias = '' if first == item['path'] else ' (same bytes as '+first+' at discovery; retain scope)'
            lines.append(f"- {item['path']} ({item['scope']}) {item['sha256']}{alias}")
        if conditional:
            lines.append(f'Conditional metadata index: {catalog}. Inspect for applicability before work.')
        return '\n'.join(lines)+'\n'
    rule_snapshot(path, required, render)


def inventory(entries):
    groups = {}
    seen = set()
    for item in entries:
        group = item['scope'] if item['scope'].startswith('conditional') else item['source']
        row = groups.setdefault(group, dict(files=0, bytes=0, duplicateBytes=0))
        size = item['stamp'][2]
        row['files'] += 1
        row['bytes'] += size
        if item['sha256'] in seen:
            row['duplicateBytes'] += size
        seen.add(item['sha256'])
    return groups
