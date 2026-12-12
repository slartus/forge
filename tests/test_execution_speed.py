import json
import os
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch, Mock

import agent_policy
import engine
from optimization import LaunchSpacing, Progress, recovery_mode


class ExecutionSpeed(unittest.TestCase):
    def test_spacing(self):
        clock = LaunchSpacing()
        wait = Mock()
        with patch('optimization.time.monotonic', side_effect=[0, 0, 30, 30, 35, 50]):
            for _ in range(3):
                clock.before(20, wait)
        wait.assert_called_once_with(15, 'Rate limit spacing')

    def test_context_after_compression(self):
        with tempfile.TemporaryDirectory() as d:
            log = Path(d)/'events'
            log.write_text(''.join(json.dumps(dict(type='step_finish', part=dict(
                tokens=dict(input=100, cache=dict(read=x)))))+'\n' for x in [110000, 5000]))
            metrics = engine.read_metrics(log)
        self.assertEqual(metrics['peakInputEstimate'], 110100)
        limits = engine.DEFAULTS['recovery']
        self.assertEqual(recovery_mode(metrics, 'example', limits, '', 0), 'continue')
        self.assertEqual(recovery_mode(metrics, None, limits, '', 0), 'fresh')
        self.assertEqual(recovery_mode(metrics, 'example', limits, 'generation_length', 2), 'fresh')

    def test_progress(self):
        index = Progress()
        for tool in ['read', 'read', 'edit', 'read', 'compress']:
            index.feed(dict(type='tool_use', part=dict(tool=tool, state=dict(
                status='completed', input=dict(filePath='sample', command='private')))))
        self.assertEqual(index.repeated, 1)
        self.assertEqual(index.changed, ['sample'])
        self.assertNotIn('private', str(index.snapshot()))
        for i in range(40):
            self.assertEqual(index.feed({'type':'step_finish'}), i == 39)

    def test_cache_identity(self):
        with tempfile.TemporaryDirectory() as d, patch('shutil.which', return_value=sys.executable):
            root = Path(d)
            config = {'agent':{'demo':{'permission':{'edit':{'*':'allow'}}}}}
            env = {'OPENCODE_CONFIG_CONTENT':json.dumps(config)}
            with patch('agent_policy.read_effective_config', return_value=config):
                key = lambda: agent_policy.executor_probe_key(root, 'demo', env, 'demo/model')
                original = key()
                self.assertEqual(original, key())
                (root/'build').mkdir()
                self.assertNotEqual(original, key())
                config['agent']['demo']['permission']['edit']['*'] = 'deny'
                with self.assertRaises(ValueError):
                    key()

    def test_repair_then_independent_review(self):
        self.run_cycle(repair=True)

    def test_continue_after_compression_then_review(self):
        self.run_cycle(repair=False)

    def run_cycle(self, repair):
        with ExitStack() as stack:
            root = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
            plan = root/'plan'
            (plan/'steps').mkdir(parents=True)
            (plan/'steps/01-step.md').write_text('Example')
            (plan/'PROGRESS.md').write_text('| 01 | PENDING |')
            (plan/'PROJECT_RULES.md').write_text('Example')
            (root/'settings.json').write_text(json.dumps({'projectRules':{'reloadBetweenSteps':False}}))
            stack.enter_context(patch.dict(os.environ, {}))
            def mock(name, **kwargs):
                return stack.enter_context(patch(name, **kwargs))
            mock('sys.argv', new=['engine','run','--once','--planning','--plan','plan',
                 '--model','demo/model','--review-model','demo/model','--config',str(root/'settings.json')])
            mock('engine.project_root', return_value=root)
            mock('engine.has_git', return_value=False)
            mock('engine.notify')
            mock('engine.shutil.which', return_value=sys.executable)
            mock('engine.subprocess.run', return_value=Mock(returncode=0, stdout='demo/model'))
            mock('orchestration.verify_workspace')
            mock('agent_policy.probe')
            mock('agent_policy.verify_registered')
            mock('agent_policy.read_effective_config', return_value={'agent':{}})
            policy = {'*':'allow','edit':{'*':'allow'}}
            env = {'OPENCODE_CONFIG_CONTENT':json.dumps({'agent':{'demo':{'permission':policy}}})}
            mock('agent_policy.scoped_agent', return_value=('demo',env))
            launches = []
            def run(cmd, cwd, log, timeout, idle, context, launch_env, **kw):
                launches.append(log.parent.name.split('-')[0])
                log.write_text('')
                if not repair and len(launches) == 1:
                    log.write_text(''.join(json.dumps(dict(type='step_finish', part=dict(
                        tokens=dict(input=x))))+'\n' for x in [110000, 90000]))
                    (log.parent/'report.md').write_text('draft')
                    return 0, 'example', ''
                if not repair and len(launches) == 2:
                    self.assertEqual(cmd[cmd.index('--session')+1], 'example')
                    index = log.parent/'output-1.progress.json'
                    self.assertTrue(index.is_file())
                    self.assertIn(str(index), cmd[-1])
                    self.assertIn(str(log.parent/'report-before-2.md'), cmd[-1])
                if repair and len(launches) == 2:
                    original = log.parent/'report-before-2.md'
                    self.assertIn(str(original), cmd[-1])
                    self.assertEqual(original.read_text(), 'evidence')
                    with self.assertRaises(ValueError):
                        agent_policy.check_artifact_permissions(root, launch_env, 'forge-artifact-repair', [root/'code'])
                    self.assertNotIn('--session', cmd)
                (log.parent/'report.md').write_text('evidence' if len(launches)==1 else 'PROJECT_RULES evidence')
                status = 'APPROVED' if launches[-1]=='reviewer' else 'DONE'
                (log.parent/'verdict.json').write_text(json.dumps(dict(status=status, summary='example')))
                return 0,'example',''
            mock('engine.run_process', side_effect=run)
            self.assertEqual(engine.main(), 0)
            self.assertEqual(launches, ['executor','executor','reviewer'])
