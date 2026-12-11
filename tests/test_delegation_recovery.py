import json, tempfile, unittest
from pathlib import Path
from engine import recover_delegation

class Recovery(unittest.TestCase):
    def test_exact_attempt_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp); attempt=folder/'executor-123456abcdef'; attempt.mkdir()
            (folder/'baseline-tree.txt').write_text('baseline')
            (attempt/'report.md').write_text('implementation report')
            (attempt/'verdict.json').write_text(json.dumps({'status':'DONE','summary':'done'}))
            (attempt/'metrics-1.json').write_text(json.dumps({'exitCode':0,'artifactErrors':[],'role':'executor','step':'01','requestedModel':'model'}))
            previous={'step':'01','status':'BLOCKED','reason':'PERMISSION_DENIED: rejected; Log: runs/01/executor-123456abcdef/output-1.log'}
            log=attempt/'output-1.log'
            def event(tool): return json.dumps({'type':'tool_use','part':{'tool':tool,'state':{'status':'error','error':'rejected permission'}}})
            log.write_text(event('task'))
            self.assertEqual(recover_delegation(folder,previous,'01')[1],attempt/'report.md')
            log.write_text(event('task')+'\n'+event('edit'))
            self.assertIsNone(recover_delegation(folder,previous,'01'))
            log.write_text(event('task'))
            self.assertIsNone(recover_delegation(folder,previous,'02'))
            (attempt/'verdict.json').unlink()
            self.assertIsNone(recover_delegation(folder,previous,'01'))
    def test_legacy_reviewer_keyerror(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp); attempt=folder/'executor-123456abcdef'; attempt.mkdir()
            (folder/'baseline-tree.txt').write_text('baseline')
            (attempt/'report.md').write_text('implementation report')
            (attempt/'verdict.json').write_text(json.dumps({'status':'DONE','summary':'done'}))
            (attempt/'metrics-1.json').write_text(json.dumps({'exitCode':0,'artifactErrors':[],'role':'executor','step':'01','requestedModel':'model'}))
            (attempt/'output-1.log').write_text(json.dumps({'type':'tool_use','part':{'tool':'task','state':{'status':'error','error':'rejected permission'}}}))
            previous={'step':'01','status':'BLOCKED','reason':"'task'"}
            self.assertEqual(recover_delegation(folder,previous,'01')[1],attempt/'report.md')
            previous['reason']='reviewer unavailable'
            self.assertEqual(recover_delegation(folder,previous,'01')[1],attempt/'report.md')
