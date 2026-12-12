import json
import os
from pathlib import Path
import tempfile
import unittest

from artifact_paths import candidates, reconcile
from engine import artifact_check


class ArtifactPaths(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        relative = Path('runs/01/executor-123456abcdef')
        self.attempt = self.root / '.forge/task' / relative
        self.attempt.mkdir(parents=True)
        self.log = self.attempt / 'output-1.log'
        self.paths = candidates(self.root, self.attempt)
        self.folder = self.root / relative
        self.folder.mkdir(parents=True)
        self.report = self.folder / 'report.md'
        self.verdict = self.folder / 'verdict.json'

    def write(self, path, text, session='current', status='completed'):
        path.write_text(text)
        event = dict(type='tool_use', sessionID=session, part=dict(tool='write',
                     state=dict(status=status, input=dict(filePath=str(path), content=text))))
        with self.log.open('a') as log:
            log.write(json.dumps(event) + '\n')

    def recover(self):
        return reconcile(self.paths, self.log, 'current')

    def test_move_then_validate(self):
        self.write(self.report, 'draft')
        self.write(self.report, 'proof')
        self.write(self.verdict, '{"status":"DONE","summary":"ready"}')
        self.assertCountEqual(self.recover(), ['report.md', 'verdict.json'])
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertEqual(self.recover(), [])
        self.assertEqual(artifact_check(self.attempt/'verdict.json', self.attempt/'report.md', 'executor')[1], [])

    def test_no_overwrite_and_invalid_verdict_still_fails(self):
        (self.attempt/'report.md').write_text('original')
        self.write(self.report, 'other')
        self.write(self.verdict, '{}')
        self.assertEqual(self.recover(), ['verdict.json'])
        self.assertEqual((self.attempt/'report.md').read_text(), 'original')
        self.assertTrue(artifact_check(self.attempt/'verdict.json', self.attempt/'report.md', 'executor')[1])

    def test_changed_or_missing_evidence(self):
        self.write(self.report, 'original')
        self.report.write_text('mutated')
        self.verdict.write_text('unlogged')
        self.assertEqual(self.recover(), [])
        self.assertTrue(self.report.exists())

    def test_wrong_session_and_failed_write(self):
        self.write(self.report, 'proof', session='old')
        self.write(self.verdict, '{}', status='error')
        self.assertEqual(self.recover(), [])

    def test_preexisting(self):
        self.report.touch()
        self.paths = candidates(self.root, self.attempt)
        self.write(self.report, 'proof')
        self.assertEqual(self.recover(), [])

    def test_links(self):
        self.write(self.report, 'proof')
        self.write(self.verdict, '{}')
        other = self.root/'other'
        self.report.rename(other)
        self.report.symlink_to(other)
        os.link(self.verdict, self.root/'copy')
        self.assertEqual(self.recover(), [])
