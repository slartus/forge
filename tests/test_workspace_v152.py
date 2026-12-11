import tempfile, unittest, subprocess
from pathlib import Path
from workspace_bootstrap import create
class RealWorkspace(unittest.TestCase):
    def test_missing_script_and_resume(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'repo'; root.mkdir()
            def git(*args): subprocess.check_call(['git',*args],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            git('init','-b','task/ABC-1-part1'); git('config','user.email','test@example.org'); git('config','user.name','Test'); git('remote','add','origin','https://example.org/repo'); git('commit','--allow-empty','-m','base')
            task=root/'.forge/task'; task.mkdir(parents=True); (task/'TASK.md').write_text('Read Spec.md'); (root/'Spec.md').write_text('input')
            agent=root/'.opencode/agents/worktree-bootstrap.md'; agent.parent.mkdir(parents=True); agent.write_text('mode: subagent\nRun ../missing/bootstrap.sh')
            (task/'WORKSPACE_BOOTSTRAP.json').write_text('{"target":"'+str(root.parent/'ABC-1-part2')+'","branch":"task/ABC-1-part2","commit":"old"}')
            answers=iter(['y','','','','y','y']); target=create(root,task,lambda _:next(answers))
            self.assertEqual((target/'Spec.md').read_text(),'input'); self.assertTrue((target/'.forge/task/WORKSPACE.json').exists()); self.assertTrue((task/'WORKSPACE_REDIRECT.json').exists())
            self.assertTrue((target/'.opencode/agents/worktree-bootstrap.md').exists())
