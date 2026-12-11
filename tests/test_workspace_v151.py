import tempfile, unittest, subprocess
from pathlib import Path
from unittest.mock import patch
from interactive import shell
from orchestration import workspace
from workspace_bootstrap import create
class WorkspacePrompts(unittest.TestCase):
    def test_shell_nested_prompts(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); task=root/'task'; task.mkdir()
            prompts=[]; answers=iter(['test','n','c','','','n','/exit'])
            def ask(p): prompts.append(p); return next(answers)
            with patch('interactive.root_path',return_value=root), patch('workspace_bootstrap.git',side_effect=lambda r,*a: 'task/DEMO-12345-sample-feature-part2' if a[0]=='branch' else 'abc'), patch('workspace_bootstrap.discover_agent',return_value=None), patch('workspace_bootstrap.subprocess.call',return_value=1):
                # orchestration uses subprocess directly for branch detection; mock it separately.
                with patch('orchestration.subprocess.check_output',return_value='task/DEMO-12345-sample-feature-part2'):
                    shell(lambda args: 0 if not workspace(root,task) else 1,ask)
            self.assertTrue(any('Base branch/ref' in p for p in prompts))
            self.assertIn('Tracker key [DEMO-12345; - = none]: ',prompts)
            self.assertIn('Short name [sample-feature-part3]: ',prompts)
            self.assertFalse((task/'WORKSPACE_BOOTSTRAP.json').exists())
    def test_default_and_collision(self):
        from workspace_bootstrap import suggest_names
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'repo'; root.mkdir(); (root.parent/'DEMO-12345-sample-feature-part3').mkdir()
            with patch('workspace_bootstrap.subprocess.call',return_value=1):
                self.assertEqual(suggest_names(root,'task/DEMO-12345-sample-feature-part2'),('DEMO-12345','sample-feature-part4'))
