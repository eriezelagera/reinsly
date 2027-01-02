"""Summarize only what the caller can actually observe."""
import json
import shutil
import subprocess
from pathlib import Path

from . import PACKAGE
from .capabilities import Observation, adapters, observation_for, select
from .config import ConfigError, identifier
from .validation import validate_package
from .scratch import private_directory

EXIT = {"READY": 0, "SKIPPED": 0, "DEGRADED": 1, "BLOCKED": 2}


def observe(deep=False, *, config=None, scope="all"):
    result = {key: Observation() for key in ("serena", "context-mode", "mobilebuildmcp")}
    for tool, cap in (("rtk", "shell"), ("mdq", "markdown"), ("ast-grep", "semantic")):
        if scope not in ("all", cap):
            continue
        primary = True
        if config:
            prefix = f"tools.{cap}."
            mode = config.get(prefix + "mode")
            if not config.allows(tool) or mode == "disabled":
                continue
            primary = config.get(prefix + "provider", adapters()[cap]["provider"]) == tool
            if not primary and (mode == "required" or tool not in config.get(prefix + "fallback", ())):
                continue
        path = shutil.which(tool)
        status = "available" if path else "unavailable"
        # Never execute an arbitrary project-local program found through PATH.
        if (deep and primary and tool in ("rtk", "mdq") and path
                and Path(path).parent in (Path("/opt/homebrew/bin"), Path("/usr/local/bin"))):
            try:
                args = ["grep", "Alpha"] if tool == "rtk" else ["# Alpha"]
                with private_directory("probe") as temp:
                    probe = subprocess.run([path, *args], cwd=temp, timeout=2, text=True,
                                           env={"HOME": "/dev/null", "TMPDIR": temp,
                                                "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"},
                                           input="# Alpha\nmatch\n# Beta\nignored\n",
                                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                status = ("operational" if not probe.returncode and "Alpha" in probe.stdout
                          and "ignored" not in probe.stdout else "incompatible")
            except (OSError, subprocess.TimeoutExpired):
                status = "unknown"
        # Attest only the operation actually exercised by the sample above.
        result[tool] = Observation(status, (tool,) if status == "operational" else None)
    return result


def inventories(config, observations, entries):
    for entry in entries:
        if len(entry) < 3:
            raise ConfigError("Expected capability, provider and operations")
        cap, provider, *ops = entry
        spec = config.local.get(cap)
        if (not spec or provider != spec["provider"] or provider in observations
                or len(ops) > 256 or not all(map(identifier, ops)) or len(set(ops)) != len(ops)):
            raise ConfigError("Invalid or duplicate project tool inventory")
        observations[provider] = Observation("available", tuple(ops))


def diagnose(scope, observations, deep=False, *, config):
    checks = []

    def add(name, evidence, reason, required=False, ready=False):
        status = "READY" if ready else ("BLOCKED" if required else "DEGRADED")
        if evidence == "skipped":
            status = "SKIPPED"
        checks.append(dict(name=name, evidence=evidence, status=status, reason=reason))

    version = json.loads((PACKAGE / "plugin.json").read_text())["version"]
    installed = observations.get("installed_version")
    if scope == "all":
        errors = validate_package(PACKAGE)
        add("package", "invalid" if errors else "valid",
            errors[0] if errors else "Local package checked", True, not errors)
        matched = observations.get("payload_matches")
        if (installed and installed != version) or matched is False:
            add("installed", "invalid", "Installed version or payload differs from the requested package", True)
        elif installed == version and matched is True:
            add("installed", "valid", "Installed version and payload match", ready=True)
        else:
            add("installed", "unknown", "Installed version and payload have not both been verified")
        if "apple" in config.sources:
            extension = observations.get("apple_version")
            add("apple_extension", extension or "unknown",
                "Verify the Apple extension version in this host",
                bool(extension) and extension != version, extension == version)
    if scope in ("all", "hooks"):
        hook = observations.get("hooks", {})
        enabled = any(config.get("hooks." + k) for k in ("session_start", "pre_tool_use", "post_tool_use", "stop"))
        required = hook.get("required", False)
        verified = (hook.get("registered") is True and hook.get("enabled") is True
                    and hook.get("trusted") is True and hook.get("delivered") is True
                    and not hook.get("duplicate") and not hook.get("changed"))
        if not enabled:
            add("hooks", "disabled" if required else "skipped",
                "Hooks disabled by project configuration", required)
        else:
            add("hooks", "operational" if verified else "unknown",
                "Host delivery verified" if verified else "Verify registration, trust and delivery in the active host",
                required, verified)
        checks[-1].update({k: hook.get(k) for k in ("registered", "enabled", "trusted", "delivered", "duplicate", "changed")})
    for cap in config.capabilities:
        if scope not in ("all", cap):
            continue
        route = select(cap, config, observations)
        mode = config.get(f"tools.{cap}.mode")
        add(cap, route.status, route.reason, mode == "required", route.status == "operational")
        checks[-1]["provider"] = route.provider
        if cap == "context" or cap in config.local:
            check = checks[-1]
            spec = config.local.get(cap) or adapters()[cap]
            provider = route.provider or config.get(f"tools.{cap}.provider", spec["provider"])
            observation = observation_for(observations, provider)
            check.update(optional_operations=list(route.optional_operations), source="unknown")
            if route.status == "skipped":
                check["source"] = "policy"
            elif route.status == "operational":
                check.update(source="operation", reason="Active workspace operation verified")
            elif config.allows(provider) and observation.operations is not None:
                missing = sorted(set(spec["operations"]).difference(observation.operations))
                check["source"] = "inventory"
                if missing:
                    check["reason"] = "Supplied inventory lacks " + ", ".join(missing)
                elif route.status == "available":
                    check["reason"] = "Supplied inventory only. Live operation unverified."
    status = max((c["status"] for c in checks if c["status"] != "SKIPPED"), key=EXIT.get, default="SKIPPED")
    return dict(schema_version=1, status=status, checks=checks, deep=deep,
                blocked=[c["name"] for c in checks if c["status"] == "BLOCKED"],
                degraded=[c["name"] for c in checks if c["status"] == "DEGRADED"],
                requested_version=version, installed_version=installed)


def render_health(report):
    rows = [f'{c["name"]:16} {c["status"]:10} {c["evidence"]}  {c["reason"]}'
            + (" · exposed " + ", ".join(c["optional_operations"]) if c.get("optional_operations") else "")
            for c in report["checks"]]
    header = f'Reinsly {report["requested_version"]} · {report["status"]}'
    if report["status"] == "DEGRADED":
        header += " · No blocking checks. Evidence incomplete for " + ", ".join(report["degraded"]) + "."
    elif report["status"] == "BLOCKED":
        header += " · Blocked by " + ", ".join(report["blocked"]) + "."
    return "\n".join([header, *rows])
