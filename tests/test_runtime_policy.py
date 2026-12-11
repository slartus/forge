import json, os, unittest
from pathlib import Path
from unittest.mock import patch
from agent_policy import executor_launch

class RuntimePolicyTests(unittest.TestCase):
    def test_runtime_policy_preserves_denials(self):
        base={'permission':{'*':'allow','compress':'allow'},'agent':{'a':{'mode':'all','permission':{'edit':{'*':'ask','**/build/**':'deny'},'bash':{'*':'ask','git status*':'allow','sudo *':'deny'}}}}}
        with patch.dict(os.environ,{'OPENCODE_PERMISSION':''}), patch('agent_policy.read_effective_config',return_value=base), patch('agent_policy.verify_registered'), patch('interactive.can_prompt',return_value=True), patch('interactive.menu',return_value='a'):
            name,env=executor_launch(Path('.'),'a',{},set())
        config=json.loads(env['OPENCODE_CONFIG_CONTENT']); runtime=config['agent'][name]['permission']
        self.assertEqual(name,'a')
        self.assertEqual(set(config['agent']),{'a'})
        self.assertEqual(config['agent'][name]['mode'],'all')
        self.assertNotIn('OPENCODE_PERMISSION',env)
        self.assertEqual(config['default_agent'],name)
        self.assertEqual(runtime['edit'],config['agent'][name]['permission']['edit'])
        self.assertEqual(runtime['edit']['*'],'allow'); self.assertEqual(runtime['edit']['**/build/**'],'deny')
        self.assertEqual(runtime['task'],{'*':'deny'})
        self.assertEqual(runtime['bash']['*'],'allow'); self.assertEqual(runtime['bash']['sudo *'],'deny')
    def test_existing_override_refused(self):
        base={'agent':{'a':{'permission':{'edit':'ask'}}}}
        with patch.dict(os.environ,{'OPENCODE_PERMISSION':'{"edit":"deny"}'}), patch('agent_policy.read_effective_config',return_value=base), patch('interactive.menu') as menu:
            with self.assertRaisesRegex(ValueError,'existing OPENCODE_PERMISSION'): executor_launch(Path('.'),'a',{},set())
            menu.assert_not_called()
