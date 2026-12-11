import io
import json
import os
import unittest,tempfile
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from interactive import choose_unfinished, resume_details, shell
from forge import main
class InteractiveTests(unittest.TestCase):
    def test_dispatch(self):
        with tempfile.TemporaryDirectory() as d:
            calls=[]; lines=iter(['Fix build','/plan-only Test','/tasks','/exit'])
            with patch('interactive.root_path',return_value=Path(d)):
                self.assertEqual(shell(lambda args:calls.append(args),lambda _:next(lines)),0)
            self.assertEqual(calls,[['--task','Fix build'],['--plan-only','--task','Test'],['tasks']])
    def test_resume_selection(self):
        with tempfile.TemporaryDirectory() as d:
            calls=[]; lines=iter(['/resume','/exit'])
            with patch('interactive.root_path',return_value=Path(d)): shell(lambda args:calls.append(args),lambda _:next(lines))
            self.assertEqual(calls,[['resume']])

    def test_resume_menu_filters_completed_and_uses_actual_progress_mtime(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name, accepted in [('pending', ['01']), ('finished', ['01', '02'])]:
                task = root/'.forge'/name
                (task/'steps').mkdir(parents=True)
                (task/'runs').mkdir()
                (task/'TASK.md').write_text('Synthetic task')
                for step in ('01', '02'):
                    (task/'steps'/f'{step}-step.md').touch()
                (task/'runs/state.json').write_text(json.dumps({'accepted': accepted, 'current': None}))
                progress = task/'PROGRESS.md'
                progress.write_text('Текущий шаг: 01. Статус: IN_PROGRESS.')
                stamp = datetime(2024, 1, 2, 3, 4, 5).timestamp()
                os.utime(progress, (stamp, stamp))
            output = io.StringIO()
            with patch('forge.project_root', return_value=root), patch('forge.has_git', return_value=False), \
                    patch('interactive.can_prompt', return_value=False), patch('interactive.read_prompt') as prompt, \
                    patch('sessions.remember_workspace'), patch('forge.workspace', return_value=None) as workspace, \
                    redirect_stdout(output):
                self.assertEqual(main(['resume']), 0)
            workspace.assert_called_once_with(root, root/'.forge/pending', False)
            prompt.assert_not_called()
            self.assertEqual(resume_details(root/'.forge/pending'), 'Шаг 02 · PROGRESS.md: 2024-01-02 03:04:05')
            self.assertNotIn('PROGRESS.md', output.getvalue())
            self.assertNotIn('finished', output.getvalue())

    def test_multiple_unfinished_tasks_still_prompt_for_selection(self):
        tasks = [Path('task-one'), Path('task-two')]
        output = io.StringIO()
        with patch('interactive.resume_details', return_value='Планирование · PROGRESS.md: —'), \
                patch('interactive.can_prompt', return_value=True), \
                patch('interactive.read_prompt', return_value='2') as prompt, redirect_stdout(output):
            self.assertEqual(choose_unfinished(tasks), tasks[1])
        prompt.assert_called_once()
        self.assertIn('1. task-one · Планирование · PROGRESS.md: —', output.getvalue())
        self.assertIn('2. task-two · Планирование · PROGRESS.md: —', output.getvalue())
