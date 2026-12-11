import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import engine
import forge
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

    def test_execution_rejects_catalog_from_another_workspace_before_launch(self):
        with tempfile.TemporaryDirectory() as d:
            source = Path(d) / 'source'
            worktree = Path(d) / 'worktree'
            source.mkdir()
            worktree.mkdir()
            (source / 'build.gradle.kts').write_text('// local edits')
            (worktree / 'build.gradle.kts').write_text('// committed version')
            registry = catalog(source, 'test - Tests')
            config = worktree / 'config.json'
            config.write_text(json.dumps({'qualityGates': {'gradleDiscovery': registry}}))
            plan = worktree / '.forge/example'
            (plan / 'steps').mkdir(parents=True)
            (plan / 'steps/01-step.md').write_text('# Example')
            forge.progress(plan / 'PROGRESS.md', 1)

            args = ['engine', 'resume', '--plan', str(plan), '--config', str(config)]
            with patch.object(sys, 'argv', args), patch.dict(os.environ), \
                    patch('engine.project_root', return_value=worktree), \
                    patch('engine.shutil.which', return_value='opencode'), \
                    patch('engine.subprocess.run') as run:
                with self.assertRaisesRegex(ValueError, 'Gradle catalog stale') as error:
                    engine.main()
                self.assertIn(str(worktree), str(error.exception))
                self.assertIn('forge quality configure', str(error.exception))
                run.assert_not_called()
            self.assertFalse((plan / 'runs/state.json').exists())
