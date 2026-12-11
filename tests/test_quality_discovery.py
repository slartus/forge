import tempfile, unittest
from pathlib import Path
from quality_discovery import catalog, select, effective
class DiscoveryTests(unittest.TestCase):
    def test_selection_and_staleness(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'lib').mkdir(); p=root/'lib/build.gradle.kts'; p.write_text('')
            reg=catalog(root,'lib:testAndroidHostTest - Tests\nlib:compileKotlinIosSimulatorArm64 - Compile\nlib:recordPaparazziDebug - Record')
            checks,gaps=select(reg,['lib/src/commonMain/kotlin/X.kt']); self.assertEqual(len(checks),2); self.assertFalse(gaps)
            self.assertTrue(all('record' not in c['argv'][1] for c in checks))
            cfg={'checks':[],'gradleDiscovery':reg}; self.assertEqual(len(effective(cfg,root,['lib/src/commonMain/kotlin/X.kt'],True)[0]['checks']),2)
            p.write_text('changed'); self.assertRaises(ValueError,effective,cfg,root,[],True)
    def test_uncovered(self):
        self.assertEqual(select({'modules':{}},['x/src/commonMain/X.kt'])[1],['x/src/commonMain/X.kt'])
