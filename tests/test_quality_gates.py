import sys
import tempfile
import unittest
from pathlib import Path
import quality_gates as q

class QualityTests(unittest.TestCase):
    def test_fixers_precede_validators_and_refresh_file_arguments(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'Example class.kt'
            source.write_text('before')
            created = root / 'Generated.kt'
            cfg = q.validate({'mode': 'auto', 'checks': [
                {'id': 'lint', 'changedPaths': ['*.kt'], 'argv': [
                    sys.executable, '-c',
                    'import sys; from pathlib import Path; '
                    'assert [Path(path).read_text() for path in sys.argv[1:]] == ["after", "new"]',
                    q.CHANGED_FILES,
                ]},
                {'id': 'format', 'kind': 'fixer', 'changedPaths': ['*.kt'], 'argv': [
                    sys.executable, '-c',
                    'import sys; from pathlib import Path; '
                    'assert sys.argv[1:] == ["./Example class.kt"]; '
                    'Path(sys.argv[1]).write_text("after"); Path("Generated.kt").write_text("new")',
                    q.CHANGED_FILES,
                ]},
                {'id': 'unrelated', 'changedPaths': ['*.java'], 'argv': ['unused']},
            ]})
            _, rows = q.run(cfg, root, root / 'out', '01', True,
                            changed_paths=lambda: [source.name] + ([created.name] if created.exists() else []))
            self.assertEqual([(r['id'], r['status']) for r in rows], [
                ('format', 'PASSED'), ('lint', 'PASSED'), ('unrelated', 'NOT_APPLICABLE'),
            ])
            self.assertEqual(rows[1]['argv'][-2:], ['./Example class.kt', './Generated.kt'])
            self.assertEqual(q.failures(rows), [])

    def test_required_fixer_failure_skips_validators(self):
        cfg = q.validate({'mode': 'auto', 'checks': [
            {'id': 'lint', 'argv': [sys.executable, '-c', 'print("unexpected")']},
            {'id': 'format', 'kind': 'fixer', 'argv': [sys.executable, '-c', 'raise SystemExit(1)']},
        ]})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, rows = q.run(cfg, root, root / 'out', '01', True)
            self.assertEqual([(r['id'], r['status']) for r in rows], [('format', 'FAILED')])
            self.assertFalse((root / 'out/lint.log').exists())

    def test_deleted_path_triggers_aggregate_gate_only(self):
        cfg = q.validate({'mode': 'auto', 'checks': [
            {'id': 'build', 'changedPaths': ['*.kt'], 'argv': [sys.executable, '-c', 'pass']},
            {'id': 'lint', 'changedPaths': ['*.kt'], 'argv': ['unused', q.CHANGED_FILES]},
        ]})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, rows = q.run(cfg, root, root / 'out', '01', True,
                            changed_paths=lambda: ['Deleted.kt'])
            self.assertEqual([r['status'] for r in rows], ['PASSED', 'NOT_APPLICABLE'])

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
        for check in [{'id':'../bad'},{'id':'x','argv':'echo hi'},{'id':'x','required':'yes'},{'id':'x','stage':'final','steps':['01']},
                      {'id': 'x', 'kind': 'formatter'}, {'id': 'x', 'changedPaths': '*.kt'},
                      {'id': 'x', 'argv': ['unused', q.CHANGED_FILES]}]:
            with self.assertRaises(ValueError): q.validate({'mode':'auto','checks':[check]})
    def test_off(self):
        cfg=q.validate({'mode':'off','checks':[{'id':'x'}]})
        with tempfile.TemporaryDirectory() as tmp:
            _, rows=q.run(cfg,Path(tmp),Path(tmp)/'out','01',True); self.assertEqual(rows,[])
        self.assertIn('mandatory project',q.instructions(cfg))
