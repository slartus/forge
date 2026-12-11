import tempfile, unittest, json, subprocess
from pathlib import Path
from unittest.mock import patch
from project_setup import wizard
class WizardTests(unittest.TestCase):
    def test_gradle_consent_and_no_repeat(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'gradlew').touch()
            found={'modules':{},'tasks':[],'fingerprint':'test'}
            with patch('interactive.can_prompt',return_value=True),patch('subprocess.run',return_value=subprocess.CompletedProcess([],0,'example/model\n','')),patch('interactive.read_prompt',side_effect=['','1','1','y','y','y']),patch('quality_discovery.discover_gradle',return_value=found) as discovery,patch('agent_policy.executor_launch'):
                self.assertTrue(wizard(root)); self.assertTrue(wizard(root)); discovery.assert_called_once()
            self.assertEqual(json.loads((root/'.forge/engine/config.json').read_text())['qualityGates']['gradleDiscovery'],found)
    def test_decline(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch('interactive.can_prompt',return_value=True),patch('subprocess.run',return_value=subprocess.CompletedProcess([],0,'example/model\n','')),patch('interactive.read_prompt',side_effect=['','1','1','n']),patch('agent_policy.executor_launch') as launch:
                self.assertFalse(wizard(root)); launch.assert_not_called()
            self.assertFalse((root/'.forge/engine/config.json').exists())
