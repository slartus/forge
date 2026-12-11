import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from agent_policy import executor_probe

class ExecutorProbeTests(unittest.TestCase):
    def run_case(self, failure=None):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); attempt=root/'attempt'; attempt.mkdir(); (root/'build').mkdir()
            env={'OPENCODE_CONFIG_CONTENT':json.dumps({'agent':{'forge-executor':{'permission':{'edit':{'*':'allow','build/*':'deny'}}}}})}
            def run(cmd, **kw):
                self.assertEqual(kw['cwd'], root.resolve())
                self.assertEqual(kw['env']['OPENCODE_CONFIG_CONTENT'], env['OPENCODE_CONFIG_CONTENT'])
                source=next(kw['cwd'].glob('forge-permission-probe-*')); before=source.read_text(); token=before.removeprefix('before-')
                events=[]
                def event(tool,p,status):
                    events.append({'type':'tool_use','part':{'tool':tool,'state':{'status':status,'input':{'filePath':str(p)},'error':'permission denied' if status=='error' else ''}}})
                if failure!='edit': source.write_text('after-'+token); event('edit',source,'completed')
                for name in ('report.md','verdict.json'):
                    p=attempt.resolve()/name
                    if failure!=name: p.write_text(token); event('write',p,'completed')
                forbidden=source.parent/'build'/source.name
                if failure=='deny': forbidden.write_text(token); event('write',forbidden,'completed')
                else: event('write',forbidden,'error')
                kw['stdout'].write(('\n'.join(map(json.dumps,events))).encode())
                return SimpleNamespace(returncode=0)
            with patch('subprocess.run',side_effect=run):
                if failure:
                    with self.assertRaises(ValueError): executor_probe(root,'forge-executor',env,'model',attempt)
                else: executor_probe(root,'forge-executor',env,'model',attempt)
            self.assertFalse(list(root.glob('forge-permission-probe-*')))
            self.assertFalse(list((root/'build').iterdir()))
            self.assertFalse((attempt/'report.md').exists()); self.assertFalse((attempt/'verdict.json').exists())
    def test_success(self): self.run_case()
    def test_edit_denied(self): self.run_case('edit')
    def test_artifact_missing(self): self.run_case('verdict.json')
    def test_protected_write_allowed(self): self.run_case('deny')
