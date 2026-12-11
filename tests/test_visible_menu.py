import io, unittest
from contextlib import redirect_stdout
from unittest.mock import patch
from interactive import menu

class VisibleMenuTest(unittest.TestCase):
    def test_explicit_choice(self):
        out=io.StringIO()
        with patch('interactive.sys.stdin.isatty',return_value=True), patch('builtins.input',side_effect=['','bad','A']), patch('interactive._menu_app') as app, redirect_stdout(out):
            self.assertEqual(menu('Plan',[('a','Approve'),('q','Exit')]),'a')
            app.assert_not_called()
        self.assertIn('[A] Approve',out.getvalue())
        self.assertIn('[Q] Exit',out.getvalue())
        self.assertIn('Enter не подтверждает',out.getvalue())
    def test_interrupt(self):
        with patch('interactive.sys.stdin.isatty',return_value=True), patch('builtins.input',side_effect=KeyboardInterrupt), redirect_stdout(io.StringIO()):
            self.assertEqual(menu('Plan',[('a','Approve'),('q','Exit')]),'q')
