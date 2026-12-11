import tempfile, unittest, json, sys, contextlib, io
from pathlib import Path
from quality_cli import cli, discover

class QualityCliTests(unittest.TestCase):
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
