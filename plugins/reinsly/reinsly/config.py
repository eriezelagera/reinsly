"""Closed schema. Each scalar or array has its own precedence history."""
import re
from dataclasses import dataclass, field

from .profiles import ConfigError, layers

CAPS = ("shell", "markdown", "semantic", "context", "apple_build")
HOOKS = ("session_start", "pre_tool_use", "post_tool_use", "stop")
ENUMS = {
    "communication.verbosity": ("concise", "standard", "detailed"),
    "continuity.owner": ("auto", "provider", "reinsly", "none"),
    "enforcement.validation": ("adaptive", "required"),
    "enforcement.tool_routing": ("guide", "warn", "block"),
    **{f"tools.{c}.mode": ("auto", "preferred", "required", "disabled") for c in CAPS},
}
FLAGS = {f"hooks.{h}" for h in HOOKS} | {"communication.prefer_tables", "communication.summary", "session.auto_title"}
PROVIDERS = {f"tools.{c}.provider" for c in CAPS}
ARRAYS = {f"tools.{c}.fallback" for c in CAPS} | {"policy.required_capabilities", "tools.context.optional_operations"}
KEYS = FLAGS | PROVIDERS | ARRAYS | set(ENUMS)


def identifier(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", value)


def check(key, value, source):
    if source == "personal" and not (key.startswith("communication.") or key in PROVIDERS):
        raise ConfigError("Personal settings support communication and provider preferences only")
    if key == "policy.required_capabilities" and source not in ("project", "default"):
        raise ConfigError("Mandatory capabilities belong to the project")
    if key in FLAGS:
        valid = type(value) is bool
    elif key in ENUMS:
        valid = value in ENUMS[key]
    elif key in PROVIDERS:
        valid = identifier(value)
    else:
        valid = (isinstance(value, list) and all(identifier(v) for v in value)
                 and len(value) == len(set(value)))
        if key == "policy.required_capabilities" and valid:
            valid = set(value).issubset(CAPS)
        if key == "tools.context.optional_operations" and valid:
            from .capabilities import adapters
            valid = set(value).issubset(adapters()["context"].get("optional_operations", ()))
    if not valid:
        raise ConfigError(f"Invalid setting {key} in {source}")


def leaves(table, prefix=""):
    for name, value in table.items():
        key = prefix + name
        if "." in name or not any(k == key or k.startswith(key + ".") for k in KEYS):
            raise ConfigError("Unknown key or nested profile declaration")
        if key in KEYS:
            yield key, value
        elif isinstance(value, dict) and value:
            yield from leaves(value, key + ".")
        else:
            raise ConfigError("Expected a non-empty settings table")


@dataclass
class EffectiveConfig:
    history: dict = field(default_factory=dict)
    sources: list = field(default_factory=list)

    def get(self, key, default=None):
        return self.history[key][-1]["value"] if key in self.history else default


def resolve(root, personal=None) -> EffectiveConfig:
    if not root.is_dir():
        raise ConfigError("Project root is missing or inaccessible")
    result = EffectiveConfig()
    for source, data in layers(root, personal):
        result.sources.append(source)
        for key, value in leaves(data):
            check(key, value, source)
            result.history.setdefault(key, []).append({"source": source, "value": value})
    if result.get("hooks.stop"):
        raise ConfigError("Stop continuation is unsupported in schema v1")
    for cap in CAPS:
        mode = result.get(f"tools.{cap}.mode")
        if cap in result.get("policy.required_capabilities") and mode != "required":
            raise ConfigError(f"Project requires tools.{cap}.mode = required")
        if mode in ("preferred", "required") and not result.get(f"tools.{cap}.provider"):
            raise ConfigError(f"Missing tools.{cap}.provider")
    return result
