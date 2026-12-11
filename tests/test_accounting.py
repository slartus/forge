import tempfile,unittest,json
from pathlib import Path
from accounting import span,timing,comparison
from project_rules import discover_cached,DEFAULT_RULES
class AccountingTests(unittest.TestCase):
    def test_persistent_timing(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'timing.jsonl'
            with span('agent',p): pass
            with span('quota',p): pass
            with span('agent',p): pass
            self.assertEqual(len(p.read_text().splitlines()),3)
            self.assertEqual(set(timing(d)),{'agent','quota'})
    def test_cache_invalidation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); p=root/'AGENTS.md'; p.write_text('a'); cache=root/'cache.json'; cfg=dict(DEFAULT_RULES,includeGlobal=False)
            a=discover_cached(root,cfg,cache); self.assertEqual(a,discover_cached(root,cfg,cache)); p.write_text('b'); b=discover_cached(root,cfg,cache); self.assertNotEqual(a[0]['sha256'],b[0]['sha256']); p.unlink(); self.assertEqual(discover_cached(root,cfg,cache),[])
    def test_comparison(self):
        rows=[dict(forgeVersion='a',requestedModel='m',role='r',tokens={'input':5}),dict(forgeVersion='a',requestedModel='m',role='r',tokens=None)]
        self.assertEqual(comparison(rows)[0]['measured'],1)
