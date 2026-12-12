import unittest
import engine


class Recovery(unittest.TestCase):
    def test_classification(self):
        for reason, kind in [('429', 'quota'), ('model not found', 'model_missing'),
                             ('timeout', 'transient'), ('{"error":{"data":{"statusCode":403}}}', 'forbidden')]:
            self.assertEqual(engine.error_kind(reason), kind)
        self.assertEqual(engine.retry_after('retry-after: 15'), 15)


class Permissions(unittest.TestCase):
    def test_inheritance(self):
        from agent_policy import executor_policy
        base = {'read':'deny','external_directory':'ask','server_*':'deny','future':'deny'}
        policy = executor_policy(base, {'edit':{'secret':'ask'}}, {})
        self.assertEqual(set(policy), {'edit','bash','task'})
        self.assertEqual(policy['edit']['secret'], 'ask')
        for tool in ('read','external_directory','server_export','future','*'):
            with self.assertRaises(ValueError):
                executor_policy(base, {tool:'allow'}, {})
        with self.assertRaises(ValueError):
            executor_policy({'future':'unknown'}, {}, {})
        self.assertEqual(executor_policy({'bash':'deny'}, {'bash':{'cmd':'allow'}}, {})['bash'], {'*':'deny'})

    def test_order(self):
        from agent_policy import verify_order
        rows = [dict(permission='future', pattern=k, action=v) for k,v in [('*','allow'),('private','deny')]]
        policy = {'future':{'*':'allow','private':'deny'}}
        verify_order(policy, rows)
        for bad in (rows[::-1], rows + [rows[0]], []):
            with self.assertRaises(ValueError):
                verify_order(policy,bad)


class Quality(unittest.TestCase):
    def test_requirements(self):
        from quality_gates import digest, verify_receipts
        cfg = {'mode':'off','checks':[]}
        state = dict(accepted=['01'],qualityIndex={'01':dict(config=digest(cfg),keys=[])})
        verify_receipts(None,state,cfg)
        with self.assertRaises(ValueError):
            verify_receipts(None,state,dict(cfg,mode='auto'))
        state['qualityIndex']['01']['keys'].append('missing')
        with self.assertRaises(ValueError):
            verify_receipts(None,state,cfg)

    def test_phase_order_and_gap(self):
        from quality_gates import phases, selected_checks, gap_records
        cfg = dict(mode='auto',checks=[dict(id='validate',stage='step'),dict(id='fix',kind='fixer')],
                   gapValidators={'sample':'validate'})
        self.assertEqual([c['id'] for final,part,_ in phases(cfg,'01',[False,True])
                          for c in selected_checks(part,'01',final)],['fix','validate'])
        row = dict(id='validate',required=True,kind='validator',status='PASSED',exitCode=0)
        self.assertTrue(gap_records(cfg,['sample'],[row])[0]['resolved'])
        for bad in ([],[dict(row,required=False)],[dict(row,kind='fixer')],[dict(row,status='FAILED')]):
            self.assertFalse(gap_records(cfg,['sample'],bad)[0]['resolved'])

    def test_inputs(self):
        from quality_discovery import fingerprint
        import tempfile
        from pathlib import Path
        import evidence
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            folder = root/'included'
            folder.mkdir()
            path = folder/'source.kt'
            path.write_text('')
            before = fingerprint(root,['included'])
            path.write_text('- item\n'*12)
            self.assertTrue(evidence.workload(path,folder)['large'])
            self.assertNotEqual(before,fingerprint(root,['included']))
            (root/'link').symlink_to(folder)
            for value in ('../outside','link','missing','.git','/'):
                with self.assertRaises(ValueError):
                    fingerprint(root,[value])


class Context(unittest.TestCase):
    def test_notice(self):
        from agent_policy import compact_notice
        message = 'rule\n\ntask'
        self.assertEqual(compact_notice(message,'rule','rule'),'task')
        self.assertEqual(compact_notice(message,'quote rule','rule'),message)

    def test_ack(self):
        import json
        import tempfile
        from pathlib import Path
        from project_rules import acknowledged
        entries = [dict(scope='.',path='AGENTS.md',sha256='sample')]
        with tempfile.TemporaryDirectory() as d:
            report = Path(d)/'report'
            record = dict(read={'AGENTS.md':'sample'},constraints='check',conflicts=[],applicability='root')
            for update in ({},{'read':{}},{'constraints':''},{'conflicts':['blocked']},{'read':{'AGENTS.md':'old'}}):
                report.write_text('PROJECT_RULES: '+json.dumps(dict(record,**update)))
                self.assertEqual(acknowledged(report,entries),not update)


class Preflight(unittest.TestCase):
    def test_global_drift_and_late_allow(self):
        from agent_policy import check_global_policy, ExecutorEnvironment, executor_policy
        env = ExecutorEnvironment()
        env.global_policy = '{}'
        with self.assertRaises(ValueError):
            check_global_policy(env,{'permission':{'future':'deny'}})
        with self.assertRaises(ValueError):
            executor_policy({}, {'mcp_*':'deny','mcp_example':'allow'}, {})


class Evidence(unittest.TestCase):
    def test_final_tree_and_gap_integrity(self):
        import json
        import tempfile
        from pathlib import Path
        import quality_gates as gates
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            folder = root/'01/quality-sample'
            folder.mkdir(parents=True)
            path = folder/'QUALITY_GATES.json'
            rows = [dict(id='check',required=True,kind='validator',exitCode=0,status='PASSED')]
            path.write_text(json.dumps(rows))
            cfg = dict(gapValidators={'step:sample':'check'})
            gaps = gates.gap_records(cfg,['sample'],rows)
            self.assertTrue(gaps[0]['resolved'])
            index = folder/'GAPS.json'
            index.write_text(json.dumps(gaps))
            state = dict(accepted=['01'])
            receipts = [([dict(id='check')],rows,path,gaps,'tree')]
            with self.assertRaises(ValueError):
                gates.record_acceptance(root,state,cfg,'01','changed',receipts)
            gates.record_acceptance(root,state,cfg,'01','tree',receipts)
            gates.verify_receipts(root,state,cfg)
            index.unlink()
            with self.assertRaises(ValueError):
                gates.verify_receipts(root,state,cfg)


class Duration(unittest.TestCase):
    def test_deadline(self):
        from optimization import extend_default_deadline
        self.assertEqual(extend_default_deadline(7200,7200,7199,False),8100)
        self.assertEqual(extend_default_deadline(7200,7200,7199,True),7200)
        self.assertEqual(extend_default_deadline(8100,8100,8099,False),8100)
        self.assertEqual(extend_default_deadline(7200,7200,6000,False),7200)


class InheritedRules(unittest.TestCase):
    def test_missing_unknown_category(self):
        from agent_policy import verify_order
        policy = dict(task='deny')
        rows = [dict(permission='task',pattern='*',action='deny')]
        with self.assertRaises(ValueError):
            verify_order(policy,rows,dict(future='deny'))
        verify_order(policy,[dict(permission='future',pattern='*',action='deny')]+rows,dict(future='deny'))


class Metrics(unittest.TestCase):
    def test_eligible_only(self):
        from accounting import performance
        rows = [dict(probeCacheEligible=True,probeCacheHit=value) for value in (True,False)]
        self.assertEqual(performance(rows+[dict(probeCacheHit=True)],{})['probeCacheHitRate'],0.5)
        self.assertIsNone(performance([],{})['probeCacheHitRate'])


class ToolSwitches(unittest.TestCase):
    def test_legacy_switches(self):
        from agent_policy import disabled_tools, executor_policy
        rules = disabled_tools({'tools':{'write':False,'mcp_*':False}}, {'tools':{'write':True}})
        self.assertEqual(rules,{'edit':'deny','mcp_*':'deny'})
        with self.assertRaises(ValueError):
            executor_policy({},rules,{})


class ReviewRegression(unittest.TestCase):
    def test_intersecting_categories(self):
        from agent_policy import executor_policy, overlaps
        for a,b in [('mcp_a?', 'mcp_?b'), ('mcp_?b','mcp_a*'),('mcp_*x','mcp_y*')]:
            self.assertTrue(overlaps(a,b))
            with self.assertRaises(ValueError):
                executor_policy({a:'deny'},{b:'allow'}, {})
        self.assertFalse(overlaps('a?','b*'))

    def test_scoped_restrictions(self):
        from agent_policy import verify_scoped_limits
        policy = {'*':'deny','read':'allow','bash':{'*':'deny','git status*':'allow'},
                  'edit':{'*':'deny','plan/attempt/report.md':'allow'}}
        for rules in [{'read':{'protected/*':'deny'}},{'bash':'deny'},{'edit':{'plan/*':'deny'}},
                      {'b?sh':{'git *':'ask'}}]:
            with self.assertRaises(ValueError):
                verify_scoped_limits(policy,dict(permission=rules))
        verify_scoped_limits(policy,dict(permission={'edit':{'src/*':'deny'}}))

    def test_revoked_original(self):
        from unittest.mock import patch
        import agent_policy as ap
        from pathlib import Path
        base = dict(agent=dict(sample=dict(permission=dict(edit='allow',bash='allow'))))
        revoked = dict(agent=dict(sample=dict(permission=dict(edit='deny',bash='deny'))))
        with patch.object(ap,'read_effective_config',return_value=base) as read, patch.object(ap,'verify_registered'):
            name,env = ap.executor_launch(Path('.'),'sample',{},set())
            read.return_value = revoked
            with self.assertRaisesRegex(ValueError,'Original executor'):
                ap.executor_probe_key(Path('.'),name,env,'demo/model')
            with self.assertRaisesRegex(ValueError,'Original executor'):
                ap.revalidate_launch(Path('.'),name,env)

    def test_catalog_refresh(self):
        import quality_gates as gates
        cfg = dict(gradleDiscovery=dict(fingerprint='old',modules={},inputs=['included']))
        state = dict(accepted=['01'])
        import tempfile
        from pathlib import Path
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root/'01').mkdir()
        gates.record_acceptance(root,state,cfg,'01','sample',[])
        cfg['gradleDiscovery']['fingerprint']='new'
        gates.verify_receipts(root,state,cfg)
        cfg['gradleDiscovery']['inputs']=[]
        with self.assertRaises(ValueError):
            gates.verify_receipts(root,state,cfg)
