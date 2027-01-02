"""Opt-in, narrow PreToolUse checks. Project authority remains independent."""
import os
import re
import shlex
import time
from pathlib import Path


def session_notes(policy, source, now):
    notes = []
    if policy.get("hooks.session.freshness"):
        if source in ("startup", "fork"):
            observed = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(now))
            notes.append(f"Session event observed {observed}. Verify the host session ID and original "
                         "start privately before using time-limited evidence.")
        else:
            notes.append("Recheck freshness using the original session start. Never reset it on resume.")
    if source in ("startup", "fork"):
        if policy.get("hooks.session.slice"):
            notes.append("For implementation, name the active behavior slice, owner and stop condition.")
        if policy.get("hooks.session.presence"):
            from shutil import which
            tools = (("shell", "rtk"), ("markdown", "mdq"), ("semantic", "serena"))
            selected = [tool for cap, tool in tools if policy.get(f"tools.{cap}.provider") == tool
                        and policy.get(f"tools.{cap}.mode") != "disabled" and policy.allows(tool)]
            if selected:
                notes.append("CLI presence only. " + ", ".join(
                    tool + (" found" if which(tool) else " missing") for tool in selected))
    return notes


def protected(args, root, names):
    """Only direct literal forms. Never guess the remote or destination."""
    if not args:
        return False
    op, *rest = args
    if op == "commit":
        options = iter(rest)
        for item in options:
            if item == "--":
                break
            if item == "--dry-run":
                return False
            if item in ("-m", "--message", "-F", "--file", "-C", "-c", "--author", "--date"):
                next(options, None)
        head = root / ".git/HEAD"
        if head.parent.is_symlink() or head.is_symlink() or not head.is_file():
            return False
        with head.open("rb") as stream:
            return stream.read(512).strip() in {b"ref: refs/heads/" + name.encode() for name in names}
    if op == "branch":
        if rest[:1] in (["-d"], ["-D"]):
            return any(arg in names for arg in rest[1:])
        return len(rest) >= 2 and rest[0] == "-f" and rest[1] in names
    if op == "update-ref":
        if rest[:1] == ["-d"]:
            rest = rest[1:]
        return bool(rest) and rest[0].removeprefix("refs/heads/") in names
    if op == "push":
        return push_targets(rest, names)
    return False


def push_targets(args, names):
    """Separate the remote, value-taking options and literal destination refs."""
    from getopt import GetoptError, gnu_getopt
    flags = ("verbose quiet delete dry-run porcelain force force-with-lease force-if-includes "
             "thin set-upstream progress prune verify follow-tags signed atomic ipv4 ipv6").split()
    values = ["repo=", "push-option=", "receive-pack=", "exec=", "recurse-submodules="]
    # Git's optional long option values require '='. They never consume a ref.
    args = [a.split("=", 1)[0] if a.startswith(("--force-with-lease=", "--signed=")) else a
            for a in args]
    try:
        options, operands = gnu_getopt(args, "vqdnfu46o:", flags + ["no-" + f for f in flags] + values)
    except GetoptError:
        return False
    dry = False
    remote = False
    for option, _ in options:
        if option in ("-n", "--dry-run", "--no-dry-run"):
            dry = option != "--no-dry-run"
        if option == "--repo":
            remote = True
    if dry:
        return False
    refs = iter(operands if remote else operands[1:])
    for ref in refs:
        if ref == "tag":
            # Git expands this two-argument form into refs/tags/<name>.
            next(refs, None)
            continue
        destination = ref.removeprefix("+").rsplit(":", 1)[-1]
        if destination.startswith("refs/") and not destination.startswith("refs/heads/"):
            continue
        if destination.removeprefix("refs/heads/") in names:
            return True
    return False


def tracked_edit(args, root, cwd):
    """Check a single literal sed -i target without refreshing the Git index."""
    if not args or args[0] != "-i" or len(args) < 3:
        return False
    name = args[-1]
    if not re.fullmatch(r"[\w./-]+", name) or name.startswith(("-", "/")) or ".." in Path(name).parts:
        return False
    target = Path(cwd).resolve() / name
    if not target.is_relative_to(root) or target.resolve() != target or not target.is_file():
        return False
    import subprocess
    from shutil import which
    binary = which("git", path=os.defpath)
    if not binary or not os.path.isabs(binary) or Path(binary).resolve().is_relative_to(root):
        return False
    env = {"PATH": os.defpath}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_NO_LAZY_FETCH="1")
    try:
        return subprocess.run([binary, "-c", "core.fsmonitor=false", "--literal-pathspecs", "ls-files",
                               "--cached", "--error-unmatch", "--", str(target.relative_to(root))],
                              cwd=root, env=env, timeout=0.25, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def violation(policy, event):
    def enabled(name):
        return policy.hook_setting("hooks.guards." + name) != "off"

    tool, data = event.get("tool_name"), event.get("tool_input", {})
    if tool in ("Agent", "spawn_agent") and enabled("subagents"):
        if event.get("permission_mode") == "bypassPermissions":
            return "subagents", "Use a project-approved permission mode for delegation."
    if not isinstance(data, dict) or not isinstance(tool, str):
        return
    if enabled("pr_titles") and re.fullmatch(
            r"mcp__(?:github_mcp_server__|codex_apps__github_)(?:create|update)_pull_request", tool):
        from .validation import validate_name
        if "title" in data or tool.endswith("create_pull_request"):
            title = data.get("title")
            if not isinstance(title, str) or validate_name("pr-title", title, suffix=policy.get("naming.suffix")):
                return "pr_titles", "Check the proposed pull request title against the project naming rules."
    if tool != "Bash" or not (enabled("branches") or enabled("tracked_edits")):
        return
    command = data.get("command")
    if not isinstance(command, str) or re.search(r"[;&|<>$\x60\n\r]", command):
        return
    try:
        words = shlex.split(command)
        # A hash inside a ref is data. Skip trailing shell comments only.
        for i, word in enumerate(words):
            if word.startswith("#"):
                words = words[:i]
                break
    except ValueError:
        return
    if words[:1] == ["rtk"]:
        words = words[2:] if words[1:2] == ["proxy"] else words[1:]
    if words[:1] == ["git"] and enabled("branches"):
        if protected(words[1:], policy.root, policy.get("hooks.protected_branches")):
            return "branches", "Use a topic branch and pull request for protected branches."
    if words[:1] == ["sed"] and enabled("tracked_edits"):
        if tracked_edit(words[1:], policy.root, event.get("cwd", str(policy.root))):
            return "tracked_edits", "Use a reviewable patch for this tracked file."
