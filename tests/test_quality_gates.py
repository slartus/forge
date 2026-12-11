import sys
import tempfile
import unittest
from pathlib import Path
import quality_gates as q

class QualityTests(unittest.TestCase):
    def test_execution_and_stage(self):
        cfg=q.validate({'mode':'auto','checks':[{'id':'unit','stage':'step','steps':['02'],'argv':[sys.executable,'-c','print("ok")']},{'id':'ui','argv':[sys.executable,'-c','raise SystemExit(3)']},{'id':'manual','required':False}]})
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            _, rows=q.run(cfg,root,root/'a','01',False); self.assertEqual(rows,[])
            _, rows=q.run(cfg,root,root/'b','02',False); self.assertEqual(rows[0]['status'],'PASSED'); self.assertEqual(Path(rows[0]['log']).read_text().strip(),'ok')
            _, rows=q.run(cfg,root,root/'c','03',True); self.assertEqual([r['status'] for r in rows],['FAILED','MANUAL_REQUIRED']); self.assertEqual(len(q.failures(rows)),1)
    def test_timeout_missing_manual(self):
        cfg=q.validate({'mode':'auto','checks':[{'id':'timeout','argv':[sys.executable,'-c','import time; time.sleep(20)'],'timeoutSeconds':1},{'id':'missing','argv':['/nonexistent/forge-test']},{'id':'manual'}]})
        with tempfile.TemporaryDirectory() as tmp:
            _, rows=q.run(cfg,Path(tmp),Path(tmp)/'out','01',True)
            self.assertEqual([r['status'] for r in rows],['BLOCKED','BLOCKED','MANUAL_REQUIRED']); self.assertEqual(len(q.failures(rows)),3)
    def test_invalid(self):
        for check in [{'id':'../bad'},{'id':'x','argv':'echo hi'},{'id':'x','required':'yes'},{'id':'x','stage':'final','steps':['01']}]:
            with self.assertRaises(ValueError): q.validate({'mode':'auto','checks':[check]})
    def test_off(self):
        cfg=q.validate({'mode':'off','checks':[{'id':'x'}]})
        with tempfile.TemporaryDirectory() as tmp:
            _, rows=q.run(cfg,Path(tmp),Path(tmp)/'out','01',True); self.assertEqual(rows,[])
        self.assertIn('mandatory project',q.instructions(cfg))
