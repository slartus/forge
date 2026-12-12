# FORGE

FORGE управляет выполнением задач в OpenCode. Он сохраняет утверждённый план, запускает проверки и передаёт результат отдельному ревьюеру.

## Быстрый старт

Для macOS и Linux нужны Python 3.9+, Git и OpenCode с настроенным провайдером.
Выполните `./install.sh` и добавьте `~/.forge/bin` в PATH. В доверенном Git-репозитории запустите `forge setup`, выберите модели и проверьте разрешения. Затем выполните `forge "Описание задачи"`. Для предварительного планирования есть `--plan-only`. Команды `forge tasks`, `forge status ID` и `forge resume ID` показывают задачи и позволяют продолжить работу.

## Разрешения и приёмка

- Согласованный Executor сохраняет автономные edit и bash. Адресные запросы подтверждения и запреты остаются в силе. Неоднозначные пересечения правил могут остановить запуск. Проверка `forge permissions` не заменяет пробную запись перед исполнением.
- Перед запуском FORGE повторно сверяет исходные разрешения без временной подмены агента. Конфликт разрешений ревьюера с глобальными ограничениями останавливает запуск.
- Для завершённых задач с новыми квитанциями `resume` проверяет целостность доказательств и соответствие рабочей копии последнему принятому дереву Git. При расхождении сохраните свои изменения и начните отдельную проверку.
- В `PROJECT_RULES.md` указан формат отчёта. Агент перечисляет прочитанные файлы и отпечатки, обосновывает применимость и описывает ограничения. Ревьюер проверяет выводы независимо.
- Для дополнительных входов Gradle выполните `forge quality refresh --input included --input settings.extra` с существующими относительными путями своего проекта. Просмотрите результат и отдельно подтвердите каталог через `forge quality configure`. Обновление запускает конфигурацию сборки.
- Если проверок не хватает, откройте `GAPS.json`. В `qualityGates.gapValidators` укажите для каждого пробела идентификатор обязательного валидатора соответствующей стадии. Пример приведён в [архитектуре](docs/architecture.md). Если обновился только отпечаток входов Gradle, подтвердите обновлённый каталог и продолжайте незавершённую задачу. Для завершённой задачи изменение входов, включая игнорируемые Git файлы, требует новой проверки. Изменение требований к проверкам блокирует повторное использование новых квитанций. Восстановите прежнюю конфигурацию или начните отдельный запуск с новым согласованием.
- По умолчанию успешная запись в последние пять минут перед двухчасовым пределом даёт одну отсрочку на 15 минут. Явный тайм-аут движка и ограничение простоя сохраняются.

[Устройство движка](docs/architecture.md) · [Аудит и измерения](docs/refactoring.md) · [Изменения](CHANGELOG.md)

## Справка и история версий

Python 3.9+, Git, OpenCode, macOS/Linux. Install: `./install.sh forge-ai` (or `./install.sh` for forge). Add `export PATH="$HOME/.forge/bin:$PATH"` to ~/.zshrc and source it. Run from a Git repository: `forge-ai "Fix build and run tests"`. Uses Git root, .forge/task-name-ID, planning and independent review, approval menu, execution and final integration step. `--file`, `--plan-only`, `--yes`, `--once`; `tasks`, `resume ID`, `status ID`, `stats ID`, `report ID`, `models ID`, `doctor ID`. Config: ~/.forge/engine/config.json or full replacement .forge/config.json. No default provider is selected; run setup to choose models. Plan changes invalidate approval. Progress is excluded from digest. Planning/review read-only behavior is prompt-based, not an OS sandbox. Do not run on untrusted repositories or concurrently with other editors/agents. No automatic replan after execution, no cross-project quota coordination, no request-level rate enforcement. Plan limited to 98 implementation steps plus final review. Planning interruption restarts planning on resume with existing draft. Real OpenCode end-to-end not tested. No automatic commits/push (agent instructions, not enforced sandbox). Test: `PYTHONPATH=src python3 -m unittest discover -s tests -v`.

## Сессии FORGE

`forge sessions` из любой директории показывает полный ID задачи FORGE и путь
к её рабочей копии. Этот ID можно передать в `forge -C PATH resume ID`.
В интерактивном режиме доступна команда `/sessions`.

FORGE запоминает рабочие директории в `~/.forge/sessions/workspaces/`
при создании, возобновлении и восстановлении задач. Чтобы включить в список
старые задачи из ещё не зарегистрированного проекта, выполните
`forge -C PATH sessions --register`. Список включает доступные задачи
зарегистрированных проектов, в том числе перенесённые в отдельный worktree.
Для просмотра списка OpenCode и модель не запускаются.

## Разбиение плана на этапы

Код, тесты, конфигурация, упаковка и документация одного результата входят
в один этап. Если этапов несколько, план объясняет, что можно принять
самостоятельно и почему это нужно сделать до продолжения. Независимый
ревьюер возвращает план на укрупнение, если для разделения нет такой причины.

`planningGranularity` задаётся в конфигурации FORGE.

- `compact` предполагает один этап реализации для всей задачи. Разделение
  допускается, когда промежуточный результат требует отдельной приёмки.
- `balanced` используется по умолчанию. План начинается с одного этапа,
  а границы добавляются при конкретной зависимости, риске или ограничении исполнения.
- `granular` допускает более мелкие этапы с самостоятельно проверяемыми
  результатами, которые нужно принять до продолжения.

Правила применяются к новым планам и явно запрошенным ревизиям.
При публикации FORGE добавляет этап итоговой интеграционной проверки.

## Замечания во время выполнения

Оставьте Forge работать и из второго терминала в том же проекте выполните:

```sh
forge feedback "В src/example.py верни пустой список при пустом вводе"
```

Если в проекте одна задача, Forge выбирает её автоматически. Если задач
несколько, Forge предлагает выбрать номер задачи. Для запуска без
интерактивного ввода укажите ID при наличии нескольких задач
(`forge feedback a1b2c3d4 "текст"`). ID можно узнать через `forge tasks`.
Команда показывает номер этапа, к
которому добавлено замечание. Во время выполнения это текущий непринятый
этап, а на паузе между этапами — следующий. После остановки Forge можно
добавить замечания той же командой `forge feedback ID "текст"`. Затем
запустите `forge resume ID`: исполнитель получит все замечания к
непринятому этапу в порядке поступления уже в первой попытке. Для
полностью завершённой задачи создайте новую задачу.

Активный вызов OpenCode завершается обычным образом. Если во время работы
исполнителя или ревьюера пришло замечание, Forge передаёт его исполнителю
в следующей попытке и требует независимого ревью перед принятием этапа.
Замечания применяются в рамках утверждённой задачи, включая исправления
кода из принятых этапов. Изменение требований за рамками плана требует
новой задачи.

## Уведомления

При старте шага FORGE обновляет заголовок терминала без звука и баннера.
Уведомления Forge показывают имя рабочей папки проекта, ID задачи и событие.
События планирования помечены отдельно. На macOS, если `terminal-notifier`
доступен в `PATH`, клик по баннеру открывает папку задачи в Finder, включая
уведомления о планировании. Встроенный баннер macOS без этой утилиты показывает
тот же контекст, но переход к задаче недоступен. Настройки `notifications`
в конфигурации управляют баннерами, звуком терминала, заголовком окна и озвучкой.

## v1.1 Interactive
Run `forge` without arguments in a terminal to open the interactive shell. Enter a task or `/help`. `/resume`, `/tasks`, `/plan`, `/stats`, `/logs`, `/diff`, `/config`, `/quota`, `/models`, `/doctor`, `/report`, `/new`, `/file`, `/plan-only`, `/exit` are available. Commands run in the foreground: while an agent is active, output streams directly from the existing engine; use Ctrl+C to interrupt, then `/resume`. Slash commands are available between runs, not during active execution. Approval remains the original letter-based menu. Optional rich and prompt_toolkit are installed in a dedicated venv; plain input/output fallback is available. Existing config is preserved. No full-screen dashboard or live slash-command processing yet. Engine and config are unchanged from v1.0.

## v1.1.1: Project selection

`forge /path/project` or `forge -C /path/project` opens the interactive shell.
`forge /path/project --prompt "Fix build"` starts a task; `--continue` selects the latest modified task, `--resume` offers task selection. Existing `forge "Fix build"` syntax remains supported. Explicit missing paths fail. Inside Git, the repository root is used; outside Git, the selected directory is used and Git checkpoints are skipped. No repository is initialized automatically. Relative file arguments are resolved after changing directory. Real OpenCode end-to-end execution has not been tested for this release.

## v1.2 — Project rules
Rules discovery is enabled by default even with an existing config. `/rules` lists discovered paths and scopes. Each pending step (including planning and final review) writes PROJECT_RULES.md in its plan directory. Agents must read applicable files and report PROJECT_RULES; missing acknowledgement triggers artifact recovery. Nested AGENTS.md/CLAUDE.md are scoped to their directories. JSONC and remote OpenCode instruction references rely on the agent/OpenCode; the scanner does not fetch remote URLs. Rules are refreshed between steps, not during an active step. Acknowledgement is a report marker, not proof of reading or compliance. Previously accepted steps are not reopened. Configure projectRules in config.json to override defaults; additionalFiles supports local glob patterns. No OS sandbox is added.

## v1.2.1 — Compact output
Default output hides raw OpenCode JSON, retains full output logs and metrics, shows agent starts, failures, review decisions and a heartbeat every 60 seconds. Context warning appears once per launch. `forge --verbose` or `/verbose` restores detailed output; `/logs` remains available. Plan approval is unchanged.

## v1.2.2 — Agent visibility
Planning roles, actual attempt model, scoped rule paths and reported acknowledgement/reviewer verdict are visible in compact mode. Acknowledgement is not proof of compliance.

## v1.3 Preview

Live tool events and elapsed time since last event; `--quiet` hides tool events, `--verbose` retains raw output. `/agents`, `/skills`, `/workspace` show project metadata. Before execution, confirm the existing branch. New branches/clones/worktrees must be prepared separately with the project's approved bootstrap; no automatic execution of hooks or bootstrap scripts.

For trusted external configuration symlinks, explicitly set `projectRules.trustConfigSymlinks` to `true` in your existing config. Review targets first. Native OpenCode settings remain in force; Claude hooks are not ported. Agent selection is explicit via `projectOrchestration.agents`, keyed by `planner`, `plan_reviewer`, `executor`, `reviewer`, `final_reviewer`, with names from `.opencode/agents`. Without mapping, default OpenCode agent is used. Example for a sample project:

```json
{"projectRules":{"trustConfigSymlinks":true},"projectOrchestration":{"agents":{"planner":"sample-implementer","plan_reviewer":"sample-reviewer","executor":"sample-implementer","reviewer":"sample-reviewer","final_reviewer":"sample-reviewer"}}}
```

Merge these keys into existing configuration; do not replace quota settings. Rules and skill scopes are advisory; no OS sandbox or automatic per-step specialist routing. Real OpenCode end-to-end testing pending.

## v1.3.1 terminal UI
TTY-only ANSI role/status colors, a single refreshed activity line with elapsed time and last event, colored interactive prompt and existing slash completion. `forge --no-color` or `NO_COLOR=1 forge` disables colors and the live line; redirected engine output remains plain. `--quiet` hides tool events and heartbeat; `--verbose` retains raw events. Full logs remain unchanged. No new dependencies. No expandable log widget or theme selector; uses terminal ANSI palette. Existing workspace and orchestration limitations remain.

## v1.3.2 activity
Animated ASCII spinner during OpenCode runs and timed waits, explicit input prompts, Git/rules preparation messages. Non-TTY output uses plain status messages. No change to execution policy.

## v1.3.3 — установка и справка

`./install.sh` добавляет PATH в профили Zsh (включая ZDOTDIR) или Bash, не меняя существующие настройки completion. Повторный запуск не добавляет повторный блок. `./install.sh --no-path` отключает изменение профилей. Для альтернативного имени: `./install.sh forge-ai`. Проверки login/interactive shell могут запускать пользовательские startup scripts. Откройте новую вкладку терминала Android Studio; при необходимости перезапустите IDE. `forge doctor` показывает окружение без создания задачи. `/doctor ID` сохраняет проверку конкретного плана. `forge --help` и `/help` содержат команды и примеры. Движок и конфиг не изменены.

## v1.4
Workspace confirmation precedes planning, including resumed unplanned tasks. New workspace option stops for manual project bootstrap; it does not create or transfer tasks automatically. Compact output shows relative paths, short model text and subagent events when emitted by OpenCode. No nested event subscription: silent child activity cannot be inferred. Excludes trash and synced skill directories; conditional catalog remains available via /rules, relevance selection is prompt-based. Existing configuration and task state retained. Shell descriptions are shown instead of potentially sensitive raw commands.

## v1.4.1 — OpenCode only
Discovery excludes Claude, Cursor and Copilot instructions, including symlink targets and explicit references. README and CONTRIBUTING are not automatically registered. OpenCode subprocesses receive OPENCODE_DISABLE_CLAUDE_CODE=true; native behavior depends on installed OpenCode version. Existing config and task state are preserved. Previously generated plans and logs are not rewritten; restart planning if they contain obsolete instructions.

## v1.5 — Workspace bootstrap and configuration

Choose N at workspace preflight to confirm base ref, tracker key and short name. The project OpenCode bootstrap agent is used if discovered; otherwise a standard Git worktree is used only when no bootstrap policy is detected. The resulting root, branch, HEAD and origin are verified. The original task is retained with a redirect; the new workspace receives a copy. Existing source changes are not transferred. Resume from the original task follows the redirect. Configuration is merged recursively in increasing priority: defaults, global engine/config.json, project .forge/config.json, project .forge/engine/config.json. Both project config files are copied at their original relative paths; conflicting destination files stop the transfer rather than overwrite. The global engine is not copied. The engine reloads these configuration layers between steps. OpenCode bootstrap execution is not sandboxed; project script conflicts must be resolved first. Real OpenCode bootstrap and end-to-end workspace transfer have not been tested; configuration transfer and subprocess arguments have unit tests.

### v1.5.1
Workspace and approval prompts use the same input reader as the interactive shell. Base ref defaults to the current branch (Enter or C). Tracker key and next part name are suggested from the current branch; Enter accepts, '-' clears tracker key. Final creation still requires explicit confirmation. Suggestions are local heuristics, not tracker queries.

## v1.5.2
Workspace bootstrap uses explicitly approved Git worktree fallback, without invoking an AI agent. Missing script references are reported before creation. Existing failed journals can be retried if both target and branch are absent. Referenced untracked Markdown/text/PDF inputs are copied only after approval. Existing OpenCode configuration is copied where absent; arbitrary project scripts are not executed automatically. Bootstrap subprocess output is retained in workspace-bootstrap.log; TTY spinner shows elapsed time. Custom bootstrap contracts still require manual execution or explicit fallback approval.

## v1.6
Independent activity indicator during workspace resolution, OpenCode model discovery (before planner output), project rule discovery and Git checkpoint. Silent operations animate on a TTY; redirected output receives plain status messages. Existing workspace transfer and configuration behavior unchanged.

## v1.6 — изменения и ограничения
- Черновик нового плана хранится в planning/<id>/draft; принятый старый черновик восстанавливается при resume без вызова модели, если состояние planning содержит accepted 01. Пользовательское утверждение по-прежнему обязательно.
- Валидация черновика до ревью и при публикации; диагностика файла. Режим planningGranularity: compact, balanced (default), granular.
- Проверка workspace перед агентом, запрос делегирования subagent через task вместо --agent. Фактическое делегирование зависит от OpenCode; не подтверждается заранее.
- Формат времени, короткие пути, счётчики событий/сжатий и статистика попыток планирования.
- Не реализованы полный сквозной тайминг с простоями, инкрементальное ревью, строгая проверка делегирования, безопасное переиспользование тестов, глобальная координация квот, проверка работающих процессов установщиком. Фонового режима нет. Перед обновлением остановите FORGE.
- Проверено локальными unittest; реальный OpenCode и macOS IDE не проверялись.

## v1.6.1 — восстановление плана

`forge recover a1b2c3d4` ищет принятый planning run среди всех попыток, проверяет последний verdict и структуру draft, публикует план без вызовов модели и без пользовательского одобрения. Затем `forge resume a1b2c3d4` открывает обычное согласование. Короткий ID поддерживается при однозначном совпадении. Незавершённые попытки сохраняются. Старые ревью не содержат хеша черновика: соответствие байтов проверенному плану не доказано, проверьте содержимое перед одобрением. Черновики вне planning run автоматически не восстанавливаются. Уже опубликованный план не перезаписывается командой recover. Для перенесённой задачи запускайте recover в целевом worktree.

## v1.6.2
Revision uses a snapshot of the published plan, separate writable draft, explicit paths and a revision-specific prompt. Failed engine runs retain the published plan. Feedback and `/new` without inline text use multiline prompt_toolkit input (Ctrl+S submits, Esc cancels); feedback requires separate confirmation. Approval uses a radio dialog. Hidden planning entries are ignored. Tool error details are printed in compact mode. No new dependencies. Actual OpenCode permissions and IDE mouse/paste behavior require live verification. Rule discovery and checkpoint reuse, enforced incremental review, full transactional publication and persistent feedback drafts remain future work.

## v1.6.3
Approval and revision confirmation use inline menus, no alternate screen. Arrow keys, Enter, letter shortcuts, mouse selection, Esc/Ctrl+C cancellation. Selected action remains in terminal history. Multiline editor unchanged. Mouse behavior in Android Studio not live-tested.

## v1.7 — Context & Cost Optimization (first increment)
- Deterministic role-specific planning manifest: exact absolute input paths, draft paths, and changed file list for revision reviewer. No shell discovery required.
- Revision starts with preserved audit and empty steps directory; no need to delete old steps. Published plan remains intact until successful review.
- Permission rejection is classified separately and stops automatic retries; no permission overrides.
- Reviewed draft digest recorded and checked on recovery. Legacy plans still require manual verification.
- Existing inline UI and short task IDs retained.
- Not implemented: full context budgets, rule/checkpoint/test caching, semantic diff review, full timing, installer process checks. Manifest is guidance, not a sandbox; OpenCode may load native instructions. No measured token savings yet. Live OpenCode/macOS testing required.

## v1.8 — optimization increment
- Role-specific input manifests for all engine roles; deterministic unified diff for revision review. Native OpenCode instructions remain outside FORGE's control.
- Optional `contextWindows` map (model ID to verified context size in tokens); thresholds 65%/80%, otherwise existing recovery settings. Thresholds guide recovery, not hard provider limits.
- Resumed sessions receive short continuation prompts. Existing rules registry is not rewritten if identical; discovery still runs to detect changes.
- `forge stats ID` includes grouped role/stage token totals, missing measurements, prompt bytes and pre-launch wait for new attempts. Task age is estimated from TASK.md mtime, not active elapsed time. No monetary cost inferred without pricing.
- Installer best-effort active-process detection. Existing config preserved.
- Not implemented: persistent full wall-clock/wait ledger, safe cross-stage checkpoint reuse, test-result reuse, full rule discovery cache, actual provider token comparison, hard context isolation. Revision diff assists independent review but does not guarantee reduced provider input. No live OpenCode tests.

## v1.9 — scoped planning agents
Scoped planners and reviewers can list ZIP entries with `unzip -l path/to/archive.zip` and test integrity with `unzip -t path/to/archive.zip`. Use a single path ending in lowercase `.zip` without extra options. Extraction is outside the allowlist. Executor permissions remain separate.

Explicitly opt in per project by adding `"allowScopedAgents": true` inside `projectOrchestration` in `.forge/engine/config.json`. This authorizes primary planning/review agents with edit access only to their attempt artifacts and (planner only) the current draft. No corporate agent files are changed. Runtime configuration is passed via OPENCODE_CONFIG_CONTENT. Existing global/project restrictions must be respected; verify effective OpenCode policy before approving this option. Source execution remains blocked unless an explicit primary executor has `edit: allow`; do not weaken corporate policy to satisfy this check. Actual OpenCode merge semantics and agent identity are not verified by local tests. No silent fallback is requested, but runtime identity verification is not implemented. Existing plan stays unchanged until reviewed replacement is published.

## v1.9.1 — Unicode permission fix

Scoped edit rules include NFC and NFD spellings of the same relative artifact paths. Existing tasks are not renamed; new task slugs use ASCII. Local preflight checks generated patterns, not the live OpenCode permission engine. Optional shell/read discovery denials do not invalidate otherwise successful artifacts; write denials remain blocking. Full error details remain in output-N.log. No broader edit scope is granted.

62 local tests passed. Live OpenCode/macOS permission checks are still required; this build does not automatically run a model-based write probe.

## v1.9.2
Live metrics use step_finish events, not a live tokenizer. `tokens*` sums reported components (provider accounting may overlap). A fresh scoped-agent launch runs a real CLI permission smoke test before the full prompt; it consumes model quota, logs to permission-probe.log, and fails closed if the expected denial is not observed. Actual agent identity is not independently attested. Registry presentation omits hashes; discovery still runs. Existing revision diff review remains in place. Persistent wait-category timing, rule discovery cache and measured cross-version savings are not complete. Real OpenCode integration requires validation on the target machine.

### 1.9.2 completion update
Persistent `timing.jsonl` records completed agent, quota, retry, spacing, safe pause, permission probe and approval/feedback intervals. Stats include version/model/role comparisons; legacy metrics are labelled legacy. Rule discovery re-enumerates paths to detect additions/removals and caches content hashes by file identity and metadata. Live metrics include input/output/reasoning/cache counters. CLI agent registry is checked before scoped write probe. The actual runtime agent identity and full permission semantics remain unverified without a real OpenCode installation; the probe fails closed. Timing does not reconstruct historical waits or abrupt process kills. Incremental review uses deterministic diffs plus independent coverage review, not automatic acceptance. No measured savings claimed.

## v1.9.3 — deterministic planning validation
Before plan review, validation.py records draft structure, audit byte equality, progress status and Git tree differences in planning/<id>/VALIDATION.json. Git checks cover the checkpoint's tracked and nonignored scope, not ignored files. Invalid structure/progress or project changes block review. Semantic review remains independent. No extra model calls for validation. Real OpenCode integration and token savings remain unverified.

## v1.9.4 — executor permissions

Uses `opencode debug config` to read the effective agent definition; refuses incomplete JSON or missing prompt. Creates a temporary `forge-executor` via per-process config, preserves the original prompt and explicit edit/bash denials from both layers. Interactive approval (`ALLOW`) is required for promoted ask rules. Bash wildcard ask is denied by default; configure `projectOrchestration.executorBashAllow` with specific approved command patterns (e.g. `./gradlew *`). Approval is in-memory for the engine run. No project agent file is modified. Registry presence is checked, but actual executor tool permissions and session identity have not been tested with a real OpenCode installation. Existing scoped planner/reviewer probes remain. If debug config is truncated, execution blocks rather than guessing permissions. No new dependencies.

## v1.9.5 — Effective config diagnostics

Read complete UTF-8 CLI output with a 120-second timeout. Distinguish CLI exit, JSON parsing, missing agent and unsupported mode. Custom prompt is optional; preserve the OpenCode default. Check executor permissions before checkpoint and recheck before launch. No raw config or secrets printed. No fallback to partial config. Existing plans and approvals remain unchanged. Real OpenCode integration remains to be verified on the target machine.

## v1.9.6 — File-based effective configuration capture

`opencode debug config` now writes stdout and stderr directly to private temporary regular files, avoiding the observed 128 KiB pipe truncation. Full UTF-8 JSON is parsed after process exit. Invalid output still blocks execution; no permission bypass or config dump is introduced. Existing tasks and approvals are unchanged. Regression test launches a real simulated CLI producing more than 128 KiB and verifies regular-file descriptors. Actual macOS OpenCode compatibility requires a local run.

## v1.9.7 — Interactive permission approval

Permission configuration capture and registry checks have separate synchronous busy scopes. Both stop and join their spinner before interactive approval. The foreground menu defaults to refusal; select approval with Down + Enter or A. Escape cancels. Duplicate requested rules are removed, retained edit/bash denials are displayed, and approval is cached in memory by effective policy fingerprint for the current engine process. User input and technical permission checks are recorded separately. Quota ASK_USER uses the same foreground menu. Existing task approvals and corporate files are unchanged.

Regression tests include real pseudo-terminal arrow navigation with prompt_toolkit, simulated OpenCode configuration and registry, repeated approval, and distinct input failure outcomes. Actual macOS/OpenCode integration is not tested here.

### v1.9.8
Temporary agent verification uses structured `opencode debug config` with regular-file capture and the same environment as execution, instead of parsing human-readable `agent list`. Checks mode, prompt and permissions before asking for consent. Fails closed on differences. Regression tests include a subprocess CLI double; actual OpenCode/macOS and runtime agent identity are not verified. No persistent config changes. If structured verification fails, the exact missing agent or differing field is reported; no automatic file-based fallback is attempted.

## v1.9.9

Run `forge permissions` interactively in the project to enroll an exact temporary executor policy. Then use `forge resume ID --unattended` or `forge "task" --unattended`. New tasks use the current workspace; an existing workspace mismatch stops execution. Plan approval is automatic in this explicit mode. Quota waits remain bounded. Missing or changed permission profiles stop before planning; no permission dialog is opened. Profile lives in `.forge/executor-approval.json`; delete it to revoke enrollment. No corporate files are changed. The profile hashes ordered effective policies and agent definition, not credentials. The executor configuration is reused within each step, refreshed at the next step. Required artifact paths are checked locally against ordered patterns; this is not a real OpenCode write probe for the executor. Git command syntax is instructed, not rewritten. Optional denied calls with missing artifacts block rather than retry blindly. Generation-length recovery starts fresh at the soft context threshold. Cache read share and summed token fields are estimates, not provider billing metrics. Automatic material replanning after execution is not implemented; existing bounded review corrections remain. Native OpenCode injected context and real macOS execution require validation. No new dependencies.

## v1.9.10 — executor permission smoke test
Before the first launch of each executor attempt, FORGE uses the actual OpenCode CLI, selected model and temporary agent to edit a disposable file and write both required artifacts. It checks tool events and file contents, removes known probe contents, and blocks on failure. A protected write is tested when an existing non-symlink build/.gradle/generated directory matches an explicit denial; otherwise the negative test is reported as unavailable. Probe logs are retained. The probe consumes model quota; no actual OpenCode installation was available for local integration testing. A successful probe is not a guarantee of permissions for every source path or later session. Existing planner/reviewer probes run once per attempt.

## v1.9.11 — runtime permission propagation

Executor launches now explicitly select the temporary default agent and pass the approved edit/bash policy through OPENCODE_PERMISSION as well as the agent definition. Other global rules are retained. Existing OPENCODE_PERMISSION overrides are refused rather than silently replaced. Approval fingerprints are versioned; run `forge permissions` again before unattended execution. The real edit/write probe remains mandatory. This is a candidate fix for the observed runtime ask/auto-reject, not a confirmed fix on macOS. Runtime global rules may affect delegated agents; do not use delegation to circumvent their restrictions. No real OpenCode binary is available in the test environment.

## v1.9.12 — autonomous executor

Executor edit and bash wildcard ask rules become allow without a permission menu or saved approval profile. Explicit denials are retained and placed after allowances. `forge permissions` now checks configuration only. The temporary agent is checked using both `debug config` and `debug agent` (ordered rules), then the real edit/write probe remains mandatory. Planning and review agents retain artifact-only edit permissions and restricted shell access. No corporate configuration files are modified. Existing tasks and plans remain unchanged. Broad shell access is not a security sandbox; use only in trusted workspaces. Live OpenCode/macOS behavior requires verification on the target machine.

## v1.9.13 — original executor override
Executor uses the configured original agent name and mode with process-local
OPENCODE_CONFIG_CONTENT permissions, not a synthetic forge-executor. Existing
explicit denials and real edit/write probes remain. Planner and reviewer scope
is unchanged. No task migration or replanning is required.

## v1.9.14 — single review owner
Executor receives an explicit FORGE orchestration notice on every launch, including retries. Task delegation is denied in the process-local original executor policy and checked through debug agent. Independent reviewer remains mandatory for ACCEPTED. If corporate policy specifically requires internal review and cannot accept external review, executor must report BLOCKED. No changes to corporate files or approved plans. Existing sessions should be stopped before installing. Live OpenCode behavior is not tested here.

Resume recovery: if the previous blocked executor attempt has exit 0, valid DONE artifacts, required rules acknowledgement, an existing baseline and a logged delegation denial without mandatory edit/write denials, reuse its report and run independent review. No automatic acceptance. Otherwise normal execution recovery applies. Task denial alone is nonfatal only with valid artifacts and successful execution. Corporate internal review requirements must still be respected.

## v1.9.16
Fix scoped agent task permission preflight; recover unique validated executor attempt after legacy reviewer KeyError and retain recovery reference across reviewer failures.

### Reviewer Git inspection
Scoped agents allow the exact read-only commands `git rev-parse HEAD` and `git ls-files --others --exclude-standard`, in addition to existing status/diff/log rules. No new source-edit or Git mutation permissions are granted.

## v1.9.17
Shared scoped read-only Bash policy: ls, pwd, cat, head, tail, wc, file existence checks and additional Git inspection. Explicit shell metacharacter and output-option denials are defense in depth, not an OS sandbox. Builds remain executor-only.

## v1.9.18

All role launches and retries instruct agents to supply a non-empty `compress.topic`. Metrics count successful compactions only and separately count recovered compress argument errors. Permission handling is unchanged.

## v1.9.19

Allow read-only `git ls-files` with arguments and pathspecs in scoped agents. Existing shell deny patterns remain. Regression test covers quoted multiple pathspecs.

## v1.10.0 — Quality Gates

Default `qualityGates.mode: auto` adds project-neutral planning, implementation and independent review instructions for unit, integration, UI, screenshot, E2E, contract, build, static analysis, security and custom checks. Existing approved plans are not rewritten. Project rules determine test frameworks and applicability. Required deferred checks must be resolved at final review. Never update screenshot baselines just to hide a failure.

For deterministic execution, configure trusted commands explicitly in `.forge/engine/config.json` (or global engine config). Example (replace with actual project commands):

```json
{"qualityGates":{"mode":"auto","checks":[{"id":"unit","type":"unit","stage":"step","steps":["02"],"argv":["./gradlew",":module:test"],"required":true,"timeoutSeconds":1800},{"id":"visual","type":"screenshot","stage":"final","argv":["./gradlew",":module:verifyPaparazziDebug"]}]}}
```

Commands run directly as argv, without shell expansion, in the project root. Only configure trusted commands: this runner is not an OS sandbox and does not apply OpenCode permissions to these explicitly configured commands. Step checks without `steps` run at every non-final step. Final checks run at the final integration step. Logs and measured exit codes are stored in `runs/NN/quality-*/QUALITY_GATES.json`. Required failures return to executor within the existing review limit; unavailable commands, timeout and required manual checks block. Omit `argv` to declare a manual check (required manual checks block until the project owner changes the configuration; no manual attestation UI yet). Optional failures are visible to the reviewer. `off` disables FORGE-specific gates, not project requirements.

Set `kind` to `fixer` for commands authorized to edit source, and to `validator` for checks that must leave source unchanged. Existing gates and discovered Gradle checks default to `validator`. Within each attempt, FORGE runs fixers in configuration order, then validators on the resulting files, then independent review with both sets of results. Required fixer failures prevent validation and review of that attempt. These roles describe the contract of each trusted command; the runner uses the same process permissions for both.

Use `changedPaths` to match one or more case-sensitive globs against Git paths relative to the project root. In these globs, `*` can cross directory boundaries, so `module/src/*.kt` covers nested Kotlin files under that directory. Step gates compare against the start-of-step snapshot, including untracked files. Final gates and standalone `quality run` / `quality preview` compare against HEAD and include nonignored untracked files. Validators use the paths after fixers run. With no matches, the gate records `NOT_APPLICABLE`, which is excluded from required failures.

For file-aware tools, place the standalone token `{changedFiles}` in `argv`. FORGE expands it into separate `./`-prefixed arguments for matching existing regular files. Deleted paths can trigger a gate without the token. To keep lint scoped to one file, use a command that accepts file arguments, such as a project-owned wrapper around a file-aware formatter or linter. A path condition alone only controls whether a command runs; a Gradle lint task still uses its configured scope.

```sh
forge quality add kotlin-format --kind fixer --stage step --changed-paths 'module/src/*.kt' --command './tools/format-kotlin {changedFiles}'
forge quality add kotlin-check --kind validator --stage step --changed-paths 'module/src/*.kt' --command './tools/check-kotlin {changedFiles}'
forge quality preview --step 02
```

Replace the example wrapper paths with actual project commands. `forge quality preview --final` previews final gates. Use `forge quality edit ID --changed-paths` to clear the path condition after removing the file token from the command.

Automatic discovery is prompt-based: no automatic execution of model-generated commands, no machine verification of unconfigured checks, no structured per-check attestation for agent-run checks yet. Previously accepted steps are not reopened. No additional LLM agent or dependency. Existing reviewer Bash policy unchanged.

### v1.10.2 — Quality CLI

`forge quality init` proposes recognized npm scripts without executing them; confirmation saves candidates. `forge quality list` shows effective config; edits save a project-local snapshot of the effective gates, preserving unrelated settings. `forge quality add unit --type unit --command './gradlew :module:test'`, `forge quality edit unit --stage step --steps 02 05`, `forge quality remove unit`, `forge quality run --step 02`, `forge quality run --final`, `forge quality status`. Use `--yes` for explicit noninteractive run/init/remove. Commands are trusted and run without a shell. `/quality` is available in interactive mode. Standalone runs do not approve task steps. No new dependencies.

## v1.10.2 — explicit project setup and permission diagnostics

Run `forge setup` (or `/setup` in the console). Before planning or resuming, missing scoped-agent consent or executor configuration triggers the same setup proposal. Accept explicitly to save `.forge/engine/config.json`; existing settings are merged, not replaced. Unattended mode never grants missing permissions automatically. Default executor is OpenCode `build`, with the existing autonomous edit/bash policy and explicit denials preserved. Model and quality settings are inherited; check these for your provider. Planning/review remain artifact-only. Invalid JSON and common invalid config types report the file path. All agent run calls explicitly pass the canonical workspace via `--dir`; scoped probes retain debug config/agent checks and report failed paths, tool errors and the absolute log path. Actual OpenCode/macOS behavior must still be verified; no claim that the original failure is conclusively fixed.

## v1.10.3 — diagnostic commands
Scoped agents receive a PATH availability inventory (no execution of discovered tools) and instructions to use separate shell calls. Exact version and lookup commands for common toolchains are allowed; shell chaining remains denied. FORGE already validates verdict.json using json.loads; agents should not repeat this with json.tool (arbitrary JSON files are not automatically validated). Optional denied tools are reported when required artifacts pass existing validation; this does not certify missing evidence. Custom literal commands can be added in projectOrchestration.scopedDiagnosticCommands, e.g. ["mytool --version"]. Only add trusted commands: this policy is not an OS sandbox. Wildcards and shell operators in custom commands are rejected. Filesystem diagnostics are deliberately limited to exact current-directory commands. OpenCode matching on macOS requires live verification.

### v1.10.4 — edit recovery
All role launches and continuations instruct agents to reread the target after an oldString mismatch, retry against exact content and verify by reading. Metrics recognize a later successful edit/write of the same exact path in the same session and launch log as a recovered mismatch. This is a tool-level signal, not proof of semantic correctness. Other paths, sessions and permission denials do not resolve the error. Artifact validation and independent review remain mandatory; no permissions changed.

## v1.10.5

Full plan preview uses a blocking less pager (q returns), or printed text with an Enter confirmation if unavailable. Includes task, audit, overview, architecture, protocol and all steps. Viewing does not approve or regenerate the plan.

## v1.10.6

- Executor configuration preflight runs before planning/approval on normal and unattended task launches (not `--plan-only`). It is repeated at execution time; no extra model call is made by this configuration check.
- Failed preflight reports baseline vs temporary override, exit code and filtered stderr. The task's `executor-preflight.log` contains the same filtered error; raw config is not saved. Sensitive-line filtering is best effort, review logs before sharing.
- Built-in `build` keeps its default prompt instead of replaying the resolved prompt as configuration. Wildcard permission maps with only `*` are normalized to scalar actions; ambiguous wildcard maps fail closed. Explicit edit/bash denials are retained.
- If the baseline `opencode debug config` omits `agent` for the built-in executor `build`, FORGE checks its resolved mode and permissions with `opencode debug agent build`. The temporary executor definition must still pass both configuration and resolved-permission checks.
- Existing approved plans remain intact. Real edit probes and scoped planner/reviewer probes still run at their normal stages. This is not a full live readiness check of every role or model.

## v1.10.7 — versioned installation
`./install.sh` installs code and a separate virtual environment into `~/.forge/versions/1.10.7`. The launcher resolves `current` once and uses that physical release path for the lifetime of the process. Installation and selection are serialized by `install.lock`; `current` is replaced atomically. Existing legacy engine and venv are retained untouched (except creating a missing global config). Existing global configuration remains at `~/.forge/engine/config.json` and is shared, not versioned. No release is automatically deleted or overwritten. `forge versions` lists ready releases, `forge upgrade /path/to/extracted/release` installs a local release, `forge rollback [version]` selects an installed release for subsequent launches. The first migration does not register the legacy release as a rollback target. Use its original Python and engine paths if needed. Upgrade accepts trusted local installers only. Task state is shared and not migrated; do not run two versions on the same workspace concurrently, and do not assume future state formats are backward compatible. Old installers are not version-aware. An interrupted install may leave an incomplete release directory requiring manual cleanup after confirming no installer is running. No background service. macOS installation not tested.

## v1.10.8 — terminal and concurrent observation

`forge status [ID]`, `forge stats [ID]`, `forge report [ID]` and `forge tasks` read snapshots without acquiring the project or runner exclusive lock. Status defaults to the latest modified task directory and supports unpublished planning runs. `forge status [ID] --watch` prints a snapshot every five seconds; Ctrl+C stops only the observer. The last log age is not a process liveness guarantee. New agent launches record engine PID, version, role, model and start time in state. Older processes do not provide these fields. Mutating task operations still use the exclusive project lock. Terminal live updates and normal output share a lock, and the status line is restored after messages. Raw logs remain unchanged. No macOS terminal integration test was performed.

## v1.10.9 — persistent confirmation menus

Critical choice menus now use plain text and explicit letter input, without ANSI redraw or prompt_toolkit application. Empty Enter never approves a plan. Ctrl+C or EOF cancels. Full plan viewer remains unchanged. This intentionally removes arrow-key navigation from choice menus.

## v1.10.10

Built-in agent permission reconstruction now emits scalar actions for wildcard-only rules, including `question`, preserving patterned denials. Explicit edit/bash/task policies remain unchanged. Regression test checks the temporary config before registration. Live OpenCode/macOS validation is still required.

## v1.11.0: Gradle quality discovery

`forge quality discover` runs wrapper `tasks --all` (configuration may download dependencies). `forge quality configure` explicitly approves the discovered module tests/compilation; `refresh` updates the candidate catalog, not the approved policy. `--tasks-file PATH` imports a trusted local Gradle task listing instead. `forge quality preview --final` shows proposed checks and uncovered paths against HEAD. `forge quality run --yes --final` executes approved checks. Existing manual gates remain. Step selection uses the step checkpoint, final selection uses HEAD; untracked files are included conservatively. Forge verifies the approved catalog against the task workspace before starting each execution step and again before running automatic gates. A new worktree or a build configuration change can invalidate the catalog. Run `forge quality refresh` and `forge quality configure` in the task workspace before resuming. No CI commands or screenshot recording are executed automatically. Detekt, ktlint, migrations, screenshots, dependency impact and custom source-set mapping require separate configuration/review. Discovery currently supports Gradle wrapper projects with conventional module paths; existing npm init remains available. Uncovered paths are reviewer evidence, not successful checks.

## v1.12.0 — onboarding and artifact recovery

Run `forge` in a new project: setup precedes task input. `forge setup` or `/setup` reopens the wizard. Existing configured projects are not automatically migrated. The wizard shows inherited models, quotas and recovery, asks for executor consent, optionally discovers Gradle tasks (executes project build configuration) or npm scripts, asks separately before enabling gates, and checks executor configuration before saving. No model health probe or full role readiness check is performed during setup. Other build systems retain manual gates. Existing settings are preserved; no permission expansion beyond the existing executor policy.

Optional tool permission rejection with exit 0 and missing artifacts now enters bounded fresh-session artifact recovery. Mandatory write denials still block. Recovery never grants permissions or assumes a successful implementation. Permission errors remain visible in metrics; unrelated successful shell calls are not proof of recovery. Resume existing tasks normally; no plan regeneration required.

## v1.12.1 — provider-neutral distribution

Install with `./install.sh`, configure OpenCode authentication separately, then run `forge` in a trusted Git repository. The setup wizard lists available models and asks for explicit executor and reviewer selections when not already configured. No provider, paid model or fallback is selected automatically. An empty `models.allowedProviders` permits any provider for explicitly selected models; a nonempty list restricts selection. Existing configuration is preserved on upgrade. Use `forge setup` to revisit setup; configured models are retained unless changed in configuration.

The default schedule has no restricted days, uses UTC, and has no configured RPM/TPM budget. RPM/TPM fields are informational, not request-level enforcement. Provider rate-limit responses still trigger bounded retry/wait behavior. Configure your own schedule and limits privately if needed.

Keep runtime `.forge/` state, local OpenCode configuration, credentials and logs out of public repositories. Review the source and Git history before publishing. The release scanner is a heuristic check, not a guarantee of confidentiality. Supply private forbidden terms from a file outside the repository when checking a release. No license is selected by this distribution; the repository owner must choose a license before offering open-source reuse.

## v1.12.2 — repository layout

Runtime code and defaults are in `src/`, tests in `tests/`, release tooling in `tools/`, and architecture notes in `docs/`. Install from the repository root with `./install.sh`. The installed layout remains unchanged for rollback compatibility. See [architecture](docs/architecture.md). Scan release archives with `python3 tools/release_check.py /path/to/release.zip`.

`forge resume`, `forge --resume` и `/resume` без ID продолжают единственную незавершённую задачу текущего проекта сразу. Если задач несколько, FORGE показывает список, где указан текущий или следующий непринятый шаг и время изменения `PROGRESS.md` по местному времени. Задачи без опубликованного плана помечены как планирование. В списке выберите номер задачи. Enter без номера отменяет выбор. Для прямого запуска используйте `forge resume ID`.

Если `forge feedback "текст"` предлагает выбрать задачу, список также показывает шаг и время изменения `PROGRESS.md`. Завершённые задачи отмечены в списке, а замечания добавляются к следующему непринятому шагу.

Если проверка прогресса планирования завершилась ошибкой, откройте указанный `PROGRESS.md`. Единственная строка этапа должна начинаться с `| 01 | DONE |` после завершения работы планировщика. Пояснения указываются в колонке Notes. В `VALIDATION.json` сохранены распознанные статусы.

The full test suite exercises interactive menus with `prompt_toolkit`. From the repository root, run it in a virtual environment with that dependency installed.

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install 'prompt_toolkit>=3,<4'
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

### Выполнение и восстановление

Внутри одного запуска движка `min_gap` задаёт минимальный интервал между стартами
агентов и проверок разрешений. Время работы предыдущего вызова входит в интервал.
Первый вызов стартует сразу. Ожидание квоты и задержки повторных попыток сохраняются.
Значение `stepDelaySeconds` по умолчанию равно 0. Явные настройки сохраняют силу.

Успешная проверка записи исполнителя переиспользуется в памяти процесса при совпадении
проекта, модели, конфигурации, окружения, исполняемого файла и набора проверяемых
каталогов. Разрешения текущих путей проверяются при каждом запуске. Для планирования
и ревью проверка записи выполняется заново.

- Перед сборкой исполнитель получает инструкцию сверить реализацию с архитектурой.
  Каждые 40 итераций и перед сжатием контекста он должен обновлять черновик отчёта.
- Движок сохраняет `output-N.progress.json` каждые 40 итераций, при событии compress
  и после запуска. Индекс содержит недавние пути записи и статусы инструментов.
  При продолжении агент должен проверить фактическое состояние работы.
- Для продолжения сессии учитывается последняя оценка входного контекста.
  Если она недоступна, используется пиковая. Обе оценки сохраняются в метриках.
- Если в готовом отчёте пропущен только раздел PROJECT_RULES, временная роль
  `forge-artifact-repair` получает доступ к записи только отчёта и вердикта.
  Она может сохранить исходный статус или вернуть BLOCKED. Независимое ревью сохраняется.
- В метриках запуска доступны `recoveryMode`, `probeCacheHit`, `iterations` и
  `repeatedReads`. Счётчик повторов учитывает одинаковые путь, смещение и лимит
  чтения за один запуск и сбрасывает историю пути после наблюдаемого edit или write.
  Изменения через shell могут влиять на точность счётчика.

## 1.13.0 — восстановление и контроль проверок

Вызовите `forge stats ID` для локального отчёта. Команда `forge stats ID --anonymous > performance.json` сохраняет числовые показатели и фиксированные категории без путей, имён моделей, текстов ошибок и команд. Обычный stats и содержимое .forge могут содержать приватные данные.

Исполнитель сохраняет согласованную роль. При пропуске артефактов и признаках проделанной работы FORGE пробует ограниченное восстановление. Независимые проверки плана, реализации и всей задачи остаются обязательными. После прерывания используйте `forge resume ID`.

Финальные проверки учитывают изменения с первого снимка задачи. `forge quality status` показывает последний сохранённый результат. Для обязательного валидатора можно указать `--json-report build/check.json` при добавлении или редактировании проверки. Команда должна заново записать JSON с полем `"passed": true` и успешно завершиться. Отчёт должен находиться в игнорируемом каталоге сборки.

Пример **фрагмента** проектного `.forge/engine/config.json`. Сохраните имеющиеся поля. Список checks из более позднего слоя полностью заменяет ранний список.

```json
{
  "qualityGates": {
    "requireFinalValidator": true,
    "batchGradle": false
  },
  "recovery": {
    "progressInterval": 40,
    "stalledIterations": 40,
    "repeatThreshold": 8,
    "compressionThreshold": 3
  }
}
```

По умолчанию requireFinalValidator выключен. Включайте его после настройки обязательного финального валидатора. Тогда пустая выборка, только исправления или только необязательные проверки заблокируют завершение. При включённом batchGradle совместимые автоматически выбранные задачи утверждённого каталога запускаются одним процессом. Для проверенной карты зависимостей добавьте в qualityGates поле `"dependentModules": {"core": ["ui"]}`, где все пути есть в утверждённом каталоге. При изменении core движок добавит проверки ui и зависимых от него модулей. Без карты зависимости не угадываются.

Для обновления используйте `forge upgrade /path/to/extracted-release` или `./install.sh --no-path` из нового каталога исходников. Проверьте `forge versions`. Существующие настройки и задачи остаются на месте. Запущенные процессы продолжают работать со своей версией. Вернуться можно через `forge rollback 1.12.15`, если эта версия установлена.

См. [аудит](docs/optimization/audit.md), [план](docs/optimization/plan.md), [архитектуру](docs/optimization/architecture.md), [методику](docs/optimization/benchmark-methodology.md), [результаты](docs/optimization/results.md) и [ограничения](docs/optimization/limitations.md).

## Report drafts on retry
Retry prompts distinguish the new output path from the previous draft. FORGE points to the archived `report-before-<launch>.md` when a nonempty regular draft exists in the attempt directory. Otherwise it tells the agent to skip looking for a draft. The agent is instructed to write the new `report.md` before reading it.

## Executor artifact paths
If an implementation executor creates `runs/<step>/<attempt>/report.md` or `verdict.json` in the workspace root, FORGE can relocate the file into the task before validation. The path must be new for this launch and the bytes must match a completed OpenCode write in the current session and launch log. Existing destinations, symlinks, hard links and earlier runs are excluded. Normal validation, project rules, gates and independent review still apply. Resume does not automatically trust artifacts from a previously blocked process.
