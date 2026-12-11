import fcntl
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import engine
import forge
import interactive


class LiveFeedbackTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.task = self.root / '.forge/example-a1b2c3d4'
        (self.task / 'steps').mkdir(parents=True)
        for name in ('TASK.md', 'README.md', 'ARCHITECTURE.md', 'PROTOCOL.md', 'AUDIT.md'):
            (self.task / name).write_text('Synthetic task')
        (self.task / 'steps/01-step.md').write_text('# Example step')
        forge.progress(self.task / 'PROGRESS.md', 1)
        self.runs = self.task / 'runs'
        self.statefile = self.runs / 'state.json'

    def test_submit_without_id_uses_only_task(self):
        self.runs.mkdir()
        self.statefile.write_text('{"accepted": [], "current": null}')
        with patch('forge.project_root', return_value=self.root):
            with patch('interactive.read_prompt') as prompt:
                self.assertEqual(forge.main(['feedback', 'Исправь пустой ввод']), 0)
                prompt.assert_not_called()
        self.assertEqual(engine.step_feedback(self.runs / 'feedback-01.json'), ['Исправь пустой ввод'])

    def test_submit_without_id_prompts_for_task(self):
        self.runs.mkdir()
        self.statefile.write_text('{"accepted": [], "current": null}')
        other = self.task.parent / 'other-b1c2d3e4'
        other.mkdir()
        (other / 'TASK.md').write_text('Another synthetic task')
        timestamp = datetime(2024, 1, 2, 3, 4, 5).timestamp()
        os.utime(self.task / 'PROGRESS.md', (timestamp, timestamp))
        number = str(interactive.tasks(self.root).index(self.task) + 1)
        output = io.StringIO()
        with patch('forge.project_root', return_value=self.root), redirect_stdout(output):
            with patch('interactive.can_prompt', return_value=False):
                with self.assertRaisesRegex(ValueError, 'specify an ID'):
                    forge.main(['feedback', 'Ignored'])
            with patch('interactive.can_prompt', return_value=True):
                with patch('interactive.read_prompt', side_effect=['', number]):
                    self.assertEqual(forge.main(['feedback', 'Cancelled']), 1)
                    self.assertEqual(forge.main(['feedback', 'Chosen']), 0)
        self.assertEqual(engine.step_feedback(self.runs / 'feedback-01.json'), ['Chosen'])
        self.assertIn(f'{number}. {self.task.name} · Шаг 01 · PROGRESS.md: 2024-01-02 03:04:05', output.getvalue())
        self.assertIn(f'{other.name} · Планирование · PROGRESS.md: —', output.getvalue())

    def test_submit_with_project_lock_and_completed_task(self):
        self.runs.mkdir()
        self.statefile.write_text('{"accepted": [], "current": null}')
        digest = engine.plan_digest(self.task)
        with patch('forge.project_root', return_value=self.root):
            with (self.task.parent / 'project.lock').open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                self.assertEqual(forge.main(['feedback', 'a1b2c3d4', 'Первое']), 0)
                self.assertEqual(forge.main(['feedback', self.task.name, 'Второе']), 0)
            self.assertEqual(engine.step_feedback(self.runs / 'feedback-01.json'), ['Первое', 'Второе'])
            self.assertEqual(engine.plan_digest(self.task), digest)
            (self.task / 'steps/02-step.md').write_text('# Next example step')
            self.statefile.write_text('{"accepted": ["01"], "current": null}')
            self.assertEqual(forge.main(['feedback', 'a1b2c3d4', 'Между этапами']), 0)
            self.assertEqual(engine.step_feedback(self.runs / 'feedback-02.json'), ['Между этапами'])
            self.statefile.write_text('{"accepted": ["01", "02"], "current": null}')
            with self.assertRaisesRegex(ValueError, 'All steps are accepted'):
                forge.main(['feedback', 'a1b2c3d4', 'Позднее'])

    def test_feedback_during_execution_review_and_while_stopped(self):
        launches = []

        def fake_opencode(cmd, root, log, *args, **kwargs):
            role = log.parent.name.split('-')[0]
            launches.append((role, cmd[-1]))
            if len(launches) == 1:
                engine.queue_feedback(self.task, 'Correct empty input')
            elif len(launches) == 3:
                engine.queue_feedback(self.task, 'Check the return type')
            log.write_text('')
            (log.parent / 'report.md').write_text('Synthetic report')
            status = 'DONE' if role == 'executor' else 'APPROVED'
            (log.parent / 'verdict.json').write_text(json.dumps({'status': status, 'summary': 'Synthetic verdict'}))
            return 0, None, ''

        config = self.root / 'config.json'
        config.write_text(json.dumps({'projectRules': {'enabled': False}, 'notifications': {'enabled': False}}))
        args = ['engine', 'resume', '--plan', str(self.task), '--config', str(config),
                '--model', 'test/executor', '--review-model', 'test/reviewer', '--min-gap', '0']
        with patch.object(sys, 'argv', args), patch('engine.project_root', return_value=self.root), \
                patch('engine.has_git', return_value=False), patch('engine.shutil.which', return_value='opencode'), \
                patch('engine.subprocess.run') as catalog, patch('engine.run_process', side_effect=fake_opencode), \
                patch('agent_policy.executor_launch', return_value=(None, {})), \
                patch('agent_policy.scoped_agent', return_value=(None, {})), \
                patch('agent_policy.check_artifact_permissions'), patch('agent_policy.tool_inventory', return_value={}):
            catalog.return_value.stdout = 'test/executor\ntest/reviewer\n'
            catalog.return_value.returncode = 0
            with patch.object(sys, 'argv', args + ['--max-reviews', '2']):
                self.assertEqual(engine.main(), 1)
            stopped = json.loads(self.statefile.read_text())
            self.assertEqual(stopped['accepted'], [])
            self.assertEqual(stopped['current']['status'], 'BLOCKED')
            with patch('forge.project_root', return_value=self.root):
                self.assertEqual(forge.main(['feedback', 'a1b2c3d4', 'Add a regression test']), 0)
            engine.main()
        self.assertEqual([role for role, _ in launches], ['executor', 'executor', 'reviewer', 'executor', 'reviewer'])
        self.assertNotIn('Correct empty input', launches[0][1])
        for _, prompt in launches[1:]:
            self.assertIn('Correct empty input', prompt)
        self.assertNotIn('Check the return type', launches[2][1])
        self.assertIn('Найди реальные потребители новых свойств', launches[2][1])
        self.assertNotIn('Найди реальные потребители новых свойств', launches[3][1])
        for _, prompt in launches[3:]:
            self.assertIn('Check the return type', prompt)
            self.assertIn('Add a regression test', prompt)
            self.assertLess(prompt.index('Correct empty input'), prompt.index('Check the return type'))
            self.assertLess(prompt.index('Check the return type'), prompt.index('Add a regression test'))
        self.assertEqual(json.loads(self.statefile.read_text())['accepted'], ['01'])

    def test_final_review_includes_previously_accepted_changes(self):
        instructions = engine.implementation_review(final_step=True)
        self.assertIn('Проверь также файлы предыдущих этапов', instructions)
        self.assertIn('Найди реальные потребители новых свойств', instructions)
        self.assertIn('Сверь итоговый отчёт', instructions)
