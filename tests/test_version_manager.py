import tempfile, unittest
from pathlib import Path
from version_manager import select, valid
class Versions(unittest.TestCase):
    def test_switch_preserves_running_release(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for v in ('1.10.7','1.10.8'):
                p=root/'versions'/v; (p/'venv/bin').mkdir(parents=True)
                for f in ('forge.py','READY','venv/bin/python'): (p/f).touch()
            select(root,'1.10.7'); pinned=(root/'current').resolve()
            select(root,'1.10.8'); self.assertEqual(pinned.name,'1.10.7'); self.assertTrue((pinned/'forge.py').exists())
            select(root,'1.10.7'); self.assertEqual((root/'current').resolve(),pinned)
    def test_invalid_release_preserves_pointer(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'current').symlink_to('old')
            with self.assertRaises(ValueError): select(root,'../bad')
            self.assertEqual((root/'current').readlink(),Path('old'))
