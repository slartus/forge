import unittest,tempfile,json
from pathlib import Path
from context_manifest import manifest,digest,permission_denied
class ContextTests(unittest.TestCase):
 def test_revision_manifest(self):
  with tempfile.TemporaryDirectory() as d:
   stage=Path(d); old=stage/'previous'; new=stage/'draft'
   for p in (old,new):
    (p/'steps').mkdir(parents=True)
    for n in ('AUDIT.md','README.md','ARCHITECTURE.md','PROTOCOL.md'): (p/n).write_text(n)
    (p/'steps/01-step.md').write_text('step')
   (stage/'DRAFT.json').write_text(json.dumps({'path':str(new)})); (stage/'REVISION.json').touch()
   (new/'README.md').write_text('changed'); (old/'steps/02-step.md').write_text('removed')
   (stage/'secret.log').write_text('not context')
   m=manifest(stage,'reviewer'); self.assertEqual(m['changedPaths'],['README.md','steps/02-step.md']); self.assertNotIn('secret.log',str(m)); self.assertNotEqual(digest(old),digest(new))
 def test_denial(self):
  self.assertTrue(permission_denied({'type':'tool_use','part':{'state':{'status':'error','error':'The user rejected permission to use this specific tool call.'}}}))
  self.assertFalse(permission_denied({'type':'tool_use','part':{'state':{'status':'error','error':'file not found'}}}))
 def test_digest_changes(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)
   for n in ('AUDIT.md','README.md','ARCHITECTURE.md','PROTOCOL.md'): (p/n).write_text(n)
   a=digest(p); (p/'README.md').write_text('new'); self.assertNotEqual(a,digest(p))
