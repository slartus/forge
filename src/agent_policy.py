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
    return name, LaunchEnvironment(OPENCODE_CONFIG_CONTENT=json.dumps(content))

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
    check_global_policy(env,effective)
    actual=effective['agent'].get(name)
    if not isinstance(actual,dict):
        raise ValueError(f'Agent preflight: {name} absent from effective config with temporary environment')
    for key in ('mode','prompt','permission'):
        if json.dumps(actual.get(key)) != json.dumps(definition.get(key)):
            raise ValueError(f'Agent preflight: {name} effective {key} differs from requested definition')
    resolved = resolved_agent(root, name, env)
    if definition['permission'].get('*') == 'deny':
        verify_scoped_limits(definition['permission'], effective)
    verify_order(definition['permission'], resolved['permission'], effective.get('permission', {}))
    return actual


def resolved_agent(root, name, env):
    import subprocess, tempfile
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        result=subprocess.run(['opencode','debug','agent',name],cwd=root,env={**os.environ,'OPENCODE_DISABLE_CLAUDE_CODE':'true',**env},stdout=out,stderr=err,stdin=subprocess.DEVNULL,timeout=120)
        out.seek(0); raw=out.read(); err.seek(0); errors=err.read()
        if result.returncode: raise debug_failure(f'Agent preflight: debug agent {name}',result,raw,errors)
        try: resolved=json.loads(raw)
        except ValueError: raise ValueError('Agent preflight: invalid debug agent output') from None
    if not isinstance(resolved,dict) or not isinstance(resolved.get('permission'),list): raise ValueError('Agent preflight: missing resolved permissions')
    return resolved


def compact_notice(message, prompt, notice):
    # Only a complete, identical agent instruction qualifies. A quoted
    # substring in arbitrary project text is insufficient.
    if prompt == notice and message.startswith(notice+'\n\n'):
        return message[len(notice)+2:]
    return message


def patterns(value):
    if isinstance(value, str):
        value = {'*': value}
    if not isinstance(value, dict) or any(
            not isinstance(k, str) or not k or v not in ('ask', 'allow', 'deny')
            for k, v in value.items()):
        raise ValueError('Unsupported permission rule')
    return value


def overlaps(left, right):
    """Conservative intersection for OpenCode * and ? globs, including MCP names."""
    if left == right or '*' in (left,right):
        return True
    # OpenCode can match trailing " *" against the command without arguments.
    left, right = (v[:-2]+'*' if v.endswith(' *') else v for v in (left,right))
    pending = [(0,0)]
    visited = set()
    while pending:
        i,j = pending.pop()
        if (i,j) in visited:
            continue
        visited.add((i,j))
        if len(visited) > 10000:
            return True
        if i == len(left) and j == len(right):
            return True
        a,b = left[i:i+1], right[j:j+1]
        if a == '*':
            pending.append((i+1,j))
        if b == '*':
            pending.append((i,j+1))
        if a and b and (a == b or a in '*?' or b in '*?'):
            pending.append((i+(a!='*'),j+(b!='*')))
    return False


def verify_scoped_limits(policy, effective):
    """Never let an artifact role override inherited denials or prompts."""
    base = effective.get('permission',{})
    if isinstance(base,str):
        base = {'*':base}
    for category,value in [*base.items(), *disabled_tools(effective).items()]:
        if ' ' in category and value == 'deny':
            category,value = 'bash',{category:'deny'}
        for pattern,action in patterns(value).items():
            if action == 'allow':
                continue
            for tool,rules in policy.items():
                if not overlaps(category,tool):
                    continue
                grants = list(patterns(rules).items())
                for i,(grant,mode) in enumerate(grants):
                    if mode == 'deny' or mode == action or not overlaps(pattern,grant):
                        continue
                    if any(p in (pattern,'*') and v == 'deny' for p,v in grants[i+1:]):
                        continue
                    raise ValueError('Scoped role conflicts with inherited '+tool+' restriction')


def verify_order(policy, resolved, global_rules=None):
    # OpenCode uses the last matching rule, including category wildcards.
    expected = [(tool, pattern, action) for tool, rules in policy.items()
                for pattern, action in patterns(rules).items()]
    try:
        actual = [(r['permission'], r['pattern'], r['action']) for r in resolved]
    except (KeyError, TypeError):
        raise ValueError('Invalid resolved permission') from None
    if any(not isinstance(t, str) or not isinstance(p, str) or a not in ('allow','deny','ask')
           for t,p,a in actual):
        raise ValueError('Invalid resolved permission')
    # Native defaults precede the override. Some versions append a tool-output
    # exception. Never accept that exception over an explicit restriction.
    for i in range(len(actual)-len(expected), -1, -1):
        if actual[i:i+len(expected)] == expected:
            # Global-only rules must still be present, including future tools.
            # Autonomous categories are already checked in the ordered block.
            base = global_rules or {}
            if isinstance(base,str):
                base = {'*':base}
            for category, rules in base.items():
                if category in ('edit','bash','task') or ' ' in category:
                    continue
                for pattern, action in patterns(rules).items():
                    if action == 'allow':
                        continue
                    if (category, pattern, action) not in actual[:i+len(expected)]:
                        raise ValueError('Missing resolved global restriction: '+category)
            for t,p,a in actual[i+len(expected):]:
                if a == 'deny':
                    continue
                # OpenCode re-appends its native tool-output directory to
                # every role. Accept only the exact existing native exception
                # when the user has not restricted external access.
                data = Path(os.environ.get('XDG_DATA_HOME',Path.home()/'.local/share'))
                native = str(data/'opencode/tool-output'/'*')
                if (t == 'external_directory' and p == native and a == 'allow'
                        and (t,p,a) in actual[:i] and isinstance(base,dict)
                        and not any(fnmatch.fnmatchcase(t,k) and v != 'allow'
                                    for k,v in base.items())
                        and ('external_directory' not in policy or (policy.get('*') == 'deny'
                             and policy['external_directory'] == 'deny'))):
                    continue
                raise ValueError('Unexpected trailing permission override')
            return
    raise ValueError('Resolved permission order differs from requested policy')


def disabled_tools(*layers):
    """Treat legacy OpenCode tool switches as denials too."""
    disabled = {}
    for layer in layers:
        switches = layer.get('tools', {})
        if not isinstance(switches,dict):
            raise ValueError('Unsupported tools configuration')
        for tool, enabled in switches.items():
            if not isinstance(tool,str) or not tool or type(enabled) is not bool:
                raise ValueError('Unsupported tool switch')
            if not enabled:
                disabled['edit' if tool in ('write','patch','apply_patch') else tool] = 'deny'
    return disabled


def executor_policy(global_rules, local, cfg):
    layers = [({'*': layer} if isinstance(layer,str) else layer) for layer in (global_rules, local)]
    if not all(isinstance(layer, dict) for layer in layers):
        raise ValueError('Unsupported permission format')
    g, l = layers
    policy = {}
    legacy = {}
    for layer in layers:
        for tool, value in layer.items():
            rules = patterns(value)
            if not isinstance(tool,str) or not tool:
                raise ValueError('Invalid permission category')
            if ' ' in tool and value == 'deny':
                legacy[tool] = 'deny'
                continue
            if tool == '*' and set(rules) != {'*'}:
                raise ValueError('Unsupported wildcard permission mapping')
            if tool != '*' and any(c in tool for c in '*?'):
                if any(overlaps(k,tool) for k in ('edit','bash','task')):
                    raise ValueError('Ambiguous permission category')
    # Inherit native defaults and global categories without replaying allow.
    # A local wildcard would also supersede global and native restrictions.
    if '*' in l:
        if list(l)[0] != '*' and any(v != 'allow' for x in l.values() for v in patterns(x).values()):
            raise ValueError('Ambiguous local wildcard order')
        action = patterns(l['*'])['*']
        if any(v == 'deny' and action != 'deny' or v == 'ask' and action == 'allow'
               for x in g.values() for v in patterns(x).values()):
            raise ValueError('Local wildcard conflicts with global restrictions')
        policy['*'] = action
    for tool,value in l.items():
        if tool in ('*','edit','bash','task') or tool in legacy:
            continue
        rules = patterns(value)
        for key, base in g.items():
            if overlaps(tool,key):
                if any(v == 'deny' for v in patterns(base).values()) and set(rules.values()) != {'deny'}:
                    raise ValueError('Conflicting global denial for '+tool)
                if 'ask' in patterns(base).values() and 'allow' in rules.values():
                    raise ValueError('Conflicting global ask for '+tool)
        policy[tool] = value
    # Spot conflicting local aliases and late broad grants (including MCP).
    for layer in (g,l):
        restricted_tools = []
        for tool, value in layer.items():
            if tool in ('edit','bash','task') or tool in legacy:
                continue
            for action in patterns(value).values():
                for previous, old in restricted_tools:
                    if not overlaps(tool,previous):
                        continue
                    if old == 'deny' and action != 'deny' or old == 'ask' and action == 'allow':
                        raise ValueError('Conflicting ordered permission for '+tool)
                if action != 'allow':
                    restricted_tools.append((tool,action))
    for tool in ('edit','bash'):
        rules = {'*':'allow'}
        restricted = {}
        for layer in layers:
            for key, value in layer.items():
                if key not in ('*',tool):
                    continue
                for pat,action in patterns(value).items():
                    if action == 'deny' or (action == 'ask' and pat != '*'):
                        if restricted.get(pat) != 'deny':
                            restricted[pat] = action
                    else:
                        rules[pat] = 'allow'
        if tool == 'bash':
            restricted.update(legacy)
            for pat in cfg.get('executorBashAllow',[]):
                if not isinstance(pat,str) or not pat.strip() or pat.strip()=='*':
                    raise ValueError('Invalid executorBashAllow pattern')
                rules[pat] = 'allow'
        if restricted.get('*') == 'deny':
            if tool == 'edit':
                raise ValueError('Executor preflight: broad edit denial remains in force')
            rules = {'*':'deny'}
        else:
            for action in ('ask','deny'):
                for pat, value in restricted.items():
                    if value == action:
                        for form in ('NFC','NFD'):
                            normalized = unicodedata.normalize(form,pat)
                            rules.pop(normalized,None)
                            rules[normalized] = action
        policy[tool] = rules
    policy['task'] = {k:'deny' for k in ('*', *patterns(l.get('task',{})))}
    return policy


class LaunchEnvironment(dict):
    source = None
    builtin_permissions = None


def check_source(root, env):
    """Read the original role without the overlay that could mask a revocation."""
    if not isinstance(env,LaunchEnvironment):
        return
    if os.environ.get('OPENCODE_PERMISSION'):
        raise ValueError('Unexpected OPENCODE_PERMISSION before launch')
    if env.source is None:
        return
    name, previous = env.source
    current = read_effective_config(root,allow_missing_agents=name=='build')
    check_global_policy(env,current)
    if json.dumps(current['agent'].get(name)) != previous:
        raise ValueError('Original executor changed. Resume to repeat preflight.')
    if env.builtin_permissions is not None:
        native = resolved_agent(root,name,{})
        if native.get('permission') != env.builtin_permissions:
            raise ValueError('Built-in permissions changed. Resume to repeat preflight.')


def revalidate_launch(root, name, env):
    if isinstance(env,LaunchEnvironment):
        check_source(root,env)
        verify_registered(root,name,env,json.loads(env['OPENCODE_CONFIG_CONTENT'])['agent'][name])


class ExecutorEnvironment(LaunchEnvironment):
    # Process-local metadata, never exported to OpenCode.
    global_policy = None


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
    local = definition.get('permission',{})
    disabled = disabled_tools(effective,definition)
    if disabled:
        local = {'*':local} if isinstance(local,str) else dict(local)
        local.update(disabled)
    policy = executor_policy(effective.get('permission',{}), local, cfg)
    definition['permission']=policy; definition['mode']=mode
    # Verify required artifact paths against the effective ordered edit rules at launch.

    content=json.loads(os.environ.get('OPENCODE_CONFIG_CONTENT','{}'))
    agents=content.setdefault('agent',{})
    # Override the original agent, not a synthetic agent.
    agents[name]=definition
    content['default_agent']=name
    if os.environ.get('OPENCODE_PERMISSION'): raise ValueError('Executor preflight: existing OPENCODE_PERMISSION override; refusing to replace it')
    env = ExecutorEnvironment(OPENCODE_CONFIG_CONTENT=json.dumps(content))
    env.source = (name,json.dumps(effective['agent'].get(name)))
    if effective['agent'].get(name) is None:
        env.builtin_permissions = permissions
    env.global_policy = json.dumps(effective.get('permission',{}))
    env.tool_switches = effective.get('tools',{})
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
    source_name = name
    definition = content['agent'].pop(name)
    name = 'forge-artifact-repair'
    effective = read_effective_config(root, env)
    check_global_policy(env,effective)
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
    read = original.get('read', original.get('*'))
    if read is None:
        # Inheriting native defaults does not mean unrestricted file access.
        read = {'*':'deny'}
        for rule in resolved_agent(root, source_name, env)['permission']:
            if rule['permission'] in ('*','read'):
                pattern = rule['pattern']
                read.pop(pattern, None)
                read[pattern] = rule['action']

    global_rules = effective.get('permission', {})
    # Do not let a temporary role override a global read denial.
    if isinstance(global_rules, str):
        global_rules = {'*':global_rules}
    for key in ('*', 'read'):
        rule = global_rules.get(key, {})
        if isinstance(rule, str):
            rule = {'*':rule}
        if rule.get('*') in ('deny','ask'):
            read = 'deny'
            break
        for pattern, action in rule.items():
            if action in ('deny','ask'):
                if isinstance(read, str):
                    read = {'*':read}
                read.pop(pattern, None)
                read[pattern] = 'deny'
    policy['read'] = read
    policy.update(edit=rules, bash={'*':'deny'}, task={'*':'deny'}, external_directory='deny')
    definition['permission'] = policy
    import copy
    narrowed = copy.copy(env)
    narrowed['OPENCODE_CONFIG_CONTENT'] = json.dumps(content)
    # probe() verifies both debug outputs immediately before the real smoke test.
    return name, narrowed


def check_global_policy(env,effective):
    original = getattr(env,'global_policy',None)
    if original is not None and (json.dumps(effective.get('permission',{})) != original
                                 or effective.get('tools',{}) != getattr(env,'tool_switches',{})):
        raise ValueError('Global permissions changed during preflight')


def executor_probe_key(root, name, env, model, attempt=None):
    """Process-local only. Keep ordered permission maps and never persist config."""
    import hashlib, shutil
    check_source(root,env)
    binary = shutil.which('opencode')
    if not binary:
        return None
    import subprocess
    from concurrent.futures import ThreadPoolExecutor
    # Retain both fresh observations. The version query is independent of
    # the configured role and can overlap the more expensive debug command.
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(subprocess.check_output, [binary,'--version'], cwd=root,
                             stderr=subprocess.DEVNULL, timeout=10)
        effective = read_effective_config(root, env)
        try:
            version = future.result().strip()
        except (OSError, subprocess.SubprocessError):
            return None
    check_global_policy(env,effective)
    expected = json.loads(env['OPENCODE_CONFIG_CONTENT'])['agent'][name]
    actual = effective['agent'][name]
    for key in ('mode', 'prompt', 'permission'):
        if json.dumps(actual.get(key)) != json.dumps(expected.get(key)):
            raise ValueError('Executor configuration changed before probe')
    folders = [str(p.resolve()) for p in (root/'build', root/'.gradle', root/'generated')
               if p.is_dir() and not p.is_symlink()]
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
