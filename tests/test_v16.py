import tempfile, unittest, json
from pathlib import Path
from unittest.mock import patch
from forge import prepare, draft_files
from terminal_ui import duration
class V16(unittest.TestCase):
 def test_recover(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d); task=root/'.forge/task'; stage=task/'planning/old'; target=stage/'draft'; (target/'steps').mkdir(parents=True); (stage/'runs').mkdir(); (stage/'runs/state.json').write_text(json.dumps({'accepted':['01'],'current':None}))
   reviewer=stage/'runs/01/reviewer-test'; reviewer.mkdir(parents=True); (reviewer/'verdict.json').write_text(json.dumps({'status':'APPROVED','summary':'ok'}))
   for n in ('AUDIT.md','README.md','ARCHITECTURE.md','PROTOCOL.md'): (target/n).write_text(n)
   (target/'steps/01-step.md').write_text('# step')
   with patch('forge.engine',side_effect=AssertionError('unexpected model call')): self.assertTrue(prepare(root,task))
   self.assertTrue((task/'steps/02-step.md').exists()); self.assertTrue((target/'steps/01-step.md').exists())
 def test_duration(self): self.assertEqual(duration(1136),'18m 56s'); self.assertEqual(duration(3725),'1h 02m 05s')
 def test_invalid(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaisesRegex(ValueError,'AUDIT.md'): draft_files(Path(d))
