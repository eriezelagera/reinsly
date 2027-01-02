# Project configuration

No file is required. Inside a Git checkout use its root, otherwise pass `--root` before the command. A present `.reinsly/config.toml` must declare schema 1 or 2.

## Shared hook ownership

Schema 1 preserves existing routing. Schema 2 starts with each PreToolUse route off.
Set only the routes the project wants Core to handle. These keys are project-only.
The existing event switches, provider preferences and fallback checks still apply.
The PreToolUse switch takes precedence. SessionStart and PostToolUse keep their
existing defaults, so carry forward explicit event switches during migration.

```toml
schema_version = 2
hooks.session_start = false
hooks.pre_tool_use = true
hooks.post_tool_use = false
hooks.routing.shell = true
hooks.routing.markdown = true
```

Other boolean routes are `semantic`, `logs` and `apple`. Use `reinsly explain --json`
to check the source, parent event and effective switch. Core ownership means
the route is selected. It does not prove delivery or detect other hook owners.
An unassigned route may still be handled locally. Install a compatible reader
before editing the project and restore compatible settings before rollback.

With schema 2, `profiles = ["apple"]` and `hooks.routing.apple = true` select
Core's Swift patch and MobileBuildMCP build/test reminders. Check destinations
again after a change even when the hint is suppressed. Preferred MobileBuildMCP
allows a configured xcodebuild fallback. Only a required provider in block
mode denies recognized direct builds. Apple registers no hooks.

### Session and guard options

In schema 2 the project may enable `hooks.session.presence`, `freshness` and
`slice` independently. They default to false. Presence checks configured RTK,
MDQ and Serena command names on PATH without running them. The freshness cue
reports observation time only. Verify identity and original start privately.
The slice reminder runs at startup or fork, without inspecting prompts.

```toml
schema_version = 2
hooks.session = { presence = true, freshness = true, slice = true }
hooks.protected_branches = ["main"]
hooks.guards = { branches = "warn", tracked_edits = "warn", pr_titles = "warn", subagents = "off" }
```

Each guard supports `off` (default), `warn` once and `block` on every match.
Use explicit branch names. Keep authoritative repository protections in place.
See [coverage and limitations](validation.md#hook-boundaries).

### Optional Stop checks

Only schema 2 projects can enable Stop. All options default to false.
Keep Stop off when another owner already runs equivalent checks or handles
continuation. Test advisory mode first.

```toml
schema_version = 2
hooks.stop = true
hooks.validation.whitespace = true
hooks.validation.structured_files = true
hooks.validation.retry = false
```

With the Apple profile, add `hooks.validation.catalogs = true` for JSON syntax
checks of changed string catalogs. The optional retry asks for one correction
only when the host explicitly reports the first Stop. See [limits](validation.md#hook-boundaries).

## Schema 1 example

```toml
schema_version = 1
profiles = ["apple", "strict"]

[tools.semantic]
mode = "preferred"
provider = "serena"
fallback = ["ast-grep", "text-search"]

[communication]
summary = false
```

Resolve each leaf in order. Shipped default → optional explicit `--personal FILE` (communication and provider IDs only) → selected profiles left to right → project. A later array replaces the whole earlier list. Shipped apple prefers MobileBuildMCP. Strict warns on routing issues and requires validation. Local presets use `local/name` for `.reinsly/profiles/name.toml`. They contain settings only. Profiles cannot include profiles. Do not place private values in these files. Provider identifiers and profile names appear in reports.

| Field | Allowed values |
|---|---|
| tools.<capability>.mode | auto (default), preferred, required, disabled |
| tools.<capability>.provider | Lowercase provider ID, mandatory for preferred and required |
| tools.<capability>.fallback | Ordered provider IDs |
| tools.context.optional_operations | Limit reported optional operations to a subset of the context adapter. Omit to consider all exposed options or set `[]` for retrieval only. |
| policy.required_capabilities | Project-only list, each must resolve to required mode |
| hooks.session_start, pre_tool_use, post_tool_use | Boolean, default on |
| hooks.stop | False in v1, optional in v2 |
| enforcement.tool_routing | guide, warn, block |
| enforcement.validation | adaptive, required |
| continuity.owner | auto, provider, reinsly, none |
| continuity.checkpoint_dir | Optional project-only [private task directory](../plugins/reinsly/references/checkpoints.md), e.g. `.agents/local`. Relative to the owning checkout. Independent of reminder ownership. |
| session.auto_title | Boolean, off by default. Enables task-based titles on the active local Codex thread. |
| communication.verbosity | concise, standard, detailed |
| communication.prefer_tables, communication.summary | Boolean, default on |

Built-in capabilities are shell, markdown, semantic, context and apple_build. Use `explain`, `explain --overrides` or `explain communication.summary --json` to inspect resolved preferences without probing tools. Project restrictions and user authorization always apply separately. Settings cannot install software, authorize fallback outside project policy or make free-form instructions machine-verifiable.

## Harness

With Core installed and its SessionStart hook enabled and trusted, Codex receives a reminder to select the applicable Reinsly skill from the session’s enabled skills and reuse approved helpers. Resolve shared files and commands from that installation. Never search cached copies for a missing skill. No downstream `AGENTS.md` change or explicit skill invocation is needed. The reminder includes exclusions or directs the agent to the configuration for long lists. Set `hooks.session_start = false` to silence all startup guidance.

Both schemas accept these project-only settings in `.reinsly/config.toml`. Keep your existing schema version. Omitting the section preserves the defaults below.

```toml
[harness]
enabled = true
exclude = []
```

With `enabled = true`, all otherwise eligible providers and helpers are available. Set `exclude = ["rtk", "mdq", "serena", "inspect_batch"]` to skip those IDs. With `enabled = false`, Reinsly skips optional providers, helper reuse and new drafts. Existing disabled routes stay disabled. Disabling a required provider is a configuration error.

Use exact, distinct IDs starting with a lowercase letter, up to 64 lowercase letters, digits, underscores or hyphens. Use the provider ID (including local and fallback providers), a script filename without its extension, a contributed helper's folder name or a bundled command such as `compare-log-errors`. An ID shared by several tools excludes them all. No wildcards or paths. Unknown IDs are allowed for project helpers, so check spelling.

Use `reinsly explain harness.enabled` and `reinsly explain harness.exclude` to verify settings. Core filters provider selection, probes and routing reminders. Agents apply the same settings when choosing scripts. This preference does not block direct shell commands, grant permissions or turn off independent safeguards.

## Project checks

Install a reader supporting these optional schema 1 settings first. Neither the built-in profiles nor a personal preference enables governance.

```toml
schema_version = 1

[governance]
mode = "advisory"
levels = ["low", "medium", "high", "very_high"]

[governance.preflight]
low = []
medium = ["scope"]
high = ["scope", "primary_review"]
very_high = ["scope", "direction", "primary_review", "independent_review"]

[governance.postflight]
low = ["focused_tests"]
medium = ["focused_tests", "primary_review"]
high = ["focused_tests", "primary_review", "independent_review"]
very_high = ["focused_tests", "primary_review", "independent_review"]

[session]
limit_hours = 24

[size]
reference = 500
include = ["src/**", "runtime/**"]
exclude = ["src/generated/**", "src/tests/**"]

[naming]
suffix = "[team]"
```

The project defines the risk triggers, decision owner, verification sources and exceptions. Each level needs both rows. An empty list means no checks for that phase. Lists replace earlier lists. Use distinct identifiers beginning with a lowercase letter, up to 64 lowercase letters, digits, underscores or hyphens. Profiles may provide risk tables, naming and sizing. Only the project sets governance mode, session duration and local tool declarations.

| Mode | Effect on project validation |
|---|---|
| `off` (default) | Existing checks and v1 evidence behavior |
| `advisory` | Warn about missing or inconsistent v2 evidence. Existing required capabilities and strict validation still block |
| `required` | Block without matching [phase evidence](validation.md#project-evidence) |

Inspect effective rows and the policy digest with `reinsly explain --risk high --json`. Personal settings cannot supply governance requirements. Shared checks never override a local veto. Omit mandatory shared checks that the project already owns and continues to enforce independently.

The check IDs `delta` and `timing` are reserved for snapshot and preflight verification. Use distinct project IDs such as `team_delta` for other checks. Risk level names are independent of check IDs.

### Project tools

Use a project-only `tools.local_<id>` table per additional capability. Declare up to 32, each with explicit mode, distinct provider, nonempty operations and up to 64 operations in total. Built-ins and reserved diagnostic identifiers cannot be replaced. Local tools have no automatic fallback. See the [optional Apple example](../plugins/reinsly-apple/references/boundaries.md#optional-peekaboo-observation).

```toml
[tools.local_lint]
mode = "preferred"
provider = "team-linter"
operations = ["inspect"]
optional_operations = ["summary"]
```

Use `reinsly doctor --tool-inventory local_lint team-linter inspect summary --json` with observed inventory. Repeat the flag for distinct declarations. Inventory establishes availability only. Use `required` when every project check needs this route. Include it in `policy.required_capabilities` to require that mode and add it to the startup reminder. A trusted project integration must supply aligned operational observations to the validator. Host registration, execution and permissions remain separate.

For in-process checks, supply an `Observation` for the capability’s own provider. Alignment must be the boolean `True`. Supply operations as a tuple of distinct identifier strings. Malformed observations cannot make a required route ready. An unrelated provider’s inventory cannot fill missing evidence. The trusted caller must match each observation to the current physical workspace, provider and task before setting `aligned=True`. Reinsly cannot infer that association from matching provider names. Discard prior observations on a workspace or task switch.

Required routes need an aligned `operational` observation listing every required operation. Callers that previously supplied status alone must now include the operations they verified. Required Apple routes also reject omitted alignment. For MobileBuildMCP, check the returned defaults against the intended project, scheme and destination before supplying `Observation("operational", ("session_show_defaults",), aligned=True)`. Unset defaults leave readiness unverified. Serena requires `serena_repl`, and Context Mode requires both `ctx_index` and `ctx_search`. Successful deep probes report `rtk` and `mdq` respectively. Inventory alone cannot clear these checks.

### Session deadline

The local record stores the original duration with the start and deadline. A contradictory deadline, a reminder recorded before expiry or an incomplete record yields unknown. These checks detect inconsistent state. The project remains responsible for mandatory continuity decisions.

Only an explicit `reinsly session-limit enable` opts the active session in. The optional positive whole-hour setting supplies the duration, otherwise 24 hours. Enable reads local thread metadata for the original start without reading turns. It requires a matching host session and workspace.

Use `session-limit status --json` or `session-limit disable`. Unknown and due exit 2. An owner-only temporary record keeps the original deadline across compaction, branch changes and re-enabling. A new session or workspace has separate state. Losing the record leaves freshness unknown. Use `validate --scope project --require-session-limit` when this session must prove freshness. Disabling reminders grants no exemption from local rules.

## Optional task titles

Set `session.auto_title = true` at the top level of the project's `.reinsly/config.toml` alongside `schema_version = 1`. Check its origin with `reinsly explain session.auto_title`. When the harness allows `session-title`, the existing SessionStart hook cues the agent to use `reinsly session-title "Short task summary"` when the primary task changes. Task detection relies on agent judgment. No extra model request or prompt listener runs.

The command uses the active `CODEX_THREAD_ID` and local Codex app-server metadata. It can title an unnamed main thread or update a title matching its session-scoped digest. Other titles, including automatically generated titles of unknown origin, are preserved. Manual changes stop automation for that scope. If ownership expires, existing titles are preserved. Only the digest and status markers enter the local hint cache. Without the hook the command remains available explicitly. A missing host, uncertain readback or workspace mismatch leaves the update unverified.

## Context provider discovery

The host can pass its current operation inventory to `reinsly doctor --context-tools context-mode ctx_index ctx_search ctx_stats --json`. Use the configured provider ID and only the operations actually visible. The [adapter](../plugins/reinsly/adapters/context-mode.toml) separates retrieval requirements from optional operations. The report shows the permitted intersection as available. It never invokes a provider or grants execution rights. With no host observation, standalone diagnosis leaves MCP exposure unknown.

## Cleanup

Only the project may declare these optional keys. Check the origins with `reinsly explain --overrides`. Existing policy digests are unchanged when these keys are absent.

```toml
[cleanup]
mode = "advisory"
retain = ["test_result", "release_log"]
manual = ["simulator", "test_products"]
```

The default `off` leaves project enforcement disabled. `advisory` reports missing completion proof. `required` blocks postflight until the project verifies completion. The owner always finalizes authorized resources, including when enforcement is off. Profiles and personal settings cannot override the project. Lists accept unique class IDs only.

| Classes | Owner and consumer | Completion evidence |
|---|---|---|
| `scratch_dir`, `scratch_file`, `temporary_script`, `transient_log`, `diagnostic` | Monitor, tool probe, title connection or managed runner after last use | Registered files absent, empty private directory removed |
| `process`, `recording` | Launcher after results and dependent activity finish | Exact instance stopped and children quiescent |
| `simulator`, `simulator_pair`, `session_defaults` | Apple runner after tests and recordings | Fresh inventory or matching borrowed state |
| `build_tree`, `test_products`, `test_result`, `temporary_export`, `release_log` | Project builder after consumers and retention decisions | Verified disposal of isolated owned output or approved custody |
| `release_evidence`, `recovery_data`, `requested_output` | Project custodian from creation | Always protected, verify preservation and references |

`retain` and `manual` apply to each class separately. Listing `scratch_dir` protects only the directory itself. Also list the file classes you want to keep, such as `scratch_file` or `transient_log`.

User scope, safety restrictions and project vetoes apply together. Fixed protection wins over project retention, then manual handling, then authorized disposal. A trusted project callback can strengthen protection, for example by retaining failure logs. Manual items need independent proof of completion. A path, a script or an operation name never grants permission. See [managed cleanup](validation.md#managed-cleanup).
