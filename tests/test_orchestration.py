import tempfile, unittest
from pathlib import Path
from project_rules import discover, DEFAULT_RULES
from orchestration import activity, select_agent
class OrchestrationTests(unittest.TestCase):
    def test_external_link(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); root=base/'project'; root.mkdir(); target=base/'rules.md'; target.write_text('rules'); (root/'AGENTS.md').symlink_to(target)
            cfg=dict(DEFAULT_RULES,includeGlobal=False)
            self.assertFalse(discover(root,cfg)); self.assertEqual(len(discover(root,dict(cfg,trustConfigSymlinks=True))),1)
    def test_activity(self):
        self.assertIn('Client.kt',activity({'type':'tool_use','part':{'tool':'read','state':{'input':{'filePath':'Client.kt'},'status':'completed'}}}))
    def test_agent(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); p=root/'.opencode/agents/reviewer.md'; p.parent.mkdir(parents=True); p.write_text('review')
            self.assertEqual(select_agent(root,'reviewer',{'agents':{'reviewer':'reviewer'}}),'reviewer')
