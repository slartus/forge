import io, os, unittest
from unittest.mock import patch
from terminal_ui import emit, Live
class TTY(io.StringIO):
    def isatty(self): return True
class TerminalTest(unittest.TestCase):
    def test_color(self):
        out=TTY()
        with patch.dict(os.environ, {'TERM':'xterm'},clear=True): emit('[01] ACCEPTED',file=out)
        self.assertIn('\x1b[32m',out.getvalue())
    def test_no_color(self):
        out=TTY()
        with patch.dict(os.environ, {'NO_COLOR':'1'},clear=True): emit('[01] ACCEPTED',file=out)
        self.assertEqual(out.getvalue(),'[01] ACCEPTED\n')
    def test_pipe(self):
        out=io.StringIO(); emit('[01] ACCEPTED',file=out)
        self.assertEqual(out.getvalue(),'[01] ACCEPTED\n')
    def test_live_cleanup(self):
        out=TTY()
        with patch.dict(os.environ, {'TERM':'xterm'},clear=True),patch('sys.stdout',out):
            live=Live(); live.update('Waiting'); live.clear()
        self.assertTrue(out.getvalue().endswith('\r\x1b[2K'))

    def test_spinner_changes(self):
        out=TTY()
        with patch.dict(os.environ, {'TERM':'xterm'},clear=True),patch('sys.stdout',out):
            live=Live(); live.update('Running'); live.update('Running'); live.clear()
        self.assertIn('| Running',out.getvalue()); self.assertIn('/ Running',out.getvalue())
    def test_wait_cleanup(self):
        from terminal_ui import wait
        out=TTY()
        with patch.dict(os.environ, {'TERM':'xterm'},clear=True),patch('sys.stdout',out):
            wait(.03,'Quota wait')
        self.assertIn('Quota wait',out.getvalue()); self.assertTrue(out.getvalue().endswith('\r\x1b[2K'))
    def test_wait_plain(self):
        from terminal_ui import wait
        out=io.StringIO()
        with patch('sys.stdout',out): wait(.01,'Retry')
        self.assertIn('no input required',out.getvalue()); self.assertNotIn('\x1b',out.getvalue())

    def test_busy_animates_and_cleans_on_interrupt(self):
        import time
        from terminal_ui import busy
        out=TTY()
        with patch.dict(os.environ, {'TERM':'xterm'},clear=True),patch('sys.stdout',out):
            with self.assertRaises(KeyboardInterrupt):
                with busy('Discovering available OpenCode models'):
                    time.sleep(.45)
                    raise KeyboardInterrupt
        self.assertIn('| Discovering',out.getvalue())
        self.assertIn('/ Discovering',out.getvalue())
        self.assertTrue(out.getvalue().endswith('\r\x1b[2K'))

    def test_busy_plain(self):
        from terminal_ui import busy
        out=io.StringIO()
        with patch('sys.stdout',out):
            with busy('Preparing Git checkpoint'): pass
        self.assertIn('no input required',out.getvalue())
        self.assertNotIn('\x1b',out.getvalue())
