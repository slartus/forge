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

## Execution and evidence

`recovery.py` classifies provider errors and parses retry hints. The engine owns retry budgets and scheduling. A first step with at least four referenced components, twelve list items or 8192 UTF-8 bytes gets a request to track smaller deliverables in the report. This hint never changes plan files. Continuations reuse the progress index and evidence bundle. A completed write is an activity signal only.

The executor overlay inherits unmentioned categories. It normalizes edit and bash wildcard requests under the approved autonomous role, puts patterned requests before denials and denies delegation. The preflight checks intersections between category masks, including mixed question marks and stars. A scoped role cannot grant access covered by an inherited restriction. Immediately before execution, FORGE reads the original executor without the temporary overlay and verifies the effective role again. A configuration change blocks the launch. OpenCode can append its native tool-output directory. Verification recognizes that exact native exception only if present earlier and compatible with global policy. This checks OpenCode's effective configuration. Earlier layers already discarded by the CLI cannot be recovered from it.

For combined stages, all selected fixers run first. Each validator phase must observe the same Git tree through review. Receipts store the stage snapshot separately from the reviewed snapshot. The index records expected receipt keys and the SHA-256 of canonical quality settings, including optional checks. Pending work may continue after explicit approval of a refreshed catalog when only the input fingerprint changed. Completed runs require the exact final configuration and fresh Gradle inputs, including ignored files. Changes to checks, tasks, module selection or input lists invalidate reuse. Each accepted step has a separate quality-seal.txt covering its index and evidence metadata. Unaccepted steps ignore interrupted seal writes. Completed runs check the final Git snapshot again on resume. Older unindexed evidence retains its original file-integrity checks. A receipt describes historical acceptance. Later steps may legitimately edit prior work.

For a migration gap, map the exact reported string to independently configured, required validator IDs. Prefixes allow separate step and final validators. An unprefixed key applies to either stage.

```json
{
  "gapValidators": {
    "step:Migration verification: lib/src/main/change.sqm": "migration-step",
    "final:Migration verification: lib/src/main/change.sqm": "migration-final"
  }
}
```

A skipped, optional or failed validator cannot resolve a gap. Reviewers assess whether the mapped command proves the requirement. Explicit Gradle inputs stay under the workspace and exclude links. Included directories cover ordinary files recursively except generated and runner directories. Supply the entire input list when updating it. Use refresh and configure again after fingerprint changes.

The rules registry lists SHA-256 digests. A report declares a path-to-digest map in `read`, text in `constraints` and `applicability`, and an empty `conflicts` array for success. Conflicts require BLOCKED. The runner checks mandatory paths and reported fingerprints. Conditional scope selection and actual compliance need independent semantic review. A declaration cannot prove that a model understood a file.
