"""Routes are recommendations. No provider name is interpreted as a command."""
from dataclasses import dataclass, field
from functools import lru_cache

from . import PACKAGE
from .profiles import read, ConfigError
from .config import CAPS, identifier


# Preserve the legacy default elsewhere without treating an explicit None as aligned.
_IMPLICIT_ALIGNMENT = object()


@dataclass(frozen=True, init=False)
class Observation:
    status: str = "unknown"
    operations: tuple | None = None
    aligned: bool = True
    _explicit_alignment: bool = field(kw_only=True, repr=False)

    def __init__(self, status="unknown", operations=None, aligned=_IMPLICIT_ALIGNMENT, *,
                 _explicit_alignment=True):
        # Keep the public Boolean and its provenance separate. A copied record
        # must neither lose legacy alignment nor gain an Apple attestation.
        supplied = aligned is not _IMPLICIT_ALIGNMENT
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "operations", operations)
        object.__setattr__(self, "aligned", aligned if supplied else True)
        object.__setattr__(self, "_explicit_alignment", supplied and _explicit_alignment is True)


def observation_for(observations, provider):
    """Treat malformed or unaligned host evidence as unknown for both routing and reporting."""
    obs = observations.get(provider)
    if not isinstance(obs, Observation) or obs.aligned is not True:
        return Observation()
    ops = obs.operations
    if ops is not None and (not isinstance(ops, tuple) or not all(map(identifier, ops))
                            or len(ops) != len(set(ops))):
        return Observation()
    return obs


@dataclass(frozen=True)
class Route:
    provider: str | None
    status: str
    alternatives: tuple
    reason: str
    optional_operations: tuple = ()


@lru_cache(maxsize=1)
def adapters():
    return load_adapters(PACKAGE)


def load_adapters(package):
    items = {}
    for path in (package / "adapters").glob("*.toml"):
        data = read(path)
        required = data.get("operations")
        optional = data.get("optional_operations", [])
        if (data.get("provider") != path.stem or data.get("capability") not in CAPS
                or data["capability"] in items or not isinstance(required, list) or not required
                or not isinstance(optional, list) or not all(map(identifier, required + optional))
                or len(set(required + optional)) != len(required + optional)):
            raise ConfigError("Invalid adapter")
        items[data["capability"]] = data
    if set(items) != set(CAPS):
        raise ConfigError("Missing adapter")
    return items


def select(capability, policy, observations) -> Route:
    spec = policy.local.get(capability) or adapters()[capability]
    key = f"tools.{capability}."
    mode = policy.get(key + "mode")
    if mode == "disabled":
        return Route(None, "skipped", (), "Disabled by policy")
    primary = policy.get(key + "provider", spec["provider"])
    alternatives = () if mode == "required" else tuple(
        name for name in policy.get(key + "fallback", ()) if policy.allows(name))
    candidates = (primary, *alternatives) if policy.allows(primary) else alternatives
    if not candidates:
        return Route(None, "skipped", (), "Disabled by harness settings")
    for provider in candidates:
        obs = observation_for(observations, provider)
        if obs.status not in ("available", "operational"):
            continue
        # Status alone can guide discovery, but cannot satisfy a required check.
        if mode == "required" and obs.status == "operational":
            if obs.operations is None or (capability == "apple_build" and not obs._explicit_alignment):
                continue
        if (capability == "context" or capability in policy.local) and not set(spec["operations"]).issubset(obs.operations or ()):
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
        declared = spec.get("optional_operations", ())
        allowed = policy.get(key + "optional_operations", declared)
        exposed = tuple(op for op in declared if op in allowed and op in (obs.operations or ()))
        return Route(provider, obs.status, alternatives, "Verify the operation in the active workspace", exposed)
    return Route(None, "unknown", alternatives,
                 "Verify provider exposure, operations and workspace alignment")
