import unittest, tempfile
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from interactive import view_text
from forge import approve

class PlanViewTest(unittest.TestCase):
    def test_pager(self):
        with patch('interactive.sys.stdin.isatty',return_value=True), patch('interactive.sys.stdout.isatty',return_value=True), patch('shutil.which',return_value='/usr/bin/less'), patch('interactive.subprocess.run',return_value=SimpleNamespace(returncode=0)) as run:
            view_text('title','complete plan')
            self.assertEqual(run.call_args.args[0],['less','-R'])
            self.assertIn('complete plan',run.call_args.kwargs['input'])
            self.assertEqual(run.call_args.kwargs['env']['LESSSECURE'],'1')
    def test_fallback_waits(self):
        with patch('interactive.sys.stdin.isatty',return_value=False), patch('interactive.can_prompt',return_value=True), patch('interactive.print') as output, patch('interactive.read_prompt') as prompt:
            view_text('title','complete plan')
            output.assert_called_once_with('title\n\ncomplete plan',flush=True)
            prompt.assert_called_once()
    def test_view_returns_without_approval(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); (p/'steps').mkdir()
            for name in ('TASK.md','AUDIT.md','README.md','ARCHITECTURE.md','PROTOCOL.md'):
                (p/name).write_text(name)
            (p/'steps/01-step.md').write_text('step body')
            with patch('interactive.can_prompt',return_value=True), patch('interactive.menu',side_effect=['v','q']), patch('interactive.view_text') as view:
                self.assertFalse(approve(p,False))
                self.assertIn('AUDIT.md',view.call_args.args[1]); self.assertIn('step body',view.call_args.args[1])
                self.assertFalse((p/'APPROVAL.json').exists())
