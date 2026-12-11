import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from forge import launch, main


class SessionsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        registry = patch('sessions.base', return_value=self.root / 'user-registry')
        registry.start()
        self.addCleanup(registry.stop)

    def test_lists_tasks_from_multiple_workspaces_without_using_current_project(self):
        expected = []
        for project in ('alpha', 'beta'):
            root = self.root / project
            with patch('forge.project_root', return_value=root), patch('forge.workspace', return_value=False):
                root.mkdir()
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(main(['--task', project]), 0)
            task = next((root / '.forge').glob(project + '-*'))
            expected.append(f'{task.name}\t{root}')
        with patch('forge.project_root', side_effect=AssertionError('Current project lookup')):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(launch(['sessions']), 0)
        self.assertEqual(output.getvalue().splitlines(), expected)

    def test_registers_older_projects_and_deduplicates_workspace_transfer(self):
        source = self.root / 'original'
        destination = self.root / 'worktree'
        task_id = 'example-a1b2c3d4'
        for root in (source, destination):
            task = root / '.forge' / task_id
            task.mkdir(parents=True)
            (task / 'TASK.md').touch()
        redirect = source / '.forge' / task_id / 'WORKSPACE_REDIRECT.json'
        redirect.write_text(json.dumps({'root': str(destination), 'task': task_id}))
        for root in (source, destination):
            with patch('engine.project_root', return_value=root):
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(main(['sessions', '--register']), 0)
            self.assertEqual(output.getvalue().splitlines(), [f'{task_id}\t{destination}'])

    def test_empty_list_does_not_create_a_registry(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(['sessions']), 0)
        self.assertIn('No registered FORGE sessions', output.getvalue())
        self.assertFalse((self.root / 'user-registry').exists())
