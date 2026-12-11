import unittest
from interactive import _menu_app
class InlineMenuTest(unittest.TestCase):
    def run_keys(self, keys):
        from prompt_toolkit.input import create_pipe_input
        from prompt_toolkit.output import DummyOutput
        with create_pipe_input() as inp:
            app = _menu_app('Plan', [('v','View'),('f','Feedback'),('a','Approve')], input=inp, output=DummyOutput())
            self.assertFalse(app.full_screen)
            self.assertTrue(app.erase_when_done)
            inp.send_text(keys)
            return app.run()
    def test_arrow(self): self.assertEqual(self.run_keys('\x1b[B\r'), 'f')
    def test_shortcut(self): self.assertEqual(self.run_keys('F'), 'f')
    def test_cancel(self): self.assertEqual(self.run_keys('\x03'), 'q')
