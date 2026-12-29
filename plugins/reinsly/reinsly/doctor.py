"""Summarize only what the caller can actually observe."""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import PACKAGE
from .capabilities import Observation, select
from .config import CAPS
from .validation import validate_package

EXIT = {"READY": 0, "DEGRADED": 1, "BLOCKED": 2}


def observe(deep=False, *, config=None, scope="all"):
    result = {key: Observation() for key in ("serena", "context-mode", "mobilebuildmcp")}
    for tool, cap in (("rtk", "shell"), ("mdq", "markdown"), ("ast-grep", "semantic")):
        if scope not in ("all", cap):
            continue
        if config:
            prefix = f"tools.{cap}."
            mode = config.get(prefix + "mode")
            if mode == "disabled" or config.get(prefix + "provider", tool) != tool:
                continue
        path = shutil.which(tool)
        status = "available" if path else "unavailable"
        # Never execute an arbitrary project-local program found through PATH.
        if (deep and tool in ("rtk", "mdq") and path
                and Path(path).parent in (Path("/opt/homebrew/bin"), Path("/usr/local/bin"))):
            try:
                args = ["grep", "Alpha"] if tool == "rtk" else ["# Alpha"]
                with tempfile.TemporaryDirectory() as temp:
                    probe = subprocess.run([path, *args], cwd=temp, timeout=2, text=True,
                                           env={"HOME": temp, "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"},
                                           input="# Alpha\nmatch\n# Beta\nignored\n",
                                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                status = ("operational" if not probe.returncode and "Alpha" in probe.stdout
                          and "ignored" not in probe.stdout else "incompatible")
            except (OSError, subprocess.TimeoutExpired):
                status = "unknown"
        result[tool] = Observation(status)
    return result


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
        add("installed", "unknown" if not installed else installed,
            "Compare installed payload and requested version",
            (bool(installed) and installed != version) or matched is False,
            installed == version and matched is True)
        if "apple" in config.sources:
            extension = observations.get("apple_version")
            add("apple_extension", extension or "unknown",
                "Verify the Apple extension version in this host",
                bool(extension) and extension != version, extension == version)
    if scope in ("all", "hooks"):
        hook = observations.get("hooks", {})
        enabled = any(config.get("hooks." + k) for k in ("session_start", "pre_tool_use", "post_tool_use"))
        required = hook.get("required", False)
        verified = (hook.get("registered") is True and hook.get("enabled") is True
                    and hook.get("trusted") is True and hook.get("delivered") is True
                    and not hook.get("duplicate") and not hook.get("changed"))
        state = "operational" if verified else "unknown"
        if not enabled and not required:
            state = "skipped"
        add("hooks", state, "Inspect trust, duplicate registrations and delivery in the active host",
            required, verified and enabled)
        checks[-1].update({k: hook.get(k) for k in ("registered", "enabled", "trusted", "delivered", "duplicate", "changed")})
    for cap in CAPS:
        if scope not in ("all", cap):
            continue
        route = select(cap, config, observations)
        mode = config.get(f"tools.{cap}.mode")
        add(cap, route.status, route.reason, mode == "required", route.status == "operational")
        checks[-1]["provider"] = route.provider
        if cap == "context":
            checks[-1]["optional_operations"] = list(route.optional_operations)
    status = max(("READY", *(c["status"] for c in checks if c["status"] != "SKIPPED")), key=EXIT.get)
    return dict(schema_version=1, status=status, checks=checks, deep=deep,
                requested_version=version, installed_version=installed)


def render_health(report):
    rows = [f'{c["name"]:16} {c["status"]:10} {c["evidence"]}  {c["reason"]}'
            + (" · exposed " + ", ".join(c["optional_operations"]) if c.get("optional_operations") else "")
            for c in report["checks"]]
    return "\n".join([f'Reinsly {report["requested_version"]} · {report["status"]}', *rows])
