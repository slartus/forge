import unittest,tempfile,json
from pathlib import Path
from unittest.mock import patch
from forge import prepare,publish_plan,find_recovery
class Revision(unittest.TestCase):
 def test_new_compact_plan_instructs_planner_and_independent_reviewer(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d); task=root/'.forge/task'
   def inspect_plan(root,stage,*args,**kwargs):
    instructions=(stage/'steps/01-step.md').read_text()
    self.assertIn('Default to one implementation step for the whole task',instructions)
    self.assertIn('For each boundary in a multi-step plan',instructions)
    self.assertIn('Independent reviewer.',instructions)
    self.assertIn('Return CHANGES_REQUESTED if the plan splits one result',instructions)
    self.assertIn('The runner adds the final integration step',instructions)
    return 1
   with patch('interactive.config',return_value=(None,{'planningGranularity':'compact'})),patch('forge.engine',side_effect=inspect_plan) as run:
    self.assertFalse(prepare(root,task))
    run.assert_called_once()

 def test_revision_preserves_published_on_failure(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d); task=root/'.forge/task'; old=task/'planning/old/draft'; (old/'steps').mkdir(parents=True)
   (task/'TASK.md').write_text('task')
   for n in ('AUDIT.md','README.md','ARCHITECTURE.md','PROTOCOL.md'): (old/n).write_text(n)
   (old/'steps/01-step.md').write_text('# step')
   publish_plan(task,old)
   (task/'planning/.DS_Store').write_text('metadata')
   def fail(root,stage,*args,**kw):
    self.assertEqual((stage/'previous/steps/01-step.md').read_text(),'# step')
    self.assertFalse((stage/'previous/steps/02-step.md').exists())
    self.assertIn('second paragraph',(stage/'steps/01-step.md').read_text())
    self.assertIn('Name the steps to merge',(stage/'steps/01-step.md').read_text())
    (stage/'draft/README.md').write_text('changed')
    return 1
   with patch('forge.engine',side_effect=fail): self.assertFalse(prepare(root,task,'first\n\nsecond paragraph'))
   self.assertEqual((task/'README.md').read_text(),'README.md')
   self.assertEqual(len(list((task/'steps').glob('*.md'))),2)
 def test_hidden_metadata(self):
  with tempfile.TemporaryDirectory() as d:
   task=Path(d); (task/'planning').mkdir(); (task/'planning/.DS_Store').touch()
   with patch('forge.print') as out:
    self.assertIsNone(find_recovery(task)); out.assert_not_called()
