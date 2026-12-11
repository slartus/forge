import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
from interactive import shell
class InteractiveTests(unittest.TestCase):
    def test_dispatch(self):
        with tempfile.TemporaryDirectory() as d:
            calls=[]; lines=iter(['Fix build','/plan-only Test','/tasks','/exit'])
            with patch('interactive.root_path',return_value=Path(d)):
                self.assertEqual(shell(lambda args:calls.append(args),lambda _:next(lines)),0)
            self.assertEqual(calls,[['--task','Fix build'],['--plan-only','--task','Test'],['tasks']])
    def test_resume_selection(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); task=root/'.forge/a'; task.mkdir(parents=True); (task/'TASK.md').write_text('test')
            calls=[]; lines=iter(['/resume','/exit'])
            with patch('interactive.root_path',return_value=root): shell(lambda args:calls.append(args),lambda _:next(lines))
            self.assertEqual(calls,[['resume','a']])
