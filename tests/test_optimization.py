import unittest,tempfile
from pathlib import Path
from optimization import budget,role_context,summarize,revision_diff,rule_snapshot
class OptimizationTests(unittest.TestCase):
 def test_budget(self):
  c={'recovery':{'softContextTokens':80,'hardContextTokens':100},'contextWindows':{'p/m':10000}}
  self.assertEqual(budget(c,'p/m')['hardContextTokens'],8000); self.assertEqual(budget(c,'unknown')['hardContextTokens'],100)
 def test_context(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d); (p/'steps').mkdir(); s=p/'steps/01-step.md'; s.touch(); (p/'TASK.md').touch(); (p/'secret.log').touch()
   self.assertEqual(role_context(p,s,'executor',True,False)['documents'],[str(s.resolve())])
   self.assertNotIn(str((p/'secret.log').resolve()),role_context(p,s,'reviewer',False,True)['documents'])
 def test_stats(self):
  s=summarize([{'role':'executor','tokens':{'input':3},'durationSeconds':2},{'role':'reviewer','tokens':None}]); self.assertEqual(s['total']['tokens']['input'],3); self.assertEqual(s['total']['missingTokenMetrics'],1)
 def test_diff(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d); a=p/'a'; b=p/'b'; a.mkdir(); b.mkdir()
   for n in ('AUDIT.md','README.md','ARCHITECTURE.md','PROTOCOL.md'):
    (a/n).write_text('same\n'); (b/n).write_text('same\n')
   (b/'README.md').write_text('new\n'); self.assertIn('+new',revision_diff(a,b)); self.assertNotIn('AUDIT',revision_diff(a,b))
 def test_snapshot(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'rules'; self.assertTrue(rule_snapshot(p,[],str)); self.assertFalse(rule_snapshot(p,[],str)); self.assertTrue(rule_snapshot(p,[1],str))
