import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from project_rules import discover, DEFAULT_RULES
from orchestration import activity, workspace
class V14(unittest.TestCase):
    def test_trash(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for name in ['.opencode/skills/.trash/a/SKILL.md','.opencode/skills/a/SKILL.md']:
                p=root/name; p.parent.mkdir(parents=True); p.write_text('rule')
            self.assertEqual(len(discover(root,dict(DEFAULT_RULES,includeGlobal=False))),1)
    def test_relative(self):
        self.assertEqual(activity({'type':'tool_use','part':{'tool':'read','state':{'input':{'filePath':'/repo/a.kt'},'status':'completed'}}},Path('/repo')),'read a.kt [completed]')
    def test_subagent(self):
        self.assertIn('Subagent reviewer',activity({'type':'tool_use','part':{'tool':'task','state':{'input':{'subagent_type':'reviewer','description':'check'},'status':'completed'}}}))
    def test_workspace_decline(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); task=root/'task'; task.mkdir()
            with patch('sys.stdin.isatty',return_value=True),patch('builtins.input',return_value='q'):
                self.assertFalse(workspace(root,task)); self.assertFalse((task/'WORKSPACE.json').exists())
