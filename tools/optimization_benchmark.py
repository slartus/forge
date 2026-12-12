"""Replay a synthetic interrupted implementation against the runtime on PYTHONPATH."""
import contextlib
import io
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.extend([str(ROOT/'tests'), str(ROOT/'src')])
from test_optimization_pipeline import Pipeline
import engine
import project_rules
from quality_discovery import catalog, effective


def run():
    case = Pipeline('test_repair_and_receipt')
    case.setUp()
    try:
        # Keep the working tree and the fake events identical for both runtimes.
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            start = time.monotonic()
            calls = case.cycle()
            seconds = time.monotonic()-start
        folder = case.plan/'runs/01'
        metrics = [json.loads(p.read_text()) for p in folder.glob('executor-*/metrics-*.json')]
        rows = [r for p in folder.glob('quality-*/QUALITY_GATES.json') for r in json.loads(p.read_text())]
        entries = [dict(path='AGENTS.md',scope='.',sha256='root')]
        entries.extend(dict(path=f'.opencode/skills/sample-{i}/SKILL.md', scope='conditional skills (opencode)',
                            sha256=str(i)) for i in range(100))
        registry = case.plan/'PROJECT_RULES.md'
        if hasattr(project_rules, 'publish_registry'):
            project_rules.publish_registry(registry,entries)
        else:
            registry.write_text(project_rules.manifest(entries))
        (case.root/'build.gradle').touch()
        reg = catalog(case.root,'test - Test\ncompileDebugKotlin - Compile')
        cfg = dict(mode='auto',checks=[],gradleDiscovery=reg,batchGradle=True)
        checks = effective(cfg,case.root,['src/main/Sample.java'],True)[0]['checks']
        return dict(version=engine.VERSION, launches=calls, mainRegistryBytes=registry.stat().st_size,
                    executorPromptBytes=[m['promptBytes'] for m in sorted(metrics,key=lambda m:m['launch'])],
                    passedChecks=sum(r['status']=='PASSED' for r in rows),
                    selectedBuildProcesses=len(checks), syntheticSeconds=round(seconds,3))
    finally:
        case.doCleanups()


if __name__ == '__main__':
    print(json.dumps(run(),indent=2))
