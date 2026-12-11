import tempfile, unittest, json
from pathlib import Path
from unittest.mock import patch
from workspace_bootstrap import transfer_configs
from interactive import config
from forge import engine
class WorkspaceConfig(unittest.TestCase):
    def test_transfer_and_precedence(self):
        with tempfile.TemporaryDirectory() as d:
            a,b=Path(d)/'a',Path(d)/'b'; b.mkdir()
            (a/'.forge/engine').mkdir(parents=True)
            (a/'.forge/config.json').write_text('{"stepDelaySeconds":17,"notifications":{"enabled":false}}')
            (a/'.forge/engine/config.json').write_text('{"stepDelaySeconds":23}')
            transfer_configs(a,b); transfer_configs(a,b)
            self.assertEqual(config(b)[1]['stepDelaySeconds'],23)
            self.assertFalse(config(b)[1]['notifications']['enabled'])
            self.assertEqual(config(a)[1],config(b)[1])
            with patch('forge.subprocess.call',return_value=0) as call:
                engine(b,b/'.forge/task','resume')
                args=call.call_args.args[0]; self.assertIn(str(b/'.forge/engine/config.json'),args); self.assertEqual(call.call_args.kwargs['cwd'],b)
    def test_conflict(self):
        with tempfile.TemporaryDirectory() as d:
            a,b=Path(d)/'a',Path(d)/'b'
            for p in (a,b): (p/'.forge/engine').mkdir(parents=True)
            (a/'.forge/engine/config.json').write_text('{}'); (b/'.forge/engine/config.json').write_text('{"x":1}')
            with self.assertRaises(ValueError): transfer_configs(a,b)
            self.assertEqual((b/'.forge/engine/config.json').read_text(),'{"x":1}')
