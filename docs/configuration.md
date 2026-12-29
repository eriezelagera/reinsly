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

Capabilities are shell, markdown, semantic, context and apple_build. Use `explain`, `explain --overrides` or `explain communication.summary --json` to inspect resolved preferences without probing tools. Project restrictions and user authorization always apply separately. Settings cannot install software, authorize fallback outside project policy or make free-form instructions machine-verifiable.

## Optional task titles

Set `session.auto_title = true` at the top level of the project's `.reinsly/config.toml` alongside `schema_version = 1`. Check its origin with `reinsly explain session.auto_title`. The existing SessionStart hook cues the agent to use `reinsly session-title "Short task summary"` when the primary task changes. Task detection relies on agent judgment. No extra model request or prompt listener runs.

The command uses the active `CODEX_THREAD_ID` and local Codex app-server metadata. It can title an unnamed main thread or update a title matching its session-scoped digest. Other titles, including automatically generated titles of unknown origin, are preserved. Manual changes stop automation for that scope. If ownership expires, existing titles are preserved. Only the digest and status markers enter the local hint cache. Without the hook the command remains available explicitly. A missing host, uncertain readback or workspace mismatch leaves the update unverified.

## Context provider discovery

The host can pass its current operation inventory to `reinsly doctor --context-tools context-mode ctx_index ctx_search ctx_stats --json`. Use the configured provider ID and only the operations actually visible. The [adapter](../plugins/reinsly/adapters/context-mode.toml) separates retrieval requirements from optional operations. The report shows the permitted intersection as available. It never invokes a provider or grants execution rights. With no host observation, standalone diagnosis leaves MCP exposure unknown.
