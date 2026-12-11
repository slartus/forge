import tempfile, unittest
from pathlib import Path
from forge import progress, approve
from engine import plan_digest, validate_plan
class Tests(unittest.TestCase):
    def test_approval_and_mutation(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); (p/'steps').mkdir()
            for n in ('TASK.md','README.md','ARCHITECTURE.md','PROTOCOL.md','AUDIT.md'): (p/n).write_text(n)
            s=p/'steps/01-step.md'; s.write_text('# Step')
            progress(p/'PROGRESS.md',1)
            validate_plan([s],{'accepted':[]},(p/'PROGRESS.md').read_text())
            self.assertTrue(approve(p,True)); old=plan_digest(p)
            progress(p/'PROGRESS.md',1); self.assertEqual(old,plan_digest(p))
            s.write_text('# Changed'); self.assertNotEqual(old,plan_digest(p))
if __name__=='__main__': unittest.main()
