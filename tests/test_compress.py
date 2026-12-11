import json,tempfile,unittest
from pathlib import Path
from engine import read_metrics
from visibility import Metrics
class CompressTest(unittest.TestCase):
    def test_retry_metrics(self):
        def event(tool,status,error=''):
            return dict(type='tool_use',part=dict(tool=tool,state=dict(status=status,error=error)))
        events=[event('compress','error','topic is required and must be a non-empty string'),event('edit','error','permission denied'),event('compress','completed')]
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'log'; p.write_text('\n'.join(map(json.dumps,events)))
            m=read_metrics(p)
            self.assertEqual((m['compactions'],m['toolErrors'],m['recoveredToolErrors'],m['otherToolErrors']),(1,2,1,1))
        live=Metrics()
        for e in events: live.feed(e)
        self.assertEqual(live.compactions,1)
