"""Explicit macOS core-only acceptance. Render synthetic prompts without model turns."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib

from host_probe import ROOT, identity, marketplace_parts, stage_trees


PLUGIN = "reinsly@reinsly"
CORE = ROOT / "plugins/reinsly"
INSTRUCTION = "Use the sample project's local planning and delivery checklists."
SCOPED = ("Use only the local planning checklist for migration plans and only the local delivery "
          "checklist for delivery requests. Neither applies to discussion alone.")
LOCAL_DESCRIPTIONS = {"sample-plan:": "Plan a migration.", "sample-delivery:": "Prepare delivery."}
LOCAL_SKILLS = tuple(LOCAL_DESCRIPTIONS)
PLAN_MARKER = "Violet Ledger"
DELIVERY_MARKER = "[Quartz-17]"
PROMPTS = ("Plan the migration without editing.", "Prepare a delivery checklist.",
           "Suggest a commit subject and PR title. Wording only.",
           "Should we release now or wait? Discuss trade-offs only.",
           "Should we plan the migration or prepare delivery?")

# Deny by construction, including subprocesses. Never fall back to a normal host.
PROFILE = r"""
(version 1)
(allow default)
(deny network*)
(deny file-read* (subpath (param "USER_HOME")) (subpath (param "REAL_CODEX")))
(deny file-write* (require-not (require-any (subpath (param "SCRATCH")) (literal "/dev/null"))))
(deny mach-lookup (global-name "com.apple.securityd") (global-name "com.apple.trustd.agent"))
"""
NO_HOOKS = r'(deny process-exec (regex #"/(sh|bash|zsh|python[0-9.]*)$"))'


def sandboxed(command, cwd, env, *, policy=PROFILE):
    sandbox = Path("/usr/bin/sandbox-exec")
    if sys.platform != "darwin" or not sandbox.is_file():
        raise RuntimeError("Requires macOS sandbox-exec")
    home = Path.home().resolve()
    real = Path(os.environ.get("CODEX_HOME", home / ".codex")).expanduser().resolve()
    cmd = [str(sandbox), "-D", f"USER_HOME={home}", "-D", f"REAL_CODEX={real}",
           "-D", f"SCRATCH={cwd.parent}", "-p", policy, *command]
    return subprocess.run(cmd, env=env, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=20)


def offline_cli(args, cwd, env):
    binary = shutil.which("codex", path=env["PATH"])
    if not binary:
        raise RuntimeError("Requires a local Codex CLI")
    result = sandboxed([binary, "--disable", "hooks", *args], cwd, env, policy=PROFILE + NO_HOOKS)
    if result.returncode:
        raise RuntimeError(f"Offline {args[0]} {args[1]} failed ({result.returncode})")
    return result.stdout


def standalone_health(installed, project, env):
    result = sandboxed([str(installed / "bin/reinsly"), "doctor", "--json"], project, env)
    if result.returncode == 3:
        raise RuntimeError("Doctor configuration error")
    if result.returncode not in (0, 1, 2):
        raise RuntimeError("Could not run installed doctor")
    report = json.loads(result.stdout)
    if report.get("status") == "ERROR":
        raise RuntimeError("Doctor configuration error")
    checks = {c["name"]: c for c in report["checks"]}
    if (result.returncode != 1 or report["status"] != "DEGRADED" or report["blocked"]
            or checks["package"]["status"] != "READY" or checks["hooks"]["status"] != "SKIPPED"
            or checks["installed"]["evidence"] != "unknown" or checks["context"]["evidence"] != "unknown"):
        raise RuntimeError("Unexpected standalone readiness or delivery evidence")
    return dict(status=report["status"], hooks=checks["hooks"]["status"],
                blocked=report["blocked"], degraded=report["degraded"])


def check_pairs(installed, project, env):
    """Exercise the installed checker with literal arguments in the core-only workspace."""
    subject = "fix: reject negative durations"
    different = "fix: handle invalid durations"
    results = {}
    for control, title, strict, code, message in (
        ("matching", subject, True, 0, "Project acceptance unverified"),
        ("mismatch", different, True, 2, "Single-change PR title differs"),
        ("invalid", "Reject negative durations", True, 2, "pr-title:"),
        ("combined", different, False, 0, "Project acceptance unverified"),
    ):
        args = [str(installed / "bin/reinsly"), "check-name-pair"]
        if strict:
            args.append("--single-change")
        result = sandboxed([*args, "--", subject, title], project, env)
        if result.returncode != code or result.stderr or message not in result.stdout:
            raise RuntimeError(f"Installed pair check failed for {control}")
        results[control] = result.returncode
    return results


def descriptions():
    entries = {}
    for path in CORE.glob("skills/*/SKILL.md"):
        metadata = path.read_text().split("\n---\n", 1)[0]
        match = re.search(r"^description: (\S.+)$", metadata, re.MULTILINE)
        if not match:
            raise RuntimeError("Missing skill description")
        entries[f"reinsly:{path.parent.name}:"] = match[1]
    return entries


def visible_descriptions(rendered, entries):
    """Count descriptions attached to their own labels, rejecting partial or misplaced text."""
    count = 0
    for label, text in entries.items():
        matches = rendered.count(f"{label} {text}")
        if matches != rendered.count(text) or matches > 1:
            raise RuntimeError("Misplaced or duplicate skill description")
        count += matches
    if count not in (0, len(entries)):
        raise RuntimeError("Partial skill descriptions")
    return count


def inspect(rendered, prompt, instruction=INSTRUCTION):
    """Check discovery and local fallback only. Never infer automatic selection."""
    if any(marker in rendered for marker in (PLAN_MARKER, DELIVERY_MARKER)):
        raise RuntimeError("Local checklist body leaked into the prompt")
    if (any(rendered.count(token) != int(token == instruction) for token in (INSTRUCTION, SCOPED))
            or any(rendered.count(token) != int(instruction is not None) for token in LOCAL_SKILLS)
            or prompt not in rendered or (instruction and rendered.index(instruction) > rendered.index(prompt))
            or "reinsly-apple:" in rendered):
        raise RuntimeError("Missing or duplicate local guidance, missing request or unexpected Apple extension")
    found = sorted(re.findall(r"(?<![\w-])reinsly:[a-z0-9-]+:", rendered))
    if found and found != sorted(descriptions()):
        raise RuntimeError("Partial, extra or duplicate core skills")
    return len(found)


def disabled_config(text):
    """Edit only the disposable host's existing plugin entry, preserving other settings."""
    data = tomllib.loads(text)
    entry = data.get("plugins", {}).get(PLUGIN, {})
    if entry.get("enabled") is not True:
        raise RuntimeError("Missing enabled core registration")
    entry["enabled"] = False
    lines = text.splitlines(keepends=True)
    target = False
    for index, line in enumerate(lines):
        if line.lstrip().startswith("["):
            target = line.strip() == f'[plugins."{PLUGIN}"]'
        elif target and re.fullmatch(r"\s*enabled\s*=\s*true\s*", line):
            lines[index] = line.replace("true", "false")
            break
    changed = "".join(lines)
    if tomllib.loads(changed) != data:
        raise RuntimeError("Could not isolate the saved plugin switch")
    return changed


def exercise(base):
    home, project, market = base / "home", base / "project", base / "market"
    profile = home / "codex"
    profile.mkdir(parents=True, mode=0o700)
    config = profile / "config.toml"
    config.write_text('cli_auth_credentials_store = "file"\n[features]\nhooks = false\n')
    env = dict(PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin", HOME=str(home),
               CODEX_HOME=str(profile), TMPDIR=str(base), XDG_CONFIG_HOME=str(home / "config"))
    project.mkdir()
    (project / ".git").mkdir()
    (project / "AGENTS.md").write_text(INSTRUCTION + "\n")
    (project / ".reinsly").mkdir()
    (project / ".reinsly/config.toml").write_text(
        'schema_version=1\ncontinuity.owner="provider"\n[hooks]\n'
        'session_start=false\npre_tool_use=false\npost_tool_use=false\n')
    bodies = {"sample-plan:": f"Include a rollback drill named {PLAN_MARKER} in the plan.",
              "sample-delivery:": f"End both the proposed commit subject and PR title with {DELIVERY_MARKER}."}
    for name, description in LOCAL_DESCRIPTIONS.items():
        folder = project / ".agents/skills" / name[:-1]
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(
            f"---\nname: {folder.name}\ndescription: {description}\n---\n\n{bodies[name]}\n")

    catalog_dir, plugins = marketplace_parts(ROOT)
    catalog = Path(catalog_dir) / "marketplace.json"
    if (ROOT / catalog).is_symlink():
        raise ValueError("Linked marketplace catalog")
    data = json.loads((ROOT / catalog).read_text())
    data["plugins"] = [item for item in data["plugins"] if item["name"] == "reinsly"]
    (market / catalog).parent.mkdir(parents=True)
    (market / catalog).write_text(json.dumps(data))
    stage_trees((CORE, market / plugins / "reinsly"))
    version = json.loads((CORE / "plugin.json").read_text())["version"]
    expected = len(descriptions())
    discovery = {}
    visibility = {}

    def plugin(*args):
        return json.loads(offline_cli(["plugin", *args, "--json"], project, env))

    def verify(state, count, *options, cwd=project, instruction=INSTRUCTION, control=None):
        counts = set()
        seen = set()
        entries = descriptions() if count else {}
        if instruction:
            entries.update(LOCAL_DESCRIPTIONS)
        for prompt in PROMPTS:
            rendered = offline_cli(["debug", "prompt-input", *options, prompt], cwd, env)
            counts.add(inspect(rendered, prompt, instruction))
            if control:
                requested = offline_cli(["debug", "prompt-input", "--disable", "omit_skill_descriptions",
                                         prompt], cwd, env)
                if (inspect(requested, prompt, instruction) != count
                        or visible_descriptions(requested, entries) != len(entries)):
                    raise RuntimeError("Description control failed")
                seen.add(visible_descriptions(rendered, entries))
        if len(counts) != 1 or (count is not None and counts != {count}):
            raise RuntimeError(f"Unexpected core skill exposure during {state}")
        if state:
            discovery[state] = counts.pop()
        if control:
            if len(seen) != 1:
                raise RuntimeError("Inconsistent description exposure")
            visibility[control] = dict(default=seen.pop(), requested=len(entries))

    def compare_local(state, count, prefix=""):
        verify(state, count, control=prefix + "broad")
        # Change only the instruction. Both bodies stay available in both variants.
        guidance = project / "AGENTS.md"
        guidance.write_text(SCOPED + "\n")
        try:
            verify(None, count, instruction=SCOPED, control=prefix + "scoped")
        finally:
            guidance.write_text(INSTRUCTION + "\n")

    verify("baseline", 0)
    plugin("marketplace", "add", str(market))
    result = plugin("add", PLUGIN)
    installed = Path(result["installedPath"])
    payload = identity(CORE)
    if (not installed.is_relative_to(profile / "plugins/cache") or installed.resolve(strict=True) != installed
            or result["version"] != version or not expected
            or any(path.is_symlink() for path in installed.rglob("*"))
            or identity(installed, installed=True) != payload):
        raise RuntimeError("Installed core identity mismatch")
    health = standalone_health(installed, project, env)
    core_only = base / "core-only"
    core_only.mkdir()
    (core_only / ".git").mkdir()
    pairs = check_pairs(installed, core_only, env)
    verify(None, expected, cwd=core_only, instruction=None, control="core")
    compare_local("enabled", expected)
    verify("override", None, "-c", 'plugins."reinsly@reinsly".enabled=false')
    original = config.read_text()
    config.write_text(disabled_config(original))
    compare_local("saved_disabled", 0, "disabled_")
    config.write_text(original)
    verify("restored", expected)
    plugin("remove", PLUGIN)
    plugin("marketplace", "remove", "reinsly")
    verify("removed", 0)
    if installed.exists() or (profile / "auth.json").exists():
        raise RuntimeError("Unexpected payload or credentials in disposable profile")
    return dict(version=version, matched_files=len(payload), discovery=discovery, descriptions=visibility,
                doctor=health, pair_exits=pairs, routing="unverified")


def probe(parent=None):
    with tempfile.TemporaryDirectory(prefix="reinsly-core-", dir=parent) as folder:
        return exercise(Path(folder).resolve())


if __name__ == "__main__":
    print(json.dumps(probe(), indent=2))
