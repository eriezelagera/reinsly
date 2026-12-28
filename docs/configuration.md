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
| policy.required_capabilities | Project-only list, each must resolve to required mode |
| hooks.session_start, pre_tool_use, post_tool_use | Boolean, default on |
| hooks.stop | Only false in v1 |
| enforcement.tool_routing | guide, warn, block |
| enforcement.validation | adaptive, required |
| continuity.owner | auto, provider, reinsly, none |
| communication.verbosity | concise, standard, detailed |
| communication.prefer_tables, communication.summary | Boolean, default on |

Capabilities are shell, markdown, semantic, context and apple_build. Use `explain`, `explain --overrides` or `explain communication.summary --json` to inspect resolved preferences without probing tools. Project restrictions and user authorization always apply separately. Settings cannot install software, authorize fallback outside project policy or make free-form instructions machine-verifiable.
