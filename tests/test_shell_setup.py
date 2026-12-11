import tempfile, unittest
from pathlib import Path
from shell_setup import configure, profiles, LINE
class ShellSetupTests(unittest.TestCase):
    def test_idempotent(self):
        with tempfile.TemporaryDirectory() as d:
            h=Path(d); p=h/'.zshrc'; p.write_text('existing\n'); configure(h,'zsh'); first=p.read_text(); configure(h,'zsh'); self.assertEqual(first,p.read_text()); self.assertTrue(first.startswith('existing\n')); self.assertTrue((h/'.zprofile').exists())
    def test_existing(self):
        with tempfile.TemporaryDirectory() as d:
            h=Path(d); p=h/'.zshrc'; p.write_text(LINE+'\n'); configure(h,'zsh'); self.assertEqual(p.read_text(),LINE+'\n')
    def test_bash_existing_login(self):
        with tempfile.TemporaryDirectory() as d:
            h=Path(d); (h/'.profile').touch(); self.assertEqual(profiles(h,'bash')[1],h/'.profile')
