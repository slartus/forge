# AGENTS.md

FORGE is a provider-neutral CLI orchestrator for OpenCode. Keep the engine independent of individual projects, companies and build systems.

## Layout
- `src/`: runtime Python modules and default configuration.
- `tests/`: deterministic regression tests with synthetic fixtures.
- `tools/`: development and release utilities.
- `docs/`: technical documentation.
- `install.sh`: installation entry point.

Keep runtime paths independent of the working directory. Preserve the installed release layout and rollback compatibility.

## Engineering rules
- Prefer deterministic logic over additional model calls. Avoid new dependencies and background services without approval.
- Preserve approved plans, checkpoints, user changes and configuration. Never silently replan or discard work.
- Keep execution and independent review separate. Validate artifacts before accepting a step; exit zero alone is insufficient.
- Preserve explicit permission denials. Never circumvent restrictions. Require explicit consent for broader permissions and automatic checks.
- Bound retries, preserve metrics, minimize repeated context, and report actionable failures.
- Discover actual build tasks; do not invent commands, weaken tests or regenerate baselines to pass checks.
- Keep onboarding accessible through `forge`; preserve existing project settings and running releases during upgrades.

## Tests and releases
Run `PYTHONPATH=src python3 -m unittest discover -s tests -v` from the repository root. Add regression tests for behavioral changes. Mocked tests are not proof of live integration.

Use only synthetic examples, including task IDs, session IDs, commit hashes, paths and logs. Never distribute private project names, endpoints, credentials, personal identifiers or environment-specific defaults. Keep private denylists outside the repository. Inspect the actual release archive and run `tools/release_check.py` before publication.

Update documentation and CLI help for behavior changes. Report actual test results, limitations and unverified assumptions. Never claim unfinished work is complete.

## Performance regression checks
- Keep the synthetic replay in tools/optimization_benchmark.py compatible with the baseline runtime. Report prompt bytes separately from model context and include the actual gate count.
- Test missing evidence, mutated worktrees and interrupted runs when changing acceptance or recovery. Keep anonymous diagnostics on a fixed allowlist.

## Verification boundaries
- Exercise ordered permission rules with native defaults, wildcard conflicts and unknown tools. Keep synthetic probes isolated from user settings.
- Verify combined step and final checks against the post-fixer tree. Test missing receipts and changed requirements on resume.
- Use `tools/context_probe.py` for local request byte measurements. Report the OpenCode version and fixture. Model token counts require independent provider evidence.
