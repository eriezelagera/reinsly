# Project configuration

No file is required. Inside a Git checkout use its root, otherwise pass `--root` before the command. A present `.reinsly/config.toml` must declare schema 1.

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
| hooks.stop | Only false in v1 |
| enforcement.tool_routing | guide, warn, block |
| enforcement.validation | adaptive, required |
| continuity.owner | auto, provider, reinsly, none |
| session.auto_title | Boolean, off by default. Enables task-based titles on the active local Codex thread. |
| communication.verbosity | concise, standard, detailed |
| communication.prefer_tables, communication.summary | Boolean, default on |

Built-in capabilities are shell, markdown, semantic, context and apple_build. Use `explain`, `explain --overrides` or `explain communication.summary --json` to inspect resolved preferences without probing tools. Project restrictions and user authorization always apply separately. Settings cannot install software, authorize fallback outside project policy or make free-form instructions machine-verifiable.

## Project checks

Core 1.3 accepts these additional schema 1 settings. Upgrade the reader first. All sections below are optional. Neither the built-in profiles nor a personal preference enables governance.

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

### Session deadline

The local record stores the original duration with the start and deadline. A contradictory deadline, a reminder recorded before expiry or an incomplete record yields unknown. These checks detect inconsistent state. The project remains responsible for mandatory continuity decisions.

Only an explicit `reinsly session-limit enable` opts the active session in. The optional positive whole-hour setting supplies the duration, otherwise 24 hours. Enable reads local thread metadata for the original start without reading turns. It requires a matching host session and workspace.

Use `session-limit status --json` or `session-limit disable`. Unknown and due exit 2. An owner-only temporary record keeps the original deadline across compaction, branch changes and re-enabling. A new session or workspace has separate state. Losing the record leaves freshness unknown. Use `validate --scope project --require-session-limit` when this session must prove freshness. Disabling reminders grants no exemption from local rules.

## Optional task titles

Set `session.auto_title = true` at the top level of the project's `.reinsly/config.toml` alongside `schema_version = 1`. Check its origin with `reinsly explain session.auto_title`. The existing SessionStart hook cues the agent to use `reinsly session-title "Short task summary"` when the primary task changes. Task detection relies on agent judgment. No extra model request or prompt listener runs.

The command uses the active `CODEX_THREAD_ID` and local Codex app-server metadata. It can title an unnamed main thread or update a title matching its session-scoped digest. Other titles, including automatically generated titles of unknown origin, are preserved. Manual changes stop automation for that scope. If ownership expires, existing titles are preserved. Only the digest and status markers enter the local hint cache. Without the hook the command remains available explicitly. A missing host, uncertain readback or workspace mismatch leaves the update unverified.

## Context provider discovery

The host can pass its current operation inventory to `reinsly doctor --context-tools context-mode ctx_index ctx_search ctx_stats --json`. Use the configured provider ID and only the operations actually visible. The [adapter](../plugins/reinsly/adapters/context-mode.toml) separates retrieval requirements from optional operations. The report shows the permitted intersection as available. It never invokes a provider or grants execution rights. With no host observation, standalone diagnosis leaves MCP exposure unknown.
