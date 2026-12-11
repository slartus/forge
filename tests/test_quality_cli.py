import tempfile, unittest, json, sys, contextlib, io
import shlex
import subprocess
from pathlib import Path
from quality_cli import cli, discover

class QualityCliTests(unittest.TestCase):
    def test_scoped_run_passes_only_changed_kotlin_files(self):
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(output):
            root = Path(d)

            def git(*args):
                subprocess.run(['git', *args], cwd=root, check=True, capture_output=True)

            git('init', '-q')
            (root / '.gitignore').write_text('.forge/\n')
            source = root / 'module/src'
            source.mkdir(parents=True)
            for name in ('Changed class.kt', 'Untouched.kt', 'Other.java'):
                (source / name).write_text('before')
            git('add', '.')
            git('-c', 'user.name=Example', '-c', 'user.email=example@example.invalid',
                'commit', '-qm', 'Fixture')
            (source / 'Changed class.kt').write_text('after')
            (source / 'Other.java').write_text('after')
            command = shlex.join([
                sys.executable, '-c',
                'import sys; assert sys.argv[1:] == ["./module/src/Changed class.kt"]',
                '{changedFiles}',
            ])
            self.assertEqual(cli(root, ['add', 'lint', '--kind', 'validator', '--changed-paths',
                                       'module/src/*.kt', '--command', command]), 0)
            output.seek(0)
            output.truncate()
            self.assertEqual(cli(root, ['preview', '--final']), 0)
            check, = json.loads(output.getvalue())['checks']
            self.assertEqual(check['selection']['matchedPaths'], ['module/src/Changed class.kt'])
            self.assertEqual(cli(root, ['run', '--final', '--yes']), 0)

    def test_lifecycle(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            root=Path(d); target=root/'.forge/engine/config.json'; target.parent.mkdir(parents=True); target.write_text('{"other":42}')
            self.assertEqual(cli(root,['add','unit','--command',f'{sys.executable} -c "print(123)"']),0)
            self.assertEqual(cli(root,['run','--yes']),0)
            self.assertEqual(cli(root,['status']),0)
            self.assertEqual(cli(root,['edit','unit','--manual']),0)
            self.assertEqual(cli(root,['run','--yes']),1)
            self.assertEqual(cli(root,['remove','unit','--yes']),0)
            self.assertEqual(json.loads(target.read_text())['other'],42)
    def test_discovery_confirmation(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            root=Path(d); (root/'package.json').write_text('{"scripts":{"test":"example"}}')
            self.assertEqual(discover(root)[0]['argv'],['npm','run','test'])
            cli(root,['init'],ask=lambda _: 'n'); self.assertFalse((root/'.forge/engine/config.json').exists())
            cli(root,['init','--yes']); cli(root,['init','--yes'])
            self.assertEqual(len(json.loads((root/'.forge/engine/config.json').read_text())['qualityGates']['checks']),1)
