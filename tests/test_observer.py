import tempfile, unittest, fcntl, io, json
from pathlib import Path
from unittest.mock import patch
from forge import main
from terminal_ui import Live, emit
from test_terminal_ui import TTY

class ObserverTest(unittest.TestCase):
    def test_status_during_exclusive_lock_and_planning(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); base=root/'.forge'; task=base/'task-123'; plan=task/'planning/run'; (plan/'runs').mkdir(parents=True); (plan/'steps').mkdir(); (plan/'steps/01-step.md').touch(); (task/'TASK.md').touch(); (plan/'runs/state.json').write_text(json.dumps({'accepted':[],'current':{'step':'01','status':'RUNNING'}}))
            with (base/'project.lock').open('a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                with patch('forge.project_root',return_value=root),patch('sys.stdout',new_callable=io.StringIO) as out:
                    self.assertEqual(main(['status']),0); self.assertIn('planning',out.getvalue()); self.assertIn('RUNNING',out.getvalue()); self.assertEqual(main(['stats']),0); self.assertEqual(main(['report']),0)
                    with self.assertRaisesRegex(ValueError,'Project is busy'): main(['resume','123'])
    def test_live_restored_after_message(self):
        with patch('sys.stdout',new_callable=TTY) as out,patch.dict('os.environ',{'TERM':'xterm'},clear=True):
            live=Live(); live.update('Running'); emit('message'); self.assertTrue(out.getvalue().endswith('Running\x1b[0m')); live.clear()
