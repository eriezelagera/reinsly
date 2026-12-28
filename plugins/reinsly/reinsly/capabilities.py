"""Routes are recommendations. No provider name is interpreted as a command."""
from dataclasses import dataclass
from functools import lru_cache

from . import PACKAGE
from .profiles import read, ConfigError
from .config import CAPS


@dataclass(frozen=True)
class Observation:
    status: str = "unknown"
    operations: tuple | None = None
    aligned: bool = True


@dataclass(frozen=True)
class Route:
    provider: str | None
    status: str
    alternatives: tuple
    reason: str


@lru_cache(maxsize=1)
def adapters():
    items = {}
    for path in (PACKAGE / "adapters").glob("*.toml"):
        data = read(path)
        if data.get("provider") != path.stem or data.get("capability") not in CAPS:
            raise ConfigError("Invalid adapter")
        items[data["capability"]] = data
    if set(items) != set(CAPS):
        raise ConfigError("Missing adapter")
    return items


def select(capability, policy, observations) -> Route:
    spec = adapters()[capability]
    key = f"tools.{capability}."
    mode = policy.get(key + "mode")
    if mode == "disabled":
        return Route(None, "skipped", (), "Disabled by policy")
    primary = policy.get(key + "provider", spec["provider"])
    alternatives = () if mode == "required" else tuple(policy.get(key + "fallback"))
    for provider in (primary, *alternatives):
        obs = observations.get(provider, Observation())
        if not obs.aligned or obs.status not in ("available", "operational"):
            continue
        if provider != primary or provider in ("ast-grep", "text-search"):
            if mode == "required":
                continue
            if provider in ("ast-grep", "text-search") and capability != "semantic":
                continue
            if any(a["provider"] == provider and k != capability for k, a in adapters().items()):
                continue
            return Route(provider, "available", alternatives,
                         "Fallback candidate only. Check scope and required evidence.")
        if provider != spec["provider"]:
            if obs.operations is None or any(a["provider"] == provider for a in adapters().values()):
                continue
        if obs.operations is not None and not set(spec["operations"]).issubset(obs.operations):
            continue
        return Route(provider, obs.status, alternatives, "Verify the operation in the active workspace")
    return Route(None, "unknown", alternatives,
                 "Verify provider exposure, operations and workspace alignment")
