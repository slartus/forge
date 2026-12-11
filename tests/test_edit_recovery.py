import unittest
from visibility import ToolOutcomes

class EditRecoveryTest(unittest.TestCase):
    def test_exact_target_and_session(self):
        m=ToolOutcomes()
        def feed(tool,status,path,session='s',error=''):
            m.feed(dict(type='tool_use',sessionID=session,part=dict(tool=tool,state=dict(status=status,input=dict(filePath=path),error=error))))
        feed('edit','error','draft/AUDIT.md',error='Could not find oldString in the file.')
        feed('edit','completed','draft/ARCHITECTURE.md')
        feed('edit','completed','draft/AUDIT.md',session='other')
        self.assertEqual(m.summary()['recoveredToolErrors'],0)
        feed('edit','error','draft/AUDIT.md',error='permission denied')
        feed('edit','completed','draft/AUDIT.md')
        self.assertEqual(m.summary(),dict(toolErrors=2,recoveredToolErrors=1,otherToolErrors=1))
    def test_missing_path(self):
        m=ToolOutcomes()
        for status in ('error','completed'):
            m.feed(dict(type='tool_use',part=dict(tool='edit',state=dict(status=status,error='Could not find oldString'))))
        self.assertEqual(m.summary()['recoveredToolErrors'],0)
