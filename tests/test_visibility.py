import unittest
from visibility import Metrics
class VisibilityTests(unittest.TestCase):
    def test_metrics(self):
        m=Metrics(); self.assertEqual(m.label(),'Context: n/a')
        for i in (100,50): m.feed({'type':'step_finish','part':{'tokens':{'input':i,'cache':{'read':900},'output':10}}})
        self.assertEqual(m.current,950); self.assertEqual(m.peak,1000); self.assertEqual(m.totals['input'],150)
        m.feed({'type':'tool_use','part':{'tool':'compress','state':{'status':'completed'}}}); self.assertEqual(m.compactions,1)
