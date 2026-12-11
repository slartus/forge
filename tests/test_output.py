import contextlib, io, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from engine import run_process
class OutputTest(unittest.TestCase):
    def test_compact_retains_raw_log(self):
        raw='{"type":"text","sessionID":"abc","part":{"text":"hidden"}}'
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'FORGE_VERBOSE':'0'}), contextlib.redirect_stdout(io.StringIO()) as output:
            log=Path(d)/'output.log'
            rc,sid,reason=run_process([sys.executable,'-c',f'print({raw!r})'],Path(d),log,10,5)
            self.assertEqual((rc,sid,reason),(0,'abc',''))
            self.assertIn('hidden',output.getvalue())
            self.assertEqual(log.read_text(),raw+'\n')
    def test_role_labels(self):
        from engine import role_labels
        self.assertEqual(role_labels(True)['executor'], 'PLANNER')
        self.assertEqual(role_labels(True)['reviewer'], 'PLAN REVIEWER')
        self.assertEqual(role_labels(False, True)['reviewer'], 'FINAL REVIEWER')
        self.assertEqual(role_labels()['executor'], 'EXECUTOR')
