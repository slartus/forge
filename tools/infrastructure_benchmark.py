"""Opt-in local measurement of synthetic filesystem and OpenCode preflight costs."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

sys.path.append(str(Path(__file__).resolve().parents[1]/'src'))
import agent_policy
import project_rules
import project_setup
import quality_discovery


def run(root):
    times = {}

    def measure(name, fn, *args):
        start = time.perf_counter()
        result = fn(*args)
        times.setdefault(name,[]).append(round((time.perf_counter()-start)*1000,2))
        return result

    cfg = dict(project_rules.DEFAULT_RULES,includeGlobal=False)
    for i in range(100):
        folder = root/f'module-{i}'
        folder.mkdir()
        (folder/'AGENTS.md').write_text('Sample rule')
        (folder/'build.gradle').touch()
    cache = root/'cache.json'
    config = root/'settings.json'
    config.write_text('{}')
    seen = set()
    hits = 0
    for _ in range(2):
        measure('rules',project_rules.discover_cached,root,cfg,cache)
        measure('config',project_setup.read_config,config)
        measure('gradleFingerprint',quality_discovery.fingerprint,root)
        measure('debugConfig',agent_policy.read_effective_config,root,{'OPENCODE_CONFIG_CONTENT':'{"agent":{"sample":{"mode":"primary"}}}'})
        with contextlib.redirect_stdout(io.StringIO()):
            name,env = measure('preflight',agent_policy.executor_launch,root,'build',{},set())
        key = measure('probeKey',agent_policy.executor_probe_key,root,name,env,'sample/model')
        if key:
            hits += int(key in seen)
            seen.add(key)
    return dict(milliseconds=times,duplicateKeys=hits,lookups=2)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp).resolve()
        root = home/'project'
        root.mkdir()
        with patch.dict(os.environ,dict(PATH=os.environ['PATH'],HOME=str(home),
                        XDG_CONFIG_HOME=str(home/'config'),XDG_CACHE_HOME=str(home/'cache'),
                        XDG_DATA_HOME=str(home/'data'),XDG_STATE_HOME=str(home/'state'),
                        OPENCODE_DISABLE_MODELS_FETCH='true',OPENCODE_DISABLE_AUTOUPDATE='true'),clear=True):
            print(json.dumps(run(root)))
