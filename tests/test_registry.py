import json, os, sys, tempfile, unittest, subprocess
from pathlib import Path
from unittest.mock import patch
from agent_policy import executor_launch

class RegistryTests(unittest.TestCase):
    def test_subprocess_chain(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); exe=root/'opencode'
            exe.write_text('#!'+sys.executable+'\n'+'''import os,sys,json
base={'agent':{'a':{'mode':'all','prompt':'corporate','permission':{'edit':{'*':'ask','protected/*':'deny'}}}}}
base['agent'].update(json.loads(os.environ.get('OPENCODE_CONFIG_CONTENT','{}')).get('agent',{}))
if sys.argv[1:]==['debug','config']: print(json.dumps(base))
elif sys.argv[1:3]==['debug','agent']:
 a=base['agent'][sys.argv[3]]
 print(json.dumps({'permission':[{'permission':t,'pattern':k,'action':v} for t,rules in a['permission'].items() for k,v in (rules if isinstance(rules,dict) else {'*':rules}).items()]}))
elif sys.argv[1]=='run':
 a=base['agent'][sys.argv[sys.argv.index('--agent')+1]]
 assert a['permission']['edit']['protected/*']=='deny'
 print(a['prompt'])
else: sys.exit(2)
'''); exe.chmod(0o700)
            with patch.dict(os.environ,{'PATH':d+os.pathsep+os.environ.get('PATH','')}), patch('interactive.can_prompt',return_value=True), patch('interactive.menu',return_value='a') as menu:
                name,env=executor_launch(root,'a',{},set())
                result=subprocess.check_output(['opencode','run','--agent',name],cwd=root,env={**os.environ,**env},text=True)
                self.assertEqual(result.strip(),'corporate'); menu.assert_not_called()
    def test_missing_or_changed_agent_before_consent(self):
        base={'agent':{'a':{'mode':'all','permission':{'edit':'ask'}}}}
        for actual in ({'agent':{}},{'agent':{'forge-executor':{'mode':'primary','permission':{'edit':'allow'}}}}):
            with patch('agent_policy.read_effective_config',side_effect=[base,actual]), patch('interactive.menu') as menu:
                with self.assertRaises(ValueError): executor_launch(Path('.'),'a',{},set())
                menu.assert_not_called()
