"""Local snapshots and evidence pointers. No model decisions."""
import json
import re
import subprocess
import tempfile
from pathlib import Path


def snapshot(root, runs):
    from engine import checkpoint
    with tempfile.TemporaryDirectory() as tmp:
        return checkpoint(root, Path(tmp), runs)


def workload(step, folder):
    text = step.read_text()
    files = set(re.findall(r'[\w.-]+(?:/[\w.-]+)+', text))
    metrics = []
    for path in folder.glob('executor-*/metrics-*.json'):
        try:
            metrics.append(json.loads(path.read_text()))
        except (ValueError, OSError):
            continue
    components = len({p.split('/')[0] for p in files})
    items = len(re.findall(r'(?m)^\s*(?:[-*]|\d+\.) ',text))
    large = components >= 4 or items >= 12 or len(text.encode()) >= 8192
    return dict(large=large, stepBytes=len(text.encode()), listedItems=items,
                referencedPaths=len(files), components=components,
                priorAttempts=len(metrics), priorPeak=max([m.get('peakInputEstimate') or 0 for m in metrics]+[0]))


def classify(reason, errors, changed, report, verdict):
    if reason.startswith('PERMISSION_DENIED'):
        return 'required_denial'
    if reason == 'OPTIONAL_PERMISSION_DENIED':
        return 'optional_denial'
    if reason == 'generation_length':
        return reason
    if reason:
        return 'interrupted_or_provider'
    if not errors:
        return 'validated_artifacts'
    if report.is_file() and verdict.is_file():
        return 'insufficient_evidence' if any('acknowledgement' in e or 'empty' in e for e in errors) else 'invalid_format'
    if changed:
        return 'possible_completion'
    return 'partial' if report.is_file() else 'no_observed_implementation'


def bundle(root, folder, base, current, step, feedback, reports=(), gates=(), previous=None):
    """Reference Git objects directly. Avoid copying restricted source into runner files."""
    from quality_discovery import changed
    from engine import atomic
    import uuid
    path = folder / ('evidence-'+uuid.uuid4().hex[:12]+'.json')
    data = dict(goal=step.read_text().splitlines()[:1], criteria=str(step), baseline=base,
                tree=current, feedback=feedback, reports=list(map(str, reports)),
                checks=list(map(str, gates)), changedPaths=None)
    if base and current:
        for tree in (base, current, previous):
            if tree is not None and not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', tree):
                raise ValueError('Invalid checkpoint tree')
        data['changedPaths'] = changed(root, base, current)
        if previous:
            data['sinceReview'] = changed(root, previous, current)
            data['previousTree'] = previous
        diff = path.with_suffix('.diff')
        with diff.open('xb') as out:
            subprocess.run(['git', 'diff', '--no-ext-diff', '--no-textconv', '--no-renames', '--numstat',
                            previous or base, current, '--'], cwd=root, stdout=out, check=True)
        data['diffStat'] = str(diff)
        data['diff'] = ['git','diff',previous or base,current,'--']
        data['modules'] = sorted({p.split('/')[0] if '/' in p else '.' for p in data['changedPaths']})
    atomic(path, json.dumps(data, ensure_ascii=True, indent=2))
    return path


def final_report(plan):
    path = plan/'FINAL_REPORT.md'
    if path.is_symlink() or path.exists() and not path.is_file():
        raise ValueError('Unsafe final report path')
    return path.is_file() and bool(path.read_text().strip())


def continuation(attempt, launch, step, progress, tree):
    """Index checkable lines without inferring completion or modifying approved documents."""
    from engine import atomic
    lines = step.read_text().splitlines()
    items = [i for i, line in enumerate(lines, 1) if re.match(r'^\s*(?:[-*]|\d+\.)\s+',line)]
    path = attempt/f'continuation-{launch}.json'
    atomic(path, json.dumps(dict(step=str(step), unverifiedItemLines=items,
        progress=str(progress), tree=tree, instruction='Read the full step. Reconcile all criteria against actual changes and evidence before continuing.')))
    return path
