import tempfile, unittest
from pathlib import Path
from validation import validate_revision
class ValidationTest(unittest.TestCase):
    def test_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage=Path(tmp); target=stage/'draft'; old=stage/'previous'
            for d in (target,old):
                (d/'steps').mkdir(parents=True)
                for name in ('AUDIT.md','README.md','ARCHITECTURE.md','PROTOCOL.md','steps/01-step.md'):
                    (d/name).write_text('content')
            (stage/'PROGRESS.md').write_text('| 01 | DONE | — |\n')
            result=validate_revision(stage,stage,target,None,None)
            self.assertTrue(result['auditUnchanged']); self.assertTrue(result['progressValid']); self.assertIsNone(result['sourceChanges'])
            (target/'steps/03-step.md').write_text('gap')
            with self.assertRaises(ValueError): validate_revision(stage,stage,target,None,None)
