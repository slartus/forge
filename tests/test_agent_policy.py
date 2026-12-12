import tempfile, unittest, json
from pathlib import Path
from agent_policy import scoped_agent, executor_preflight
def config_run(payload, code=0):
    from types import SimpleNamespace
    def run(*args, **kwargs):
        if 'stdout' in kwargs:
            data=payload
            if code==0 and kwargs.get('env',{}).get('OPENCODE_CONFIG_CONTENT'):
                obj=json.loads(payload); obj.setdefault('agent',{}).update(json.loads(kwargs['env']['OPENCODE_CONFIG_CONTENT'])['agent']); data=json.dumps(obj)
                if kwargs['env'].get('OPENCODE_PERMISSION'):
                    obj['permission']=json.loads(kwargs['env']['OPENCODE_PERMISSION']); data=json.dumps(obj)
            if args[0][1:3]==['debug','agent']:
                definition=json.loads(data)['agent'][args[0][3]]
                data=json.dumps({'permission':[{'permission':t,'pattern':k,'action':v} for t,rules in definition['permission'].items() for k,v in (rules if isinstance(rules,dict) else {'*':rules}).items()]})
            kwargs['stdout'].write(data.encode('utf-8'))
            return SimpleNamespace(returncode=code)
        return SimpleNamespace(returncode=0,stdout='forge-executor primary')
    return run

class AgentPolicyTests(unittest.TestCase):
    def test_scope(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); plan=root/'.forge/task/planning/a'; attempt=plan/'runs/01/executor-a'; attempt.mkdir(parents=True); target=plan/'draft'; target.mkdir(); (plan/'DRAFT.json').write_text(json.dumps({'path':str(target)}))
            with self.assertRaises(ValueError): scoped_agent(root,plan,attempt,'executor',True,False,{})
            name,env=scoped_agent(root,plan,attempt,'executor',True,False,{'allowScopedAgents':True}); self.assertEqual(name,'forge-planner'); edits=json.loads(env['OPENCODE_CONFIG_CONTENT'])['agent'][name]['permission']['edit']; self.assertEqual(edits['*'],'deny'); self.assertIn('.forge/task/planning/a/draft/steps/*-step.md',edits)
            name,env=scoped_agent(root,plan,attempt,'reviewer',True,False,{'allowScopedAgents':True}); self.assertEqual(len(json.loads(env['OPENCODE_CONFIG_CONTENT'])['agent'][name]['permission']['edit']),3)
    def test_review_git_read_permissions(self):
        import fnmatch
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); plan=root/'.forge/task'; attempt=plan/'runs/01/reviewer-a'; attempt.mkdir(parents=True)
            for planning,final in ((True,False),(False,False),(False,True)):
                name,env=scoped_agent(root,plan,attempt,'reviewer',planning,final,{'allowScopedAgents':True})
                policy=json.loads(env['OPENCODE_CONFIG_CONTENT'])['agent'][name]['permission']
                def allowed(cmd): return [v for k,v in policy['bash'].items() if fnmatch.fnmatchcase(cmd,k)][-1]=='allow'
                for cmd in ('git rev-parse HEAD','git ls-files --others --exclude-standard','git status','git diff HEAD','ls gradlew','ls -la','pwd','cat build.gradle.kts','head -n 10 README.md','wc -l README.md','git show HEAD','git ls-files','git ls-files "common/clients/clients-impl/*Test*" "common/clients/clients-data/*Test*"','git ls-files -- src/*.kt','git ls-files --debug'):
                    self.assertTrue(allowed(cmd),cmd)
                for cmd in ('git reset --hard','git add .','git commit -m x','git push','git ls-files > x','git ls-files; touch x','ls > x','cat x >> y','git diff --output=x','git show --ext-diff HEAD','ls; touch x','./gradlew test','rm x','find . -delete'):
                    self.assertFalse(allowed(cmd),cmd)
                self.assertEqual(policy['edit']['*'],'deny')
    def test_executor(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); p=root/'.opencode/agents/a.md'; p.parent.mkdir(parents=True); p.write_text('---\nmode: all\npermission:\n  edit: ask\n---\n');
            with self.assertRaises(ValueError): executor_preflight(root,'a')
    def test_unicode_scope(self):
        import unicodedata, fnmatch
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); plan=root/'.forge'/unicodedata.normalize('NFD','прочитай план')/'planning/a'; attempt=plan/'runs/01/executor-a'; attempt.mkdir(parents=True); target=plan/'draft'; target.mkdir(); (plan/'DRAFT.json').write_text(json.dumps({'path':str(target)}))
            for role in ('executor','reviewer'):
                name,env=scoped_agent(root,plan,attempt,role,True,False,{'allowScopedAgents':True})
                edits=json.loads(env['OPENCODE_CONFIG_CONTENT'])['agent'][name]['permission']['edit']
                def allowed(path): return [v for k,v in edits.items() if fnmatch.fnmatchcase(path,k)][-1]=='allow'
                for form in ('NFC','NFD'):
                    rel=lambda p:unicodedata.normalize(form,p.relative_to(root).as_posix())
                    self.assertTrue(allowed(rel(attempt/'verdict.json')))
                    self.assertEqual(allowed(rel(target/'README.md')),role=='executor')
                    self.assertEqual(allowed(rel(target/'steps/01-step.md')),role=='executor')
                    self.assertFalse(allowed(rel(plan/'previous/README.md')))
                    self.assertFalse(allowed('src/main.kt'))
    def test_executor_temporary_policy(self):
        from agent_policy import executor_launch
        from unittest.mock import patch
        from types import SimpleNamespace
        config={'permission':{'edit':{'secret*':'deny'}},'agent':{'a':{'mode':'all','prompt':'Corporate instructions','permission':{'edit':{'*':'ask','**/build/**':'deny'},'bash':{'*':'ask','git status*':'allow','sudo *':'deny'}}}}}
        with tempfile.TemporaryDirectory() as d, patch('subprocess.run',side_effect=config_run(json.dumps(config))), patch('interactive.can_prompt',return_value=True), patch('interactive.menu',return_value='a'):
            name,env=executor_launch(Path(d),'a',{'executorBashAllow':['./gradlew *']},set())
            a=json.loads(env['OPENCODE_CONFIG_CONTENT'])['agent'][name]
            self.assertEqual(a['prompt'],'Corporate instructions'); self.assertEqual(a['permission']['edit']['*'],'allow'); self.assertEqual(a['permission']['edit']['secret*'],'deny'); self.assertEqual(a['permission']['edit']['**/build/**'],'deny'); self.assertEqual(a['permission']['bash']['*'],'allow'); self.assertEqual(a['permission']['bash']['sudo *'],'deny'); self.assertEqual(a['permission']['bash']['./gradlew *'],'allow')
    def test_executor_incomplete_config(self):
        from agent_policy import executor_launch
        from unittest.mock import patch
        from types import SimpleNamespace
        with patch('subprocess.run',side_effect=config_run('{')):
            with self.assertRaises(ValueError): executor_launch(Path('.'),'a',{},set())
    def test_large_config_and_optional_prompt(self):
        from agent_policy import executor_launch
        from unittest.mock import patch
        from types import SimpleNamespace
        config={'padding':'я'*165785,'agent':{'a':{'permission':{'edit':'allow'}}}}
        with patch('subprocess.run',side_effect=config_run(json.dumps(config))):
            name,env=executor_launch(Path('.'),'a',{},set())
            self.assertNotIn('prompt',json.loads(env['OPENCODE_CONFIG_CONTENT'])['agent'][name])
    def test_config_diagnostics(self):
        from agent_policy import executor_launch
        from unittest.mock import patch
        from types import SimpleNamespace
        for payload,code,expected in [('{',0,'invalid JSON'),('{}',0,'missing agent mapping'),('{"agent":{}}',0,'absent'),('{"agent":{"a":{"mode":"subagent"}}}',0,'expected primary/all'),('{}',2,'exit=2')]:
            with patch('subprocess.run',side_effect=config_run(payload,code)):
                with self.assertRaisesRegex(ValueError,expected): executor_launch(Path('.'),'a',{},set())

    def test_real_subprocess_large_file_capture(self):
        import os, sys
        from unittest.mock import patch
        from agent_policy import read_effective_config
        with tempfile.TemporaryDirectory() as d:
            exe=Path(d)/'opencode'
            exe.write_text('#!'+sys.executable+'\nimport os,json,sys,stat\nassert stat.S_ISREG(os.fstat(1).st_mode)\nassert stat.S_ISREG(os.fstat(2).st_mode)\nsys.stdout.write(json.dumps({"agent":{"a":{}},"padding":"я"*180000},ensure_ascii=False))\n')
            exe.chmod(0o700)
            with patch.dict(os.environ,{'PATH':d+os.pathsep+os.environ.get('PATH','')}):
                self.assertEqual(len(read_effective_config(d)['padding']),180000)
    def test_scoped_reviewer_resolved_permissions(self):
        from agent_policy import verify_registered
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); plan=root/'.forge/task'; attempt=plan/'runs/01/reviewer-a'; attempt.mkdir(parents=True)
            for planning,final in ((False,False),(False,True),(True,False)):
                name,env=scoped_agent(root,plan,attempt,'reviewer',planning,final,{'allowScopedAgents':True})
                definition=json.loads(env['OPENCODE_CONFIG_CONTENT'])['agent'][name]
                self.assertEqual(definition['permission']['task'],{'*':'deny'})
                with patch('subprocess.run',side_effect=config_run('{"agent":{}}')):
                    verify_registered(root,name,env,definition)
