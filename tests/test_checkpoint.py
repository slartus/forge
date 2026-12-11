import tempfile, subprocess, unittest
from pathlib import Path
from engine import checkpoint
class CheckpointTests(unittest.TestCase):
    def test_ignored_replacement_and_staged_files(self):
        with tempfile.TemporaryDirectory() as d:
            r=Path(d)
            def git(*args): return subprocess.check_output(['git',*args],cwd=r)
            git('init','-q'); (r/'xcuserdata').write_text('old'); (r/'tracked').write_text('old'); git('add','.'); git('-c','user.name=test','-c','user.email=test@example.com','commit','-qm','initial')
            (r/'xcuserdata').unlink(); (r/'xcuserdata').mkdir(); (r/'xcuserdata'/'secret').write_text('ignored'); (r/'.gitignore').write_text('xcuserdata/\n.forge/\nignored\n'); (r/'tracked').write_text('new'); (r/'ignored').write_text('staged'); git('add','-f','ignored'); (r/'новый файл').write_text('new'); runs=r/'.forge'/'runs'; runs.mkdir(parents=True); (runs/'secret').write_text('ignored'); before=(r/'.git/index').read_bytes(); tree=checkpoint(r,runs,runs); names=git('ls-tree','-r','--name-only','-z',tree).split(b'\0'); self.assertEqual(set(names),{b'',b'.gitignore',b'tracked',b'ignored','новый файл'.encode()}); self.assertEqual(git('show',tree+':tracked'),b'new'); self.assertEqual(before,(r/'.git/index').read_bytes())
    def test_unborn(self):
        with tempfile.TemporaryDirectory() as d:
            r=Path(d); subprocess.run(['git','init','-q'],cwd=r,check=True); (r/'a').write_text('a'); runs=r/'.forge'/'runs'; runs.mkdir(parents=True); self.assertTrue(checkpoint(r,runs,runs)); self.assertFalse((r/'.git/index').exists())
