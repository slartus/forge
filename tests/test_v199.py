import json, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from agent_policy import executor_launch, check_artifact_permissions
from test_agent_policy import config_run
class V199(unittest.TestCase):
    def test_profile_and_invalidation(self):
        base={'agent':{'a':{'mode':'all','permission':{'edit':'ask'}}}}
        with tempfile.TemporaryDirectory() as d, patch('subprocess.run',side_effect=config_run(json.dumps(base))), patch('interactive.can_prompt',return_value=True), patch('interactive.menu',return_value='a') as menu:
            root=Path(d)
            with patch.dict(os.environ,{'FORGE_SAVE_PERMISSIONS':'1','FORGE_UNATTENDED':'0'}): executor_launch(root,'a',{},set())
            with patch.dict(os.environ,{'FORGE_UNATTENDED':'1'}):
                name,env=executor_launch(root,'a',{},set()); check_artifact_permissions(root,env,name,[root/'report.md'])
                executor_launch(root,'a',{'executorBashAllow':['make test']},set())
            menu.assert_not_called()
    def test_no_interactive_input(self):
        import interactive
        with patch.dict(os.environ,{'FORGE_UNATTENDED':'1'}):
            self.assertFalse(interactive.can_prompt())
            for fn,args in [(interactive.read_prompt,('x',)),(interactive.menu,('x',[])),(interactive.edit_text,('x',))]:
                with self.assertRaises(ValueError): fn(*args)
    def test_artifact_denial(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); env={'OPENCODE_CONFIG_CONTENT':json.dumps({'agent':{'a':{'permission':{'edit':{'*':'allow','report.md':'deny'}}}}})}
            with self.assertRaisesRegex(ValueError,'report.md'): check_artifact_permissions(root,env,'a',[root/'report.md'])
