import os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from forge import launch
from engine import project_root
class LaunchTests(unittest.TestCase):
    def setUp(self):
        self.old=Path.cwd(); self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.addCleanup(os.chdir,self.old)
    def test_directory_prompt(self):
        with patch('forge.main',return_value=0) as main:
            launch([self.tmp.name,'--prompt','Fix build']); main.assert_called_once_with(['--task','Fix build']); self.assertEqual(project_root(),Path(self.tmp.name).resolve())
    def test_directory_interactive(self):
        with patch('forge.sys.stdin.isatty',return_value=True),patch('interactive.shell',return_value=0) as shell,patch('project_setup.locked_wizard',return_value=True):
            launch(['-C',self.tmp.name]); shell.assert_called_once(); self.assertEqual(Path.cwd(),Path(self.tmp.name).resolve())
    def test_legacy(self):
        with patch('forge.main',return_value=0) as main:
            launch(['Fix build']); main.assert_called_once_with(['Fix build'])
    def test_missing(self):
        with self.assertRaises(SystemExit): launch([self.tmp.name+'/missing'])
    def test_continue(self):
        with patch('forge.main',return_value=0) as main:
            launch([self.tmp.name,'--continue']); main.assert_called_once_with(['resume','--latest'])
    def test_resume_alias(self):
        with patch('forge.main',return_value=0) as main:
            launch([self.tmp.name,'--resume']); main.assert_called_once_with(['resume'])
