"""Closed schema. Each scalar or array has its own precedence history."""
import re
from dataclasses import dataclass, field
from pathlib import Path

from .profiles import ConfigError, HOOKS, OWNERS, ProjectFiles, layers

CAPS = ("shell", "markdown", "semantic", "context", "apple_build")
MODES = ("auto", "preferred", "required", "disabled")
PROTECTED = frozenset({"release_evidence", "recovery_data", "requested_output"})
RESOURCE_CLASSES = PROTECTED | {
    "scratch_file", "scratch_dir", "temporary_script", "transient_log", "diagnostic",
    "process", "recording", "simulator", "simulator_pair", "session_defaults",
    "build_tree", "test_products", "test_result", "temporary_export", "release_log",
}
# Schema 2 makes each shared route a separate project decision.
ROUTES = ("shell", "markdown", "semantic", "logs", "apple")
HOOK_DEFAULTS = {f"hooks.routing.{name}": False for name in ROUTES}
HOOK_DEFAULTS.update({f"hooks.session.{name}": False for name in ("presence", "freshness", "slice")})
GUARDS = {f"hooks.guards.{name}": "off" for name in ("branches", "tracked_edits", "pr_titles", "subagents")}
HOOK_DEFAULTS.update(GUARDS)
HOOK_DEFAULTS.update({f"hooks.validation.{name}": False
                      for name in ("whitespace", "structured_files", "catalogs", "retry")})
PARENTS = {key: {"session": "session_start", "validation": "stop"}.get(key.split(".")[1], "pre_tool_use")
           for key in HOOK_DEFAULTS}
ENUMS = {
    **{key: ("off", "warn", "block") for key in GUARDS},
    "cleanup.mode": ("off", "advisory", "required"),
    "governance.mode": ("off", "advisory", "required"),
    "communication.verbosity": ("concise", "standard", "detailed"),
    "continuity.owner": OWNERS,
    "enforcement.validation": ("adaptive", "required"),
    "enforcement.tool_routing": ("guide", "warn", "block"),
    **{f"tools.{c}.mode": MODES for c in CAPS},
}
FLAGS = {f"hooks.{h}" for h in HOOKS} | {
    "communication.prefer_tables", "communication.summary", "session.auto_title", "harness.enabled"}
FLAGS.update(HOOK_DEFAULTS.keys() - GUARDS.keys())
PROVIDERS = {f"tools.{c}.provider" for c in CAPS}
ARRAYS = {f"tools.{c}.fallback" for c in CAPS} | {
    "cleanup.retain", "cleanup.manual", "harness.exclude",
    "policy.required_capabilities", "tools.context.optional_operations", "governance.levels"}
PHASES = ("preflight", "postflight")
INTERNAL_CHECKS = frozenset({"delta", "timing"})
KEYS = FLAGS | PROVIDERS | ARRAYS | set(ENUMS) | {
    "session.limit_hours", "size.reference", "size.include", "size.exclude", "naming.suffix",
    "continuity.checkpoint_dir", "hooks.protected_branches"}
LOCAL_FIELDS = {"mode", "provider", "operations", "optional_operations"}


def local_name(name):
    return name.startswith("local_") and identifier(name) and identifier(name[6:])


def contract_key(key):
    parts = key.split(".")
    return (len(parts) == 3 and
            ((parts[0] == "governance" and parts[1] in PHASES and identifier(parts[2]))
             or (parts[0] == "tools" and local_name(parts[1]) and parts[2] in LOCAL_FIELDS)))


def bounded_text(value):
    return (isinstance(value, str) and 0 < len(value) <= 256 and value.strip() == value
            and value.replace("\u200d", "").isprintable())


def identifier(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", value)


def check(key, value, source):
    if source == "personal" and not (key.startswith("communication.") or key in PROVIDERS):
        raise ConfigError("Personal settings support communication and provider preferences only")
    if key == "policy.required_capabilities" and source not in ("project", "default"):
        raise ConfigError("Mandatory capabilities belong to the project")
    if key.startswith("harness.") and source not in ("project", "default"):
        raise ConfigError("Harness settings belong to the project")
    local_field = key.rsplit(".", 1)[1] if key.startswith("tools.local_") else None
    if local_field or key.startswith("cleanup.") or key in (
            "governance.mode", "session.limit_hours", "continuity.checkpoint_dir"):
        if source != "project":
            raise ConfigError("Only the project may set " + key)
    if key in ("session.limit_hours", "size.reference"):
        valid = type(value) is int and 0 < value <= (2**63 - 1) // 3600
    elif key == "hooks.protected_branches":
        valid = (isinstance(value, list) and 0 < len(value) <= 32
                 and all(bounded_text(b) and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_/-]*", b)
                         and not b.endswith("/") and "//" not in b for b in value)
                 and len(value) == len(set(value)))
    elif key == "naming.suffix":
        valid = bounded_text(value) and bool(value.replace("\u200d", ""))
    elif key == "continuity.checkpoint_dir":
        # A relative locator only. Projects verify privacy and ownership before use.
        valid = (bounded_text(value) and value != ".git" and all(
            re.fullmatch(r"\.?[a-zA-Z0-9_][a-zA-Z0-9_.-]*", part) for part in value.split("/")))
    elif key in ("size.include", "size.exclude"):
        valid = (isinstance(value, list) and (value or key == "size.exclude")
                 and len(value) <= 128 and all(bounded_text(p) and "\\" not in p
                 and not {"", ".", ".."}.intersection(p.split("/")) for p in value))
    elif local_field == "mode":
        valid = value in MODES
    elif key in FLAGS:
        valid = type(value) is bool
    elif key in ENUMS:
        valid = value in ENUMS[key]
    elif key in PROVIDERS or local_field == "provider":
        valid = identifier(value)
    else:
        valid = (isinstance(value, list) and all(identifier(v) for v in value)
                 and len(value) == len(set(value)))
        if key.startswith("cleanup.") and valid:
            valid = len(value) <= len(RESOURCE_CLASSES) and RESOURCE_CLASSES.issuperset(value)
        if key.startswith("governance.") and valid:
            valid = len(value) <= 64 and (key != "governance.levels" or bool(value))
            if key != "governance.levels" and not INTERNAL_CHECKS.isdisjoint(value):
                raise ConfigError("Check IDs delta and timing are reserved for internal verification")
        if key == "tools.context.optional_operations" and valid:
            from .capabilities import adapters
            valid = set(value).issubset(adapters()["context"].get("optional_operations", ()))
    if not valid:
        raise ConfigError(f"Invalid setting {key} in {source}")


def leaves(table, prefix=""):
    for name, value in table.items():
        key = prefix + name
        if "." in name:
            raise ConfigError("Invalid dotted key")
        if key in KEYS or contract_key(key):
            yield key, value
        elif (isinstance(value, dict) and value and
              (any(k.startswith(key + ".") for k in KEYS)
               or key in ("governance.preflight", "governance.postflight")
               or prefix == "tools." and local_name(name))):
            yield from leaves(value, key + ".")
        else:
            raise ConfigError("Expected a non-empty settings table")


@dataclass
class EffectiveConfig:
    history: dict = field(default_factory=dict)
    sources: list = field(default_factory=list)
    root: Path | None = None
    local: dict = field(default_factory=dict)
    personal: dict | None = field(default=None, repr=False)

    version: int = 1

    def hook_setting(self, key):
        """Return the active value after the parent event veto."""
        if not self.get("hooks." + PARENTS[key]):
            return HOOK_DEFAULTS[key]
        return self.get(key, True)

    @property
    def capabilities(self):
        return (*CAPS, *self.local)

    def requirements(self, risk):
        if risk not in self.get("governance.levels", []):
            raise ConfigError("Unknown risk level")
        return {phase: self.get(f"governance.{phase}.{risk}") for phase in PHASES}

    def policy_digest(self):
        from .state import digest
        return digest({k: self.get(k) for k in self.history
                       if (self.version == 2 and (k.startswith("hooks.") or k == "naming.suffix")) or
                       (k.startswith("harness.") and self.get(k) != self.history[k][0]["value"]) or
                       k == "continuity.checkpoint_dir" or k.startswith(
                           ("governance.", "enforcement.", "policy.", "tools.", "cleanup."))})

    def allows(self, name):
        """Project harness preference only. This grants no execution authority."""
        return self.get("harness.enabled") and name not in self.get("harness.exclude")

    def get(self, key, default=None):
        return self.history[key][-1]["value"] if key in self.history else default


def resolve(root, personal=None, *, discover=False) -> EffectiveConfig:
    with ProjectFiles() as files:
        files.select(root, discover)
        result = resolve_project(files, personal)
        if not discover:
            # Preserve the caller's explicit Path on the in-process API.
            result.root = root
        return result


def resolve_project(files, personal=None) -> EffectiveConfig:
    result = EffectiveConfig(root=Path(files.root), version=files.version)
    if result.version == 2:
        for key, value in HOOK_DEFAULTS.items():
            result.history[key] = [{"source": "default", "value": value}]
    if personal is not None:
        # Reapply the same caller preferences when re-reading project policy.
        from copy import deepcopy
        result.personal = deepcopy(personal)
    for source, data in layers(files, result.personal):
        result.sources.append(source)
        for key, value in leaves(data):
            if ((key in HOOK_DEFAULTS or key == "hooks.protected_branches")
                    and (result.version != 2 or source != "project")):
                raise ConfigError(f"{key} requires a schema 2 project setting")
            check(key, value, source)
            result.history.setdefault(key, []).append({"source": source, "value": value})
    if result.get("hooks.guards.branches", "off") != "off" and not result.get("hooks.protected_branches"):
        raise ConfigError("Select hooks.protected_branches before enabling the branch guard")
    if result.get("hooks.validation.catalogs") and "apple" not in result.sources:
        raise ConfigError("Catalog validation requires the apple profile")
    if result.get("hooks.stop") and result.version == 1:
        raise ConfigError("Stop continuation is unsupported in schema v1")
    levels = result.get("governance.levels", [])
    if result.get("governance.mode", "off") != "off" and not levels:
        raise ConfigError("Select governance levels")
    for phase in PHASES:
        prefix = f"governance.{phase}."
        if {k[len(prefix):] for k in result.history if k.startswith(prefix)} != set(levels):
            raise ConfigError("Expected one row per risk level and phase")
    if any(k.startswith("size.") for k in result.history) and not result.get("size.include"):
        raise ConfigError("Change size requires explicit include patterns")
    resolve_local(result)
    if not set(result.get("policy.required_capabilities")).issubset(result.capabilities):
        raise ConfigError("Unknown required capability")
    for cap in result.capabilities:
        mode = result.get(f"tools.{cap}.mode")
        if cap in result.get("policy.required_capabilities") and mode != "required":
            raise ConfigError(f"Project requires tools.{cap}.mode = required")
        if mode in ("preferred", "required") and not result.get(f"tools.{cap}.provider"):
            raise ConfigError(f"Missing tools.{cap}.provider")
        if mode == "required" and not result.allows(result.get(f"tools.{cap}.provider")):
            raise ConfigError(f"Harness settings conflict with required tools.{cap}.provider")
    return result


def resolve_local(config):
    names = sorted({k.split(".")[1] for k in config.history if k.startswith("tools.local_")})
    if not names:
        return
    if len(names) > 32:
        raise ConfigError("Too many project tools")
    from .capabilities import adapters
    reserved = {"hooks", "installed_version", "apple_version", "payload_matches", "ast-grep", "text-search"}
    for cap, spec in adapters().items():
        reserved.update((spec["provider"], config.get(f"tools.{cap}.provider")))
        reserved.update(config.get(f"tools.{cap}.fallback", []))
    for name in names:
        item = {field: config.get(f"tools.{name}.{field}") for field in LOCAL_FIELDS}
        required, optional = item["operations"], item["optional_operations"] or []
        if (not required or not item["mode"] or not item["provider"] or item["provider"] in reserved
                or len(required) + len(optional) > 64 or set(required).intersection(optional)):
            raise ConfigError("Missing or conflicting local tool contract")
        reserved.add(item["provider"])
        item["optional_operations"] = optional
        config.local[name] = item
