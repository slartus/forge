# Source layout

Runtime modules live in `src/` and retain their existing flat import namespace. This avoids changing subprocess entry points and historical installed releases.

| Area | Modules |
| --- | --- |
| CLI | forge, interactive, help_text, terminal_ui |
| Execution | engine, orchestration, optimization, validation |
| Project setup | project_setup, project_rules, workspace_bootstrap, context_manifest |
| Permissions | agent_policy |
| Quality | quality_discovery, quality_gates, quality_cli |
| Observability | accounting, observer, visibility, diagnostics |
| Installation | version_manager, shell_setup |

The installer copies runtime modules from `src/` into an immutable version directory under `~/.forge/versions/`. Global configuration remains in `~/.forge/engine/config.json`. Tests and release utilities are not installed. Existing launchers and rollback targets retain their previous layout.

## Implementation review

The independent reviewer checks the actual consumers of new declarations and
configuration, including framework registration and public contracts. Review
also covers the affected entry points, compatibility with existing callers and
data, failure paths and whether the tests would detect a regression. The final
review checks the changes from earlier accepted steps and reconciles the final
report with the code and available test evidence. Confirmed defects require
`CHANGES_REQUESTED` with a concrete location and proposed correction.
