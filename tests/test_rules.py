import tempfile, unittest, json
from pathlib import Path
from project_rules import DEFAULT_RULES, discover, instructions, acknowledged
class RulesTests(unittest.TestCase):
    def test_scopes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for name in ['AGENTS.md','domain/AGENTS.md','.forge/AGENTS.md','build/AGENTS.md','.cursor/rules/x.mdc']:
                p=root/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_text('rules')
            entries=discover(root,dict(DEFAULT_RULES,includeGlobal=False))
            self.assertEqual(len(entries),2)
            self.assertIn('domain',[x['scope'] for x in entries])
            self.assertEqual(discover(root,dict(DEFAULT_RULES,enabled=False)),[])
    def test_ack(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'report.md'; p.write_text('done'); self.assertFalse(acknowledged(p)); p.write_text('PROJECT_RULES: AGENTS.md'); self.assertTrue(acknowledged(p))
            self.assertIn('Reviewer',instructions(p,DEFAULT_RULES))
    def test_ack_instruction_reference_not_required(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            entries=[
                {'path':str(root/'AGENTS.md'),'scope':'.','sha256':'aaaa'},
                {'path':str(root/'opencode.json'),'scope':'instruction references only','sha256':'bbbb'},
            ]
            p=root/'report.md'
            rec={'read':{str(root/'AGENTS.md'):'aaaa'},'constraints':'nonempty','applicability':'scope .','conflicts':[]}
            p.write_text('PROJECT_RULES: '+json.dumps(rec))
            self.assertTrue(acknowledged(p,entries))
