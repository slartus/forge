import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch, Mock

import engine
import evidence
import forge
import project_rules
import quality_gates as gates
from quality_discovery import changed


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.plan = self.root/'.forge/sample'
        (self.plan/'steps').mkdir(parents=True)
        self.step = self.plan/'steps/01-step.md'
        self.step.write_text('# Result\n- check lib/example')
        forge.progress(self.plan/'PROGRESS.md', 1)
        self.git('init', '-q')

    def git(self, *args):
        return subprocess.check_output(['git', *args], cwd=self.root)

    def test_committed_rename_and_preexisting_edits(self):
        (self.root/'old').write_text('test')
        (self.root/'user').write_text('modified')
        before = evidence.snapshot(self.root, self.plan/'runs')
        (self.root/'old').rename(self.root/'new')
        self.git('add', 'new', 'user')
        self.git('-c','user.name=Example','-c','user.email=test@example.invalid','commit','-qm','sample')
        after = evidence.snapshot(self.root, self.plan/'runs')
        self.assertEqual(changed(self.root), [])
        self.assertEqual(changed(self.root, before, after), ['new', 'old'])

    def test_missing_and_skipped(self):
        path = self.root/'result'
        for rows in ([], [dict(id='x', required=True, status='NOT_APPLICABLE')],
                     [dict(id='x', required=True, status='PASSED')]):
            path.write_text(json.dumps(rows))
            with self.assertRaises(ValueError):
                gates.verify_results([dict(id='x')], rows, path)

    def test_registry(self):
        for name in ('AGENTS.md', 'lib/AGENTS.md', '.opencode/skills/sample/SKILL.md'):
            path = self.root/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('mandatory')
        entries = project_rules.discover(self.root, dict(project_rules.DEFAULT_RULES, includeGlobal=False))
        path = self.plan/'PROJECT_RULES.md'
        project_rules.publish_registry(path, entries)
        self.assertIn('lib/AGENTS.md', path.read_text())
        self.assertIn('SKILL.md', (self.plan/'CONDITIONAL_RULES.md').read_text())
        self.assertNotIn('SKILL.md', path.read_text())
        self.assertEqual(project_rules.inventory(entries)['project']['files'], 2)

    def cycle(self, incomplete=False, fail=False, revision=False, multi=False, denial=False, interrupt=False, misplaced=False, review_retry=None, normal=False, repeat=False, change=False, registry=None):
        def mock(name, **kwargs):
            return self.stack.enter_context(patch(name, **kwargs))
        self.stack.enter_context(patch.dict(os.environ, {}))
        config = self.plan/'cfg'
        config.write_text(json.dumps(dict(projectRules=dict(includeGlobal=False), qualityGates=dict(
            checks=[dict(id='check', changedPaths=['code'], argv=[sys.executable,'-c','exit(1)' if fail else 'pass'])]))))
        if registry:
            settings = json.loads(config.read_text())
            settings['qualityGates']['gradleDiscovery'] = registry
            config.write_text(json.dumps(settings))
        if multi:
            (self.plan/'steps/02-step.md').write_text('# Second result')
            (self.plan/'steps/03-step.md').write_text('# Final integration verification')
            forge.progress(self.plan/'PROGRESS.md',3)
        mock('sys.argv', new=['engine','run',*([] if multi else ['--once']),'--plan',str(self.plan),'--max-reviews','2',
                              '--config',str(config),'--model','demo/model','--review-model','demo/model'])
        mock('engine.project_root', return_value=self.root)
        mock('engine.notify')
        mock('engine.shutil.which', return_value=sys.executable)
        mock('orchestration.verify_workspace')
        mock('agent_policy.probe')
        mock('agent_policy.executor_probe')
        mock('agent_policy.executor_probe_key', return_value=None)
        mock('agent_policy.verify_registered')
        mock('agent_policy.read_effective_config', return_value={'agent':{}})
        policy = {'*':'allow','edit':{'*':'allow'}}
        env = {'OPENCODE_CONFIG_CONTENT':json.dumps({'agent':{'demo':{'permission':policy}}})}
        for fn in ('scoped_agent','executor_launch'):
            mock('agent_policy.'+fn, return_value=('demo',env))
        original = subprocess.run
        def dispatch(args, **kw):
            return Mock(stdout='demo/model', returncode=0) if args[0]=='opencode' else original(args, **kw)
        mock('engine.subprocess.run', side_effect=dispatch)
        calls = self.launches = []
        def run(cmd, cwd, log, *args, **kw):
            role = log.parent.name.split('-')[0]
            if 'forge-artifact-repair' in cmd:
                role = 'repair'
            calls.append(role)
            log.write_text('')
            if len(calls) == 1:
                (cwd/'code').write_text('done')
                if misplaced:
                    folder = cwd / log.parent.relative_to(self.plan)
                    folder.mkdir(parents=True)
                    with log.open('w') as stream:
                        for name, text in [('report.md', 'PROJECT_RULES proof'),
                                           ('verdict.json', '{"status":"DONE","summary":"ok"}')]:
                            path = folder / name
                            path.write_text(text)
                            state = dict(status='completed', input=dict(filePath=str(path), content=text))
                            event = dict(type='tool_use', sessionID='sample', part=dict(tool='write', state=state))
                            stream.write(json.dumps(event) + '\n')
                    return 0, 'sample', ''
                if denial:
                    return 1, 'sample', 'PERMISSION_DENIED: edit'
                if interrupt:
                    raise KeyboardInterrupt
                if multi:
                    self.git('add','code')
                    self.git('-c','user.name=Example','-c','user.email=test@example.invalid','commit','-qm','example')
                if not normal:
                    return 0,'sample','generation_length'
            if multi and log.parent.parent.name=='03' and role=='repair':
                (self.plan/'FINAL_REPORT.md').write_text('Results')
            if role == 'reviewer' and review_retry is not None and calls.count(role) == 1:
                if review_retry:
                    (log.parent/'report.md').write_text(review_retry)
                log.with_suffix('.progress.json').write_text('{}')
                return 0, 'sample', 'generation_length'
            status = 'APPROVED' if role=='reviewer' else 'DONE'
            if role=='reviewer' and revision and calls.count(role)==1:
                status = 'CHANGES_REQUESTED'
            if role=='repair' and incomplete:
                status = 'BLOCKED'
            (log.parent/'report.md').write_text('PROJECT_RULES evidence')
            (log.parent/'verdict.json').write_text(json.dumps(dict(status=status, summary='INCOMPLETE: test' if status=='BLOCKED' else 'ok')))
            return 0,'sample',''
        mock('engine.run_process', side_effect=run)
        self.first_result = engine.main()
        self.assertEqual(self.first_result, 1 if fail or denial or interrupt else 0)
        if interrupt:
            self.assertEqual(engine.main(),0)
        if repeat:
            self.assertEqual(engine.main(),0)
        if change:
            cfg = json.loads(config.read_text())
            cfg['qualityGates']['requireFinalValidator'] = True
            config.write_text(json.dumps(cfg))
            try:
                self.config_resume = engine.main()
            except ValueError as exc:
                if 'Quality requirements changed' not in str(exc):
                    raise
                self.config_resume = 'invalidated'
        self.assertEqual((self.root/'code').read_text(), 'done')
        return calls

    def test_config_resume(self):
        self.assertEqual(self.cycle(normal=True,repeat=True,change=True), ['executor','reviewer'])
        self.assertEqual(self.config_resume,'invalidated')

    def test_reviewer_retry_without_draft(self):
        self.assertEqual(self.cycle(review_retry=''), ['executor','repair','reviewer','reviewer'])
        prompt = next(self.plan.glob('runs/01/reviewer-*/launch-2-prompt.md')).read_text()
        self.assertIn('не оставила черновика', prompt)
        self.assertIn('Не читай этот файл до первой записи', prompt)
        self.assertNotIn('report-before-', prompt)

    def test_reviewer_retry_with_draft(self):
        self.cycle(review_retry='partial findings')
        prompt = next(self.plan.glob('runs/01/reviewer-*/launch-2-prompt.md'))
        draft = prompt.parent/'report-before-2.md'
        self.assertEqual(draft.read_text(), 'partial findings')
        self.assertIn(str(draft), prompt.read_text())
        self.assertNotIn('не оставила черновика', prompt.read_text())

    def test_misplaced_artifacts_still_require_review(self):
        self.assertEqual(self.cycle(misplaced=True), ['executor', 'reviewer'])
        metrics = next(self.plan.glob('runs/01/executor-*/metrics-1.json'))
        self.assertCountEqual(json.loads(metrics.read_text())['relocatedArtifacts'], ['report.md', 'verdict.json'])
        self.assertFalse(list((self.root/'runs').rglob('report.md')))

    def test_repair_and_receipt(self):
        self.assertEqual(self.cycle(), ['executor','repair','reviewer'])
        next(self.plan.glob('runs/01/quality-*/QUALITY_GATES.json')).write_text('[]')
        with self.assertRaisesRegex(ValueError, 'quality evidence'):
            engine.main()

    def test_incomplete(self):
        self.assertEqual(self.cycle(incomplete=True), ['executor','repair','executor','reviewer'])

    def test_gate_failure(self):
        self.assertNotIn('reviewer', self.cycle(fail=True))

    def test_revision(self):
        self.assertEqual(self.cycle(revision=True), ['executor','repair','reviewer','executor','reviewer'])
        bundles = [json.loads(p.read_text()) for p in self.plan.glob('runs/01/evidence-*.json')]
        self.assertTrue(any('sinceReview' in b and b['feedback'] and b['checks'] for b in bundles))

    def test_reports(self):
        path = self.root/'result.json'
        check = dict(id='sample', jsonReport=path.name)
        path.write_text('{"passed":true}')
        for i, (script, status) in enumerate([('pass','FAILED'),
                ('import json; json.dump({"passed":False}, open("result.json","w"))','FAILED'),
                ('import json; json.dump({"passed":True}, open("result.json","w"))','PASSED')]):
            check['argv'] = [sys.executable,'-c',script]
            cfg = gates.validate(dict(mode='auto', checks=[check]))
            _, rows = gates.run(cfg, self.root, self.plan/str(i), '01', True)
            self.assertEqual(rows[0]['status'], status)

    def test_mutation(self):
        cfg = dict(mode='auto', checks=[dict(id='bad', argv=[sys.executable,'-c','open("code","w").close()'])])
        with self.assertRaisesRegex(ValueError, 'Validator changed'):
            gates.run(cfg, self.root, self.plan/'test', '01', True,
                      snapshot=lambda: evidence.snapshot(self.root, self.plan/'runs'))
        self.assertTrue((self.root/'code').exists())

    def test_batch_and_scope(self):
        from quality_discovery import catalog, effective
        for module in ('one','two'):
            (self.root/module).mkdir()
            (self.root/module/'build.gradle').touch()
        registry = catalog(self.root, 'one:test - Tests\ntwo:test - Tests')
        cfg = dict(mode='auto', gradleDiscovery=registry, checks=[
            dict(id='limited', stage='step', steps=['02'], argv=['./gradlew',':one:test']),
            dict(id='optional', stage='step', required=False, argv=['./gradlew',':two:test'])])
        paths = ['one/src/main/A.java','two/src/main/B.java']
        result, _ = effective(cfg, self.root, paths, False)
        self.assertEqual(len(result['checks']), 4)
        result, _ = effective(dict(cfg,batchGradle=True), self.root, paths, False)
        self.assertEqual(result['checks'][-1]['argv'], ['./gradlew',':one:test',':two:test'])

    def test_probe_scope(self):
        import agent_policy
        cfg = {'agent':{'demo':{'permission':{'edit':{'*':'allow','locked':'deny'}}}}}
        env = {'OPENCODE_CONFIG_CONTENT':json.dumps(cfg)}
        with patch('agent_policy.read_effective_config',return_value=cfg), patch('shutil.which',return_value=sys.executable):
            def key(scope):
                return agent_policy.executor_probe_key(self.root,'demo',env,'demo/model',self.plan/scope)
            original = key('one')
            self.assertNotEqual(original,key('two'))
            (self.root/'opencode.jsonc').write_text('{}')
            self.assertNotEqual(original,key('one'))

    def test_anonymous(self):
        import io
        (self.plan/'TASK.md').touch()
        folder = self.plan/'runs/01/example'
        folder.mkdir(parents=True)
        (folder/'metrics-1.json').write_text(json.dumps(dict(role='executor',requestedModel='private',
            classification='private',session='private',tokens=dict(private=1,input=8),promptBytes=42,
            finishReason='private',step='private',launch=2, durationSeconds=2,recoveryMode='repair')))
        with patch('forge.project_root',return_value=self.root), patch('sys.stdout',new_callable=io.StringIO) as out:
            self.assertEqual(forge.main(['stats','--anonymous']),0)
            self.assertNotIn('private',out.getvalue())
            profile = json.loads(out.getvalue())
            self.assertEqual(profile['recoveryAgentSeconds'],2)
            self.assertEqual(profile['launches'][0]['tokens'],{'input':8})

    def test_pressure_and_intervals(self):
        from optimization import Progress, recovery_mode
        progress = Progress(2)
        for start in (1000,1500):
            progress.feed(dict(type='tool_use',part=dict(tool='bash',state=dict(status='completed',
                input=dict(command='private'), time=dict(start=start,end=start+1000)))))
        self.assertEqual(progress.tool_seconds(),1.5)
        self.assertNotIn('private',json.dumps(progress.snapshot()))
        self.assertFalse(progress.feed(dict(type='step_finish')))
        self.assertTrue(progress.feed(dict(type='step_finish')))
        self.assertEqual(progress.repeated_commands,1)
        limits = dict(engine.DEFAULTS['recovery'],stalledIterations=2,repeatThreshold=1)
        self.assertEqual(recovery_mode(progress.snapshot(),'session',limits,'generation_length',1),'fresh')
        progress.feed(dict(type='tool_use',part=dict(tool='edit',state=dict(status='completed'))))
        self.assertEqual(recovery_mode(progress.snapshot(),'session',limits,'generation_length',1),'continue')

    def test_initial_and_peak(self):
        path = self.plan/'events'
        path.write_text(''.join(json.dumps(dict(type='step_finish',part=dict(tokens=dict(
            input=n,cache=dict(read=100)))))+'\n' for n in (10,30,20)))
        row = engine.read_metrics(path)
        self.assertEqual((row['initialInputEstimate'],row['peakInputEstimate']), (110,130))

    def test_formal_repair(self):
        verdict, report = self.plan/'verdict', self.plan/'report'
        report.write_text('evidence')
        for status in ('DONE','BLOCKED','APPROVED'):
            payload = dict(status=status, summary='original')
            verdict.write_text('```json\n'+json.dumps(payload)+'\n```')
            result, errors = engine.artifact_check(verdict,report,'executor')
            self.assertEqual(result,payload)
            if status == 'APPROVED':
                self.assertTrue(errors)
            else:
                self.assertFalse(errors)
                self.assertEqual(json.loads(verdict.read_text()),payload)

    def test_denial(self):
        self.assertEqual(self.cycle(denial=True), ['executor'])

    def test_resume(self):
        self.assertEqual(self.cycle(interrupt=True), ['executor','executor','reviewer'])

    def test_full_task(self):
        self.assertEqual(self.cycle(multi=True), ['executor','repair','reviewer','executor','reviewer',
                                                  'executor','repair','reviewer'])
        state = json.loads((self.plan/'runs/state.json').read_text())
        self.assertEqual(state['accepted'], ['01','02','03'])
        result = next(self.plan.glob('runs/03/quality-*/QUALITY_GATES.json'))
        self.assertEqual(json.loads(result.read_text())[0]['status'],'PASSED')

    def test_repair_read_denial(self):
        from agent_policy import repair_environment
        original = dict(permission={'*':'allow','edit':{'*':'allow'}})
        env = dict(OPENCODE_CONFIG_CONTENT=json.dumps(dict(agent=dict(demo=original))))
        with patch('agent_policy.verify_registered'), patch('agent_policy.read_effective_config',
                return_value=dict(agent={}, permission=dict(read={'restricted/*':'deny'}))):
            name, scoped = repair_environment(self.root,'demo',env,[self.plan/'report'])
        policy = json.loads(scoped['OPENCODE_CONFIG_CONTENT'])['agent'][name]['permission']
        self.assertEqual(policy['read']['restricted/*'],'deny')
        self.assertEqual(policy['edit']['*'],'deny')
        self.assertEqual(policy['bash']['*'],'deny')

    def test_require_final_validator(self):
        for checks in ([], [dict(id='manual',required=False)],
                       [dict(id='skip',changedPaths=['unrelated/*'],argv=['unused'])]):
            cfg = gates.validate(dict(mode='auto',checks=checks,requireFinalValidator=True))
            snapshot = lambda: evidence.snapshot(self.root,self.plan/'runs')
            with self.assertRaisesRegex(ValueError,'No required final validator'):
                gates.run_stage(cfg,self.root,self.plan/str(len(list(self.plan.iterdir()))),'01',True,snapshot(),snapshot)

    def test_quality_status(self):
        import quality_cli
        import io
        folder = self.plan/'runs/02/quality-example'
        folder.mkdir(parents=True)
        (folder/'QUALITY_GATES.json').write_text('[{"id":"sample"}]')
        with patch('interactive.config',return_value=(None,engine.DEFAULTS)), patch('sys.stdout',new_callable=io.StringIO) as out:
            quality_cli.cli(self.root,['status'])
            self.assertIn('sample',out.getvalue())
            quality_cli.cli(self.root,['add','check','--command','example','--json-report','out.json'])
            config = json.loads((self.root/'.forge/engine/config.json').read_text())
            self.assertEqual(config['qualityGates']['checks'][0]['jsonReport'],'out.json')

    def test_continuation_keeps_all_items(self):
        self.step.write_text('# Result\n- [x] first\n- [ ] second')
        path = evidence.continuation(self.plan,1,self.step,self.plan/'progress',None)
        self.assertEqual(json.loads(path.read_text())['unverifiedItemLines'],[2,3])

    def test_explicit_dependents(self):
        from quality_discovery import select
        registry = dict(fingerprint='example', modules={k:dict(test=':'+k+':test') for k in ('a','b','c')})
        edges = dict(a=['b'],b=['a','c'])
        cfg = gates.validate(dict(mode='auto',checks=[],gradleDiscovery=registry,dependentModules=edges))
        checks, gaps = select(registry,['a/src/main/Example.java'],dependents=cfg['dependentModules'])
        self.assertEqual(len(checks),3)
        self.assertFalse(gaps)
        with self.assertRaises(ValueError):
            gates.validate(dict(cfg,dependentModules=dict(a=['missing'])))

    def test_bare_acknowledgement_is_insufficient(self):
        report = self.plan/'report'
        report.write_text('Some text\n## PROJECT_RULES\n')
        self.assertFalse(project_rules.acknowledged(report))
        report.write_text('## PROJECT_RULES\n- AGENTS.md')
        self.assertTrue(project_rules.acknowledged(report))

    def test_combined_validation_uses_final_fixer_result(self):
        cfg = gates.validate(dict(mode='auto',checks=[
            dict(id='step',stage='step',argv=[sys.executable,'-c','assert open("code").read()=="final"']),
            dict(id='fix',kind='fixer',argv=[sys.executable,'-c','open("code","w").write("final")']),
            dict(id='final',argv=[sys.executable,'-c','assert open("code").read()=="final"'])]))
        snapshot = lambda: evidence.snapshot(self.root,self.plan/'runs')
        before = snapshot()
        seen = []
        for final, phase, fixer in gates.phases(cfg,'01',[False,True]):
            path,rows,expected,gaps,tree = gates.run_stage(
                phase,self.root,self.plan/str(len(seen)),'01',final,before,snapshot)
            self.assertFalse(gates.failures(rows))
            self.assertEqual(tree,snapshot())
            seen.extend(r['id'] for r in rows)
        self.assertEqual(seen,['fix','step','final'])

    def test_completed_resume_validates_tree_and_receipts(self):
        self.cycle(normal=True)
        (self.root/'code').write_text('mutated')
        with self.assertRaisesRegex(ValueError,'Workspace changed'):
            engine.main()
        (self.root/'code').write_text('done')
        path = self.plan/'runs/state.json'
        state = json.loads(path.read_text())
        del state['qualityEvidence'],state['qualityIndex']
        for _ in range(2):
            path.write_text(json.dumps(state))
            with self.assertRaisesRegex(ValueError,'quality evidence'):
                engine.main()
            state.pop('qualitySeals',None)

    def test_completed_resume_checks_ignored_inputs_even_after_refresh(self):
        from quality_discovery import catalog
        extra = self.root/'extra'
        (self.root/'.gitignore').write_text('extra\n')
        extra.write_text('before')
        registry = catalog(self.root,'test - Tests',['extra'])
        self.cycle(normal=True,registry=registry)
        extra.write_text('after')
        with self.assertRaisesRegex(ValueError,'Gradle catalog stale'):
            engine.main()
        config = self.plan/'cfg'
        settings = json.loads(config.read_text())
        settings['qualityGates']['gradleDiscovery'] = catalog(self.root,'test - Tests',['extra'])
        config.write_text(json.dumps(settings))
        with self.assertRaisesRegex(ValueError,'Quality inputs changed'):
            engine.main()
