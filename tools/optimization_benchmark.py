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


def run(**options):
    case = Pipeline('test_repair_and_receipt')
    case.setUp()
    try:
        # Keep the working tree and the fake events identical for both runtimes.
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            start = time.monotonic()
            divergence = False
            try:
                calls = case.cycle(**options)
            except AssertionError:
                # The historical baseline can accept a scenario expected to
                # block today. Report that divergence explicitly.
                if engine.VERSION != '1.12.15' or not hasattr(case,'first_result'):
                    raise
                divergence = True
                calls = case.launches
            seconds = time.monotonic()-start
        folder = case.plan/'runs/01'
        metrics = [json.loads(p.read_text()) for p in folder.glob('*/metrics-*.json')]
        rows = [r for p in folder.glob('quality-*/QUALITY_GATES.json') for r in json.loads(p.read_text())]
        tools = [m['observedToolSeconds'] for m in metrics if m.get('observedToolSeconds') is not None]
        prompts = [p.stat().st_size for p in folder.glob('*/launch-*-prompt.md')]
        probes = [m for m in metrics if m.get('probeCacheEligible')]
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
        return dict(version=engine.VERSION, launches=calls, firstExit=case.first_result,
                    baselineDivergence=divergence, mainRegistryBytes=registry.stat().st_size,
                    executorPromptBytes=[p.stat().st_size for p in sorted(folder.glob('executor-*/launch-*-prompt.md'))],
                    promptBytes=sum(prompts), modelContextTokens=None, simulatedCalls=len(calls),
                    reviews=calls.count('reviewer'), requiredGates=sum(r['required'] for r in rows),
                    executedRequiredGates=sum(r['required'] and 'exitCode' in r for r in rows),
                    toolSeconds=sum(tools) if tools else None,
                    checkSeconds=sum(r.get('durationSeconds',0) for r in rows),
                    recoveryAgentSeconds=sum(m.get('durationSeconds',0) for m in metrics
                                              if m.get('recoveryMode') in ('repair','fresh','continue')),
                    probeHitRate=sum(m['probeCacheHit'] for m in probes)/len(probes) if probes else None,
                    configResume=getattr(case,'config_resume',None),
                    passedChecks=sum(r['status']=='PASSED' for r in rows),
                    selectedBuildProcesses=len(checks), syntheticSeconds=round(seconds,3))
    finally:
        case.doCleanups()


if __name__ == '__main__':
    scenarios = dict(normal=dict(normal=True), relocation=dict(misplaced=True), revision=dict(revision=True),
                     generation_length={}, denial=dict(denial=True), configuration=dict(normal=True,change=True),
                     interrupted=dict(interrupt=True), repeated=dict(interrupt=True,repeat=True),
                     required_failure=dict(fail=True))
    print(json.dumps({name:run(**options) for name,options in scenarios.items()},indent=2))
