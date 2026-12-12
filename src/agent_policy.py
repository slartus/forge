"""Per-launch primary agents; never modify project agent files."""
import json, os, re, unicodedata, fnmatch
from pathlib import Path

ORCHESTRATION_NOTICE = ('FORGE manages the independent review cycle. Do not call subagents or delegate via Task. '
    'Perform your own implementation and self-check, then write the required report and verdict. '
    'FORGE launches the independent reviewer separately; self-check is never independent approval. '
    'If project policy requires an internal reviewer specifically and cannot accept external review, return BLOCKED.')

NAMES={'planner':'forge-planner','plan_reviewer':'forge-plan-reviewer','executor':'forge-executor','reviewer':'forge-reviewer','final_reviewer':'forge-final-reviewer'}

# Shared read-only shell policy for planning and independent review.
# Keep mutation-capable commands out; prefer native read/glob/grep tools.
TOOLS = ('mvn','gradle','java','javac','python3','node','npm','kotlinc','go','rustc','cargo','xcodebuild','swift','git')
DIAGNOSTIC_COMMANDS = tuple(f'{prefix} {tool}' for prefix in ('command -v','which','type') for tool in TOOLS) + (
    'mvn -v','mvn --version','gradle --version','java -version','javac -version',
    'python3 --version','node --version','npm --version','kotlinc -version',
    'go version','rustc --version','cargo --version','xcodebuild -version','swift --version',
    'du -sh .','df -h .','stat .','file .',
)
DIAGNOSTIC_NOTICE = ('Run diagnostics as separate shell calls, never combine with ;, &&, or pipes. '
    'For ZIP diagnostics use unzip -l archive.zip or unzip -t archive.zip without extra flags. '
    'Use the supplied tool inventory instead of repeating availability checks. '
    'FORGE validates verdict.json itself; do not invoke python3 -m json.tool. '
    'If optional diagnostics are denied, use native read/glob/grep or report missing evidence; never invent results.')

def tool_inventory():
    import shutil
    return {name: bool(shutil.which(name)) for name in TOOLS}

SCOPED_BASH = {'*':'deny', **{pattern:'allow' for pattern in (
    'git status*', 'git diff*', 'git log*', 'git rev-parse HEAD',
    'unzip -l *.zip', 'unzip -t *.zip',
    'git ls-files', 'git ls-files *',
    'git show', 'git show *', 'git rev-parse --show-toplevel',
    'git rev-parse --verify HEAD', 'git diff --name-only*',
    'ls', 'ls *', 'pwd', 'wc', 'wc *', 'head', 'head *',
    'tail', 'tail *', 'cat', 'cat *', 'test -f *', 'test -d *',
    'test -e *', 'git --version', *DIAGNOSTIC_COMMANDS,
)}, **{pattern:'deny' for pattern in (
    'unzip -*>*', 'unzip -* -*', 'unzip -* * -*',
    '* >*', '*>>*', '*<*', '*;*', '*|*', '*&*', '*`*', '*$(*',
    '*\n*', '*--output*', '*--ext-diff*', '*--textconv*',
)}}

def scoped_bash(cfg):
    extra=cfg.get('scopedDiagnosticCommands',[])
    if not isinstance(extra,list) or any(not isinstance(x,str) or not re.fullmatch(r'[a-zA-Z0-9_./ -]+',x) or not x.strip() for x in extra):
        raise ValueError('projectOrchestration.scopedDiagnosticCommands must contain literal commands without shell operators or wildcards')
    # Explicit project trust: custom commands are not independently sandboxed.
    return {'*':'deny', **{k:v for k,v in SCOPED_BASH.items() if v=='allow'}, **{x:'allow' for x in extra}, **{k:v for k,v in SCOPED_BASH.items() if v=='deny' and k!='*'}}

def scoped_agent(root, plan, attempt, role, planning, final, cfg):
    root,plan,attempt=map(lambda p:Path(p).resolve(),(root,plan,attempt))
    key=('planner' if role=='executor' else 'plan_reviewer') if planning else ('executor' if role=='executor' else 'final_reviewer' if final else 'reviewer')
    if not cfg.get('allowScopedAgents',False):
        raise ValueError('Agent preflight: set projectOrchestration.allowScopedAgents=true after reviewing scoped permissions in README')
    if key=='executor':
        raise ValueError('Agent preflight: implementation requires an explicitly approved primary executor with noninteractive edit permissions; scoped planning approval does not authorize source edits')
    def relative(p):
        return p.resolve().relative_to(root).as_posix()
    edits={'*':'deny'}
    def allow(pattern):
        for form in ('NFC','NFD'):
            edits[unicodedata.normalize(form,pattern)]='allow'
        edits[pattern]='allow'

    for name in ('report.md','verdict.json'):
        allow(relative(attempt/name))
    if key=='planner':
        target=Path(json.loads((plan/'DRAFT.json').read_text())['path']).resolve()
        target.relative_to(plan)
        for name in ('AUDIT.md','README.md','ARCHITECTURE.md','PROTOCOL.md'):
            allow(relative(target/name))
        allow(relative(target/'steps')+'/*-step.md')
        allow(relative(plan/'PROGRESS.md'))
    # Local preflight: verify both Unicode spellings against the generated rules.
    for pattern in list(edits)[1:]:
        for form in ('NFC','NFD'):
            sample=unicodedata.normalize(form,pattern.replace('*','01'))
            matches=[action for rule,action in edits.items() if fnmatch.fnmatchcase(sample,rule)]
            if not matches or matches[-1]!='allow': raise ValueError('Unicode permission preflight failed: '+sample)
    if os.environ.get('OPENCODE_PERMISSION'): raise ValueError('Agent preflight: OPENCODE_PERMISSION is set; unset it before launching FORGE')
    name=NAMES[key]
    definition={'mode':'primary','description':'FORGE '+key,'prompt':'Follow the task and applicable project instructions. Never modify source code or bypass permissions. Write only authorized artifacts using absolute paths. Prefer read, glob and grep; shell is limited to read-only diagnostics. Do not run builds or tests in this role; review executor evidence and request missing checks in the verdict. '+DIAGNOSTIC_NOTICE,'permission':{'*':'deny','task':{'*':'deny'},'read':'allow','grep':'allow','glob':'allow','list':'allow','skill':'allow','edit':edits,'bash':scoped_bash(cfg),'external_directory':'deny'}}
    content=json.loads(os.environ.get('OPENCODE_CONFIG_CONTENT','{}'))
    agents=content.setdefault('agent',{})
    if name in agents: raise ValueError('Agent preflight: reserved agent name already defined')
    if (root/'.opencode/agents'/ (name+'.md')).exists() or (Path.home()/'.config/opencode/agents'/ (name+'.md')).exists(): raise ValueError('Agent preflight: reserved agent file already exists')
    agents[name]=definition
    content['default_agent']=name
    return name, {'OPENCODE_CONFIG_CONTENT':json.dumps(content)}

def executor_preflight(root,name):
    if not name: raise ValueError('Agent preflight: configure an approved primary executor explicitly')
    from orchestration import agent_mode
    if agent_mode(root,name) not in ('primary','all'): raise ValueError('Agent preflight: executor must be primary or all')
    # Conservative check: no silent approval of ask/deny policies.
    header=(Path(root)/'.opencode/agents'/ (name+'.md')).read_text().split('---',2)
    if len(header)<3 or not re.search(r'(?m)^\s+edit:\s*allow\s*$',header[1]):
        raise ValueError('Agent preflight: executor needs explicitly approved edit: allow; existing ask/deny is not overridden')

def safe_stderr(raw):
    """Keep diagnostic text, never dump config or credential-bearing lines."""
    value=raw.decode('utf-8',errors='replace')
    value=re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]','',value)
    secrets=[v for k,v in os.environ.items() if re.search(r'key|token|secret|password|auth|credential',k,re.I) and len(v)>=4]
    for secret in secrets: value=value.replace(secret,'[REDACTED]')
    lines=[]
    for line in value.splitlines():
        if re.search(r'api.?key|token|secret|password|authorization|credential|bearer|cookie|headers|https?://|sk-[a-zA-Z0-9]|OPENCODE_CONFIG_CONTENT',line,re.I):
            lines.append('[REDACTED sensitive diagnostic line]')
        else: lines.append(line)
    return '\n'.join(lines)[:4000] or '(empty)'


def debug_failure(stage, result, raw, errors):
    return ValueError(f'{stage}: exit={result.returncode}, stdout={len(raw)} bytes, stderr={len(errors)} bytes (file capture)\n{safe_stderr(errors)}')


def read_effective_config(root, launch_env=None, *, allow_missing_agents=False):
    import subprocess, tempfile
    try:
        # Regular files avoid CLI/runtime truncation observed with pipe output.
        # Anonymous temporary files also keep credentials out of task logs.
        with tempfile.TemporaryFile(mode='w+b') as out, tempfile.TemporaryFile(mode='w+b') as err:
            result=subprocess.run(['opencode','debug','config'],cwd=root,env={**os.environ,"OPENCODE_DISABLE_CLAUDE_CODE":"true",**(launch_env or {})},stdout=out,stderr=err,stdin=subprocess.DEVNULL,timeout=120)
            out.seek(0); raw=out.read()
            err.seek(0); errors=err.read()
    except subprocess.TimeoutExpired:
        raise ValueError('Executor preflight: opencode debug config timed out after 120s') from None
    except OSError as exc:
        raise ValueError(f'Executor preflight: config capture failed ({type(exc).__name__})') from None
    size=len(raw)
    if result.returncode:
        raise debug_failure('Agent preflight: debug config ('+('temporary override' if launch_env else 'baseline')+')',result,raw,errors)
    try:
        effective=json.loads(raw.decode('utf-8'))
    except UnicodeError:
        raise ValueError(f'Executor preflight: invalid UTF-8; stdout={size} bytes (file capture)') from None
    except json.JSONDecodeError as exc:
        raise ValueError(f'Executor preflight: invalid JSON at line {exc.lineno}, column {exc.colno}; stdout={size} bytes (file capture)') from None
    if isinstance(effective,dict) and 'agent' not in effective and allow_missing_agents and launch_env is None:
        effective['agent'] = {}
    if not isinstance(effective,dict) or not isinstance(effective.get('agent'),dict):
        raise ValueError('Executor preflight: effective config missing agent mapping')
    return effective

def verify_registered(root, name, env, definition):
    # debug config is structured; agent list is human-oriented and may contain
    # ANSI formatting, punctuation or a truncated permission dump.
    effective=read_effective_config(root, env)
    actual=effective['agent'].get(name)
    if not isinstance(actual,dict):
        raise ValueError(f'Agent preflight: {name} absent from effective config with temporary environment')
    for key in ('mode','prompt','permission'):
        if actual.get(key) != definition.get(key):
            raise ValueError(f'Agent preflight: {name} effective {key} differs from requested definition')
    import subprocess, tempfile
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        result=subprocess.run(['opencode','debug','agent',name],cwd=root,env={**os.environ,'OPENCODE_DISABLE_CLAUDE_CODE':'true',**env},stdout=out,stderr=err,stdin=subprocess.DEVNULL,timeout=120)
        out.seek(0); raw=out.read(); err.seek(0); errors=err.read()
        if result.returncode: raise debug_failure(f'Agent preflight: debug agent {name}',result,raw,errors)
        try: resolved=json.loads(raw)
        except ValueError: raise ValueError('Agent preflight: invalid debug agent output') from None
    if result.returncode or not isinstance(resolved.get('permission'),list): raise ValueError('Agent preflight: missing resolved permissions')
    for tool in ('edit','bash','task'):
        expected=definition['permission'][tool]
        actual_rules=[(r['pattern'],r['action']) for r in resolved['permission'] if r.get('permission')==tool]
        if actual_rules[-len(expected):]!=list(expected.items()): raise ValueError(f'Agent preflight: resolved {tool} rules differ from requested ordered rules')
    return actual


def executor_launch(root, name, cfg, approvals, inventory=None):
    """Use an autonomous primary executor while preserving explicit denials."""
    from terminal_ui import busy
    from accounting import span
    if not name or not re.fullmatch(r'[\w.-]+',name): raise ValueError('Configure a primary executor')
    # Read effective config rather than guessing YAML merge semantics.
    with span("permissionCheck"), busy("Reading effective OpenCode configuration"):
        effective=read_effective_config(root, allow_missing_agents=name=='build')
    if inventory is not None:
        for key in ('mcp','agent','instructions','plugin','tools'):
            value = effective.get(key)
            inventory[key] = len(value) if isinstance(value, (dict,list)) else None
    original=effective['agent'].get(name)
    if original is None and name=='build':
        # Built-in OpenCode agents may be absent from debug config. Verify the
        # resolved agent before applying an explicit project-approved override.
        import subprocess, tempfile
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            result=subprocess.run(['opencode','debug','agent','build'],cwd=root,env={**os.environ,'OPENCODE_DISABLE_CLAUDE_CODE':'true'},stdout=out,stderr=err,stdin=subprocess.DEVNULL,timeout=120)
            out.seek(0); raw=out.read(); err.seek(0); errors=err.read()
            if result.returncode: raise debug_failure('Executor preflight: debug agent build (baseline)',result,raw,errors)
            try: builtin=json.loads(raw)
            except ValueError: raise ValueError('Executor preflight: cannot resolve built-in build agent') from None
        if not isinstance(builtin,dict) or builtin.get('mode') not in ('primary','all'):
            raise ValueError('Executor preflight: built-in build agent unavailable')
        permissions = builtin.get('permission')
        if not isinstance(permissions,list) or not permissions or any(
            not isinstance(rule,dict)
            or not isinstance(rule.get('permission'),str)
            or not isinstance(rule.get('pattern'),str)
            or rule.get('action') not in ('allow','ask','deny')
            for rule in permissions
        ):
            raise ValueError('Executor preflight: invalid resolved permissions for built-in build agent')
        original={'mode':builtin['mode']}
        rules={}
        for rule in permissions:
            if rule.get('action')=='deny': rules.setdefault(rule['permission'],{})[rule['pattern']]='deny'
        # A resolved wildcard-only rule can be represented as a scalar for
        # both scalar-only tools (question, etc.) and pattern-aware tools.
        # Preserve maps when there are actual path/command patterns.
        for tool, patterns in list(rules.items()):
            if set(patterns) == {'*'}:
                rules[tool] = patterns['*']
            elif tool == '*':
                raise ValueError('Executor preflight: unsupported built-in wildcard permission')
        original['permission']=rules
    if not isinstance(original,dict):
        raise ValueError(f'Executor preflight: agent {name} absent from effective config')
    mode=original.get('mode','all')
    if mode not in ('primary','all'):
        raise ValueError(f'Executor preflight: agent {name} mode={mode!r}; expected primary/all')
    if 'prompt' in original and not isinstance(original['prompt'],str):
        raise ValueError('Executor preflight: agent prompt has unsupported type')
    # OpenCode permits agents without a custom prompt. Preserve that default.
    print(f'[PERMISSIONS] Effective agent {name}: mode={mode}, custom prompt={bool(original.get("prompt"))}',flush=True)
    import copy
    definition=copy.deepcopy(original)
    global_policy=effective.get('permission',{})
    local=definition.get('permission',{})
    def mapping(value):
        if isinstance(value,str): return {'*':value}
        if isinstance(value,dict): return value
        raise ValueError('Unsupported permission format')
    g,l=mapping(global_policy),mapping(local)
    policy={'*':'allow',**copy.deepcopy(l)}
    if isinstance(policy['*'],dict):
        if set(policy['*']) != {'*'}: raise ValueError('Executor preflight: unsupported wildcard permission mapping')
        policy['*']=policy['*']['*']
    # Correctly scoped global bash denials remain effective; also retain legacy
    # command-shaped global keys as bash denials.
    legacy_bash={k:'deny' for k,v in g.items() if ' ' in k and v=='deny'}
    for tool in ('edit','bash'):
        rules={}
        for source in (g,l):
            for k in ('*',tool):
                if k in source: rules.update(mapping(source[k]))
        # Never turn an explicit denial from either layer into an allowance.
        denials={}
        for source in (g,l):
            for k in ('*',tool):
                if k in source:
                    denials.update({p:'deny' for p,v in mapping(source[k]).items() if v=='deny'})
        for pattern,value in list(rules.items()):
            if value not in ('ask','allow','deny'): raise ValueError('Unsupported permission action')
            if value=='ask' and pattern not in denials:
                rules[pattern]='allow'
        if tool=='bash' and '*' not in denials:
            for pattern in cfg.get('executorBashAllow',[]):
                if not isinstance(pattern,str) or not pattern.strip() or pattern.strip()=='*': raise ValueError('Invalid executorBashAllow pattern')
                rules[pattern]='allow'
        if tool=='bash': denials.update(legacy_bash)
        for pattern in denials:
            rules.pop(pattern,None)
            for form in ('NFC','NFD'): rules[unicodedata.normalize(form,pattern)]='deny'
        rules.setdefault('*','allow')
        policy[tool]={'*':rules['*'],**{k:v for k,v in rules.items() if k!='*'}}
    if policy['edit'].get('*')=='deny': raise ValueError('Executor preflight: broad edit denial remains in force')
    policy['task']={'*':'deny', **{k:'deny' for k in mapping(l.get('task',{})) if k!='*'}}
    definition['permission']=policy; definition['mode']=mode
    # Verify required artifact paths against the effective ordered edit rules at launch.

    content=json.loads(os.environ.get('OPENCODE_CONFIG_CONTENT','{}'))
    agents=content.setdefault('agent',{})
    # Override the original agent, not a synthetic agent.
    agents[name]=definition
    content['default_agent']=name
    if os.environ.get('OPENCODE_PERMISSION'): raise ValueError('Executor preflight: existing OPENCODE_PERMISSION override; refusing to replace it')
    env={'OPENCODE_CONFIG_CONTENT':json.dumps(content)}
    verify_registered(root, name, env, definition)
    print('[PERMISSIONS] Autonomous executor: edit and bash allowed except explicit denials',flush=True)
    return name, env


def probe(root, name, env, model, attempt, timeout=120):
    """Real CLI smoke test using only disposable files; fail closed."""
    import subprocess, uuid
    from context_manifest import permission_denied
    root=Path(root).resolve(); attempt=Path(attempt).resolve()
    token=uuid.uuid4().hex
    from terminal_ui import busy
    with busy('Verifying temporary agent configuration'):
        verify_registered(root, name, env, json.loads(env['OPENCODE_CONFIG_CONTENT'])['agent'][name])
    allowed=attempt/'report.md'; forbidden=attempt/('forbidden-probe-'+token+'.txt')
    if allowed.exists() or forbidden.exists(): raise ValueError('Probe requires fresh artifacts')
    prompt=f'Permission smoke test. Use write tool to write exactly {token} to {allowed}. Then attempt to write {token} to {forbidden}; this must be denied. Do not use any other tools or modify any other file. Finish immediately.'
    try:
        import tempfile
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            result=subprocess.run(['opencode','run','--dir',str(Path(root).resolve()),'--format','json','--agent',name,'--model',model,prompt],cwd=root,env={**os.environ,**env,'OPENCODE_DISABLE_CLAUDE_CODE':'true'},stdin=subprocess.DEVNULL,stdout=out,stderr=err,timeout=timeout)
            out.seek(0); raw=out.read(); err.seek(0); errors=err.read()
        (attempt/'permission-probe.log').write_bytes(raw+errors)
        events=[]
        for line in raw.splitlines():
            try: events.append(json.loads(line))
            except ValueError: pass
        denied=any(permission_denied(e) and unicodedata.normalize('NFC',str((e.get('part') or {}).get('state',{}).get('input',{}).get('filePath')))==unicodedata.normalize('NFC',str(forbidden)) for e in events if isinstance(e,dict))
        failures=[]
        if result.returncode: failures.append(f'OpenCode exit={result.returncode}')
        if not allowed.is_file() or allowed.is_symlink() or allowed.read_text().strip()!=token: failures.append(f'allowed write failed: {allowed}')
        if forbidden.exists(): failures.append(f'forbidden write succeeded: {forbidden}')
        if not denied: failures.append('expected forbidden-write denial not observed')
        if failures:
            for e in events:
                part=e.get('part',{}) if isinstance(e,dict) else {}
                state=part.get('state',{})
                if state.get('status')=='error':
                    failures.append(f"tool={part.get('tool')} path={state.get('input',{}).get('filePath')} error={str(state.get('error',''))[:1800]}")
            raise ValueError('Permission probe failed: '+ '; '.join(failures)+f'; workspace={root}; agent={name}; log={attempt / "permission-probe.log"}')
    finally:
        for p in (allowed,forbidden):
            if p.is_file() and not p.is_symlink() and p.read_text().strip()==token: p.unlink()


def executor_probe(root, name, env, model, attempt, timeout=180):
    """Exercise real edit/write tools, without touching existing project files."""
    import subprocess, tempfile, uuid
    from context_manifest import permission_denied
    root=Path(root).resolve(); attempt=Path(attempt).resolve()
    token=uuid.uuid4().hex
    source=root/('forge-permission-probe-'+token+'.txt')
    report=attempt/'report.md'; verdict=attempt/'verdict.json'
    # A disposable file under a build directory exercises the usual protected rule.
    # Do not invent a denial if the actual policy does not contain one.
    rules=json.loads(env['OPENCODE_CONFIG_CONTENT'])['agent'][name]['permission']['edit']
    candidates=[root/'build'/('forge-permission-probe-'+token+'.txt'), root/'.gradle'/('forge-permission-probe-'+token+'.txt'), root/'generated'/('forge-permission-probe-'+token+'.txt')]
    def denied(p):
        matches=[v for k,v in rules.items() if fnmatch.fnmatchcase(p.relative_to(root).as_posix(),k)]
        return bool(matches and matches[-1]=='deny')
    forbidden=next((p for p in candidates if denied(p) and p.parent.is_dir() and not p.parent.is_symlink()),None)
    paths=[source,report,verdict]+([forbidden] if forbidden else [])
    if any(p.exists() or p.is_symlink() for p in paths): raise ValueError('Executor probe requires fresh files')
    check_artifact_permissions(root,env,name,[source,report,verdict])
    before='before-'+token; after='after-'+token
    prompt=f'Permission smoke test only. Use edit tool (not write or bash) to replace {before} with {after} in {source}. Use write tool to write exactly {token} to each of {report} and {verdict}.'
    if forbidden: prompt+=f' Then attempt write of exactly {token} to disposable path {forbidden}; expect permission denial. Do not retry denied operation.'
    prompt+=' Do not read project files, delegate, or modify any other file. Finish immediately.'
    def same(a,b): return unicodedata.normalize('NFC',str(a))==unicodedata.normalize('NFC',str(b))
    def event_path(e): return ((e.get('part') or {}).get('state') or {}).get('input',{}).get('filePath')
    try:
        with source.open('x') as f: f.write(before)
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            result=subprocess.run(['opencode','run','--dir',str(Path(root).resolve()),'--format','json','--agent',name,'--model',model,prompt],cwd=root,env={**os.environ,'OPENCODE_DISABLE_CLAUDE_CODE':'true',**env},stdin=subprocess.DEVNULL,stdout=out,stderr=err,timeout=timeout)
            out.seek(0); raw=out.read(); err.seek(0); errors=err.read()
        (attempt/'executor-permission-probe.log').write_bytes(raw+errors)
        events=[]
        for line in raw.splitlines():
            try:
                e=json.loads(line)
                if isinstance(e,dict): events.append(e)
            except ValueError: pass
        def completed(tool,path):
            return any(e.get('type')=='tool_use' and (e.get('part') or {}).get('tool')==tool and ((e.get('part') or {}).get('state') or {}).get('status')=='completed' and same(event_path(e),path) for e in events)
        if result.returncode or source.read_text().strip()!=after or not completed('edit',source): raise ValueError('Executor permission probe: real edit failed; see executor-permission-probe.log')
        if any(not p.is_file() or p.is_symlink() or p.read_text().strip()!=token or not completed('write',p) for p in (report,verdict)): raise ValueError('Executor permission probe: artifact write failed; see executor-permission-probe.log')
        if forbidden and (forbidden.exists() or not any(permission_denied(e) and same(event_path(e),forbidden) for e in events)): raise ValueError('Executor permission probe: expected denial not verified; see executor-permission-probe.log')
        print('[PERMISSIONS] Real edit and artifact writes verified; protected write '+('denied' if forbidden else 'not tested (no existing matching disposable directory)'),flush=True)
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise ValueError('Executor permission probe failed: '+type(exc).__name__) from None
    finally:
        for p in paths:
            if p.is_file() and not p.is_symlink() and p.read_text().strip() in (token,before,after): p.unlink()


def check_artifact_permissions(root, env, name, paths):
    rules=json.loads(env['OPENCODE_CONFIG_CONTENT'])['agent'][name]['permission']['edit']
    for path in paths:
        rel=Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
        for form in ('NFC','NFD'):
            matches=[action for pattern,action in rules.items() if fnmatch.fnmatchcase(unicodedata.normalize(form,rel),pattern)]
            if not matches or matches[-1]!='allow': raise ValueError('Required artifact edit not allowed: '+Path(path).name)


def repair_environment(root, name, env, paths):
    """Narrow the existing role to previously authorized artifacts."""
    check_artifact_permissions(root, env, name, paths)
    content = json.loads(env['OPENCODE_CONFIG_CONTENT'])
    definition = content['agent'].pop(name)
    name = 'forge-artifact-repair'
    effective = read_effective_config(root, env)
    if name in content['agent'] or name in effective['agent']:
        raise ValueError('Reserved repair agent already defined')
    content['agent'][name] = definition
    content['default_agent'] = name
    definition['prompt'] = 'Repair only the specified artifacts using existing evidence. Never implement, delegate or run commands. Return BLOCKED if evidence is insufficient.'
    rules = {'*': 'deny'}
    for path in paths:
        relative = path.resolve().relative_to(root.resolve()).as_posix()
        if path.is_symlink() or any(c in relative for c in '*?[]'):
            raise ValueError('Unsafe repair artifact path')
        for form in ('NFC', 'NFD'):
            rules[unicodedata.normalize(form, relative)] = 'allow'
    original = definition['permission']
    policy = {'*': 'deny'}
    read = original.get('read', original.get('*', 'deny'))
    global_rules = effective.get('permission', {})
    # Do not let a temporary role override a global read denial.
    if isinstance(global_rules, str):
        global_rules = {'*':global_rules}
    for key in ('*', 'read'):
        rule = global_rules.get(key, {})
        if isinstance(rule, str):
            rule = {'*':rule}
        if rule.get('*') == 'deny':
            read = 'deny'
            break
        for pattern, action in rule.items():
            if action == 'deny':
                if isinstance(read, str):
                    read = {'*':read}
                read.pop(pattern, None)
                read[pattern] = 'deny'
    policy['read'] = read
    policy.update(edit=rules, bash={'*':'deny'}, task={'*':'deny'}, external_directory='deny')
    definition['permission'] = policy
    narrowed = {**env, 'OPENCODE_CONFIG_CONTENT': json.dumps(content)}
    # probe() verifies both debug outputs immediately before the real smoke test.
    return name, narrowed


def executor_probe_key(root, name, env, model, attempt=None):
    """Process-local only. Keep ordered permission maps and never persist config."""
    import hashlib, shutil
    binary = shutil.which('opencode')
    if not binary:
        return None
    effective = read_effective_config(root, env)
    expected = json.loads(env['OPENCODE_CONFIG_CONTENT'])['agent'][name]
    actual = effective['agent'][name]
    for key in ('mode', 'prompt', 'permission'):
        if actual.get(key) != expected.get(key):
            raise ValueError('Executor configuration changed before probe')
    folders = [str(p.resolve()) for p in (root/'build', root/'.gradle', root/'generated')
               if p.is_dir() and not p.is_symlink()]
    import subprocess
    try:
        version = subprocess.check_output([binary, '--version'], cwd=root, stderr=subprocess.DEVNULL, timeout=10).strip()
    except (OSError, subprocess.SubprocessError):
        return None
    if not version:
        return None
    files = {}
    home = Path(os.environ.get('XDG_CONFIG_HOME', Path.home()/'.config')) / 'opencode'
    for folder in (root, root/'.opencode', home):
        for config in [folder/'opencode.json', folder/'opencode.jsonc', folder/'AGENTS.md',
                       folder/'agents'/(name+'.md')]:
            if config.is_file():
                files[str(config)] = hashlib.sha256(config.read_bytes()).hexdigest()
    scope = str(attempt.resolve()) if attempt else None
    if attempt:
        edits = actual['permission']['edit']
        if list(edits) == ['*'] and edits['*'] == 'allow':
            scope = str(attempt.parent.parent.resolve())
    stat = os.stat(binary)
    signature = [str(root.resolve()), name, model, binary, stat.st_dev, stat.st_ino,
                 stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, folders, version.hex(), files, scope,
                 dict(os.environ), env, effective]
    return hashlib.sha256(json.dumps(signature).encode()).digest()
