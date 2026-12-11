import json, tempfile, unittest, os
from pathlib import Path
from unittest.mock import patch
from forge import recover, prepare, resolve_task, main

class Recovery(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name); self.task=self.root/'.forge/task-a1b2c3d4'; self.task.mkdir(parents=True); (self.task/'TASK.md').write_text('task')
  self.old=self.task/'planning/1111111111'; self.new=self.task/'planning/2222222222'
  for stage,state in [(self.old,{'accepted':['01'],'current':None}),(self.new,{'accepted':[],'current':{'status':'BLOCKED','reason':'Interrupted'}})]:
   (stage/'runs').mkdir(parents=True); (stage/'runs/state.json').write_text(json.dumps(state))
  draft=self.old/'draft'; (draft/'steps').mkdir(parents=True)
  for n in ('AUDIT.md','README.md','ARCHITECTURE.md','PROTOCOL.md'): (draft/n).write_text(n)
  for i in range(1,23): (draft/'steps'/f'{i:02}-step.md').write_text(f'# Step {i}')
  self.verdict=self.old/'runs/01/reviewer-test/verdict.json'; self.verdict.parent.mkdir(parents=True); self.verdict.write_text(json.dumps({'status':'APPROVED','summary':'ok'}))
  os.utime(self.new,(2000000000,2000000000))
 def test_recover_cli(self):
  with patch('forge.project_root',return_value=self.root),patch('sessions.base',return_value=self.root/'registry'),patch('forge.engine',side_effect=AssertionError('model')),patch('forge.workspace',side_effect=AssertionError('workspace')): self.assertEqual(main(['recover','a1b2c3d4']),0)
  self.assertEqual(len(list((self.task/'steps').glob('*.md'))),23); self.assertFalse((self.task/'APPROVAL.json').exists()); self.assertTrue(self.new.exists())
 def test_resume_prepare(self):
  with patch('forge.engine',side_effect=AssertionError('model')): self.assertTrue(prepare(self.root,self.task))
 def test_bad_verdict(self):
  self.verdict.write_text('{"status":"BLOCKED","summary":"bad"}')
  with self.assertRaisesRegex(ValueError,'not APPROVED'): recover(self.task)
  self.assertFalse((self.task/'steps').exists())
 def test_no_accepted(self):
  (self.old/'runs/state.json').write_text('{"accepted":[],"current":null}')
  with self.assertRaisesRegex(ValueError,'No accepted'): recover(self.task)
 def test_ambiguous(self):
  with self.assertRaisesRegex(ValueError,'Ambiguous'): resolve_task([self.task,self.root/'other-a1b2c3d4'],'a1b2c3d4')
