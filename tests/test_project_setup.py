import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from project_setup import ensure,read_config
class SetupTests(unittest.TestCase):
    def test_bad_json(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'config.json'; p.write_text('{')
            with self.assertRaisesRegex(ValueError,'CONFIG ERROR.*config.json'): read_config(p)
            p.write_text('{"projectOrchestration":{"allowScopedAgents":"yes"}}')
            with self.assertRaisesRegex(ValueError,'must be boolean'): read_config(p)
    def test_consent(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); p=root/'.forge/engine/config.json'; p.parent.mkdir(parents=True); p.write_text('{"qualityGates":{"checks":[]}}')
            with patch('interactive.can_prompt',return_value=False): self.assertFalse(ensure(root))
            self.assertNotIn('projectOrchestration',read_config(p))
            with patch('interactive.can_prompt',return_value=True),patch('interactive.read_prompt',return_value='y'): self.assertTrue(ensure(root))
            self.assertEqual(read_config(p)['projectOrchestration']['agents']['executor'],'build')
            self.assertIn('qualityGates',read_config(p))
            self.assertTrue(ensure(root))
