"""Explicit local CLI acceptance. Never use or change the normal Codex home."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
NAMES = ("reinsly", "reinsly-apple")


def marketplace_parts(root):
    # Private task records are siblings of the catalog, never package inputs.
    if any((root / part).is_symlink() for part in (".agents", ".agents/plugins", "plugins")):
        raise ValueError("Linked marketplace directory")
    return ".agents/plugins", "plugins"


def stage_trees(*pairs, update=False):
    # Check every input before copying any of them, including on upgrade and rollback.
    def reject_links(folder):
        if folder.is_symlink() or any(path.is_symlink() for path in folder.rglob("*")):
            raise ValueError("Linked marketplace entry")

    for source, destination in pairs:
        if source.parent.is_symlink():
            raise ValueError("Linked marketplace directory")
        reject_links(source)
        if update:
            reject_links(destination)
    for source, destination in pairs:
        shutil.copytree(source, destination, dirs_exist_ok=update, symlinks=True,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        reject_links(destination)


def stage_marketplace(root, destination):
    catalog, plugins = marketplace_parts(root)
    stage_trees((root / catalog, destination / catalog), (root / plugins, destination / plugins))


def identity(folder):
    files = {}
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            raise ValueError("Linked package entry")
        if path.is_file() and "__pycache__" not in path.parts:
            files[str(path.relative_to(folder))] = (hashlib.sha256(path.read_bytes()).hexdigest(),
                                                    path.stat().st_mode & 0o111)
    return files


def run(cmd, cwd, env, payload=None):
    result = subprocess.run(cmd, input=payload, cwd=cwd, env=env, text=True,
                            capture_output=True, timeout=20)
    if result.returncode:
        raise RuntimeError(f"Probe failed ({result.returncode}): {result.stderr[:240]}")
    return result.stdout


def benchmark(core, cwd, samples=100):
    hooks = json.loads((core / "hooks/hooks.json").read_text())["hooks"]
    env = dict(PATH=os.environ["PATH"], TMPDIR=str(cwd), PLUGIN_ROOT=str(core), HOME=str(cwd))
    timings = {}
    for kind, entries in hooks.items():
        command = entries[0]["hooks"][0]["command"]
        payload = json.dumps(dict(hook_event_name=kind, session_id="fixture", cwd=str(cwd),
                                  source="startup", tool_name="Bash",
                                  tool_input={"command": "rtk git status"},
                                  tool_response={"exit_code": 0}))
        elapsed = []
        for _ in range(samples + 1):
            start = time.monotonic()
            output = run(["/bin/sh", "-c", command], cwd, env, payload)
            elapsed.append(round(1000 * (time.monotonic() - start), 2))
            if output.strip():
                raise RuntimeError("Unexpected guidance on ordinary event")
        timings[kind] = dict(warm_samples=samples, cold_ms=elapsed[0],
                             p95_ms=sorted(elapsed[1:])[math.ceil(samples * .95)-1])
    return timings


def hook_evidence(entries):
    owned = [item for item in entries if item.get("pluginId") == "reinsly@reinsly"]
    events = [item["eventName"] for item in owned]
    return dict(registered=set(events) == {"sessionStart", "preToolUse", "postToolUse"},
                trusted=bool(owned) and all(item["trustStatus"] == "trusted" for item in owned),
                duplicate=len(events) != len(set(events)),
                enabled=all(item["enabled"] for item in owned))


def inspect_registry(home, env):
    """Read the isolated host registry. Never review or grant trust."""
    requests = [{"id": 0, "method": "initialize", "params": {
        "clientInfo": {"name": "reinsly_test", "version": "1"},
        "capabilities": {"experimentalApi": True}}},
        {"id": 1, "method": "hooks/list", "params": {"cwds": []}}]
    with subprocess.Popen(["codex", "app-server"], cwd=home, env=env, text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as process:
        deadline = threading.Timer(10, process.kill)
        deadline.start()
        try:
            for request in requests:
                process.stdin.write(json.dumps(request) + "\n")
                process.stdin.flush()
                for line in process.stdout:
                    message = json.loads(line)
                    if message.get("id") == request["id"]:
                        if request["id"] == 1:
                            return hook_evidence(message["result"]["data"][0]["hooks"])
                        break
        finally:
            deadline.cancel()
            process.kill()
    raise RuntimeError("No hook registry response")


def stage(source, destination, expected, *, alternate):
    stage_trees((source, destination), update=True)
    if alternate:
        manifest = destination / "plugin.json"
        data = json.loads(manifest.read_text())
        manifest.write_text(json.dumps(dict(data, version=expected)))
        with (destination / "references/boundaries.md").open("a") as reference:
            reference.write("\nSynthetic alternate version.\n")


def project_instruction(section):
    text = (ROOT / "AGENTS.md").read_text()
    heading = f"## {section}\n"
    if text.count(heading) != 1:
        raise ValueError(f"Expected one {section} section in AGENTS.md")
    rule = text.partition(heading)[2].partition("\n## ")[0].strip()
    if not rule:
        raise ValueError(f"Empty {section} section")
    return rule


def exercise(base, samples):
    home = base / "clean"
    source = base / "market"
    home.mkdir()
    (home / "codex").mkdir(mode=0o700)
    env = dict(PATH=os.environ["PATH"], HOME=str(home), CODEX_HOME=str(home / "codex"),
               XDG_CONFIG_HOME=str(home / "config"), TMPDIR=str(home))
    stage_marketplace(ROOT, source)

    def codex(*args):
        return json.loads(run(["codex", "plugin", *args, "--json"], home, env))

    def visible(prompt):
        return run(["codex", "debug", "prompt-input", prompt], home, env)

    cases = json.loads((ROOT / "tests/scenarios/behavior.json").read_text())
    shutil.copyfile(ROOT / "AGENTS.md", home / "AGENTS.md")
    for section, case in (("Bounded log analysis", 6), ("Workspace continuity", 8)):
        rule = project_instruction(section)
        prompt = cases[case - 1]["prompt"]
        rendered = run(["codex", "debug", "prompt-input", "--disable", "hooks", prompt], home, env)
        if rendered.count(rule) != 1 or prompt not in rendered or rendered.index(rule) > rendered.index(prompt):
            raise RuntimeError(f"{section} must appear once before the request without plugins")
    # Exercise installed skills without the maintainer checkout's instructions.
    (home / "AGENTS.md").unlink()
    if "reinsly:plan-implementation:" in visible(cases[0]["prompt"]):
        raise RuntimeError("Host is not isolated")
    codex("marketplace", "add", str(source))
    version = json.loads((source / "plugins/reinsly/plugin.json").read_text())["version"]
    major, minor, patch = version.split(".")
    alternate = f"{major}.{minor}.{int(patch)+1}"
    (home / ".reinsly").mkdir()
    config = home / ".reinsly/config.toml"
    for step, expected in enumerate((version, alternate, version)):
        config.write_text("schema_version=1\ncommunication.summary=" + ("false" if step == 1 else "true"))
        if step:
            for name in reversed(NAMES):
                codex("remove", name + "@reinsly")
        for name in NAMES:
            package = source / "plugins" / name
            stage(ROOT / "plugins" / name, package, expected, alternate=step == 1)
            result = codex("add", name + "@reinsly")
            installed = Path(result["installedPath"]).resolve()
            if (not installed.is_relative_to(home.resolve()) or result["version"] != expected
                    or identity(installed) != identity(package)):
                raise RuntimeError("Installed identity mismatch")
            if name == "reinsly":
                core = installed
                if run([str(core / "bin/reinsly"), "--version"], home, env).strip() != expected:
                    raise RuntimeError("Wrong executable version")
                key = "communication.summary"
                resolved = json.loads(run([str(core / "bin/reinsly"), "explain", key, "--json"], home, env))
                if resolved["settings"][key]["value"] is not (step != 1):
                    raise RuntimeError("Project preferences were not restored")
                if "reinsly-apple:build-apple-app:" in visible(cases[0]["prompt"]):
                    raise RuntimeError("Unexpected extension discovery")
        skills = [f"{f.parents[2].name}:{f.parent.name}:"
                  for f in (source / "plugins").glob("*/skills/*/SKILL.md")]
        rendered = visible(cases[step]["prompt"])
        if not skills or not all(skill in rendered for skill in skills):
            raise RuntimeError("Skill metadata unavailable")
        registry = inspect_registry(home, env)
        if not registry["registered"] or registry["duplicate"] or not registry["enabled"]:
            raise RuntimeError("Unexpected hook registry")
        print(f"Step {step+1}: {expected} both payloads matched, {len(skills)} skills visible, "
              f"3 registered hooks, trusted={registry['trusted']}", flush=True)
    if samples:
        print(json.dumps(benchmark(core, home, samples), indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=int, default=100)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="reinsly-probe-") as folder:
        exercise(Path(folder).resolve(), args.samples)
