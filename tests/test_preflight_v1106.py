import json, os, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from agent_policy import executor_launch, read_effective_config

class PreflightTests(unittest.TestCase):
    def test_stderr_and_stage(self):
        def run(*a, **kw):
            kw['stderr'].write(b'Invalid permission schema\napiKey: private-value\n')
            return SimpleNamespace(returncode=1)
        with patch('subprocess.run',side_effect=run):
            with self.assertRaises(ValueError) as ctx:
                read_effective_config('.', {'OPENCODE_CONFIG_CONTENT':'{}'})
        self.assertIn('temporary override',str(ctx.exception))
        self.assertIn('Invalid permission schema',str(ctx.exception))
        self.assertNotIn('private-value',str(ctx.exception))

    def test_builtin_build(self):
        def run(args, **kw):
            override=json.loads(kw['env'].get('OPENCODE_CONFIG_CONTENT','{}'))
            agent=override.get('agent',{}).get('build')
            if args[1:]==['debug','config']:
                value={'permission': {'bash': {'protected-command *': 'deny'}}}
                if agent is not None:
                    self.assertEqual(agent['permission']['question'], 'deny')
                    value['agent']=override['agent']
            elif agent is None:
                value={'mode':'primary','prompt':'resolved default prompt','permission':[{'permission':'edit','pattern':'protected/*','action':'deny'},{'permission':'question','pattern':'*','action':'deny'}]}
            else:
                value={'permission':[{'permission':tool,'pattern':k,'action':v} for tool,rules in agent['permission'].items() for k,v in (rules if isinstance(rules,dict) else {'*':rules}).items()]}
            kw['stdout'].write(json.dumps(value).encode()); return SimpleNamespace(returncode=0)
        with patch.dict(os.environ,{'OPENCODE_CONFIG_CONTENT':'{}','OPENCODE_PERMISSION':''}), patch('subprocess.run',side_effect=run):
            name,env=executor_launch(Path('.'),'build',{},set())
        definition=json.loads(env['OPENCODE_CONFIG_CONTENT'])['agent'][name]
        self.assertNotIn('prompt',definition)
        self.assertEqual(definition['permission']['question'],'deny')
        self.assertEqual(definition['permission']['edit']['protected/*'],'deny')
        self.assertEqual(definition['permission']['bash']['protected-command *'],'deny')
        self.assertEqual(definition['permission']['task'],{'*':'deny'})

    def test_build_rejects_missing_resolved_permissions(self):
        def run(args, **kw):
            payload = {} if args[2]=='config' else {'mode': 'primary'}
            kw['stdout'].write(json.dumps(payload).encode())
            return SimpleNamespace(returncode=0)
        with patch('subprocess.run',side_effect=run):
            with self.assertRaisesRegex(ValueError, 'invalid resolved permissions'):
                executor_launch(Path('.'),'build',{},set())

    def test_temporary_config_still_requires_agent_mapping(self):
        def run(args, **kw):
            kw['stdout'].write(b'{}')
            return SimpleNamespace(returncode=0)
        with patch('subprocess.run',side_effect=run):
            with self.assertRaisesRegex(ValueError, 'missing agent mapping'):
                read_effective_config('.', {'OPENCODE_CONFIG_CONTENT':'{}'})

    def test_wildcard_scalar(self):
        base={'agent':{'build':{'mode':'primary','permission':{'*':{'*':'allow'}}}}}
        with patch('agent_policy.read_effective_config',return_value=base), patch('agent_policy.verify_registered'):
            name,env=executor_launch(Path('.'),'build',{},set())
        self.assertEqual(json.loads(env['OPENCODE_CONFIG_CONTENT'])['agent'][name]['permission']['*'],'allow')
