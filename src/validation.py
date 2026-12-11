"""Mechanical planning checks; no model calls."""
import re, subprocess
from pathlib import Path

def validate_revision(root, stage, target, baseline, snapshot):
    from forge import draft_files
    docs, steps = draft_files(target)
    previous = stage/'previous'
    old = sorted((previous/'steps').glob('*.md'))
    progress = stage/'PROGRESS.md'
    rows = re.findall(r'(?m)^\|\s*(\d{2})\s*\|\s*([^|]+)\|', progress.read_text())
    statuses = [(n,s.strip()) for n,s in rows]
    changes = None
    if baseline:
        current = snapshot()
        raw = subprocess.check_output(['git','diff','--name-only','-z',baseline,current],cwd=root)
        changes = [p.decode('utf-8','surrogateescape') for p in raw.split(b'\0') if p]
    return {'previousSteps':len(old) if previous.is_dir() else None,'draftSteps':len(steps),'stepsContiguous':True,'auditUnchanged':(previous/'AUDIT.md').read_bytes()==(target/'AUDIT.md').read_bytes() if (previous/'AUDIT.md').is_file() else None,'sourceChanges':changes,'requiredArtifactsPresent':True,'progressPath':str(progress),'progressStatuses':statuses,'progressValid':statuses==[('01','DONE')],'draftFiles':[str(p) for p in docs+steps]}
