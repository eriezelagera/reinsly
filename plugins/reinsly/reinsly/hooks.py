"""Stateless decisions apart from bounded session-local suppression."""
import re
import json
import time
from pathlib import Path

from . import PACKAGE
from .config import resolve
from .failures import classify, CODES
from .state import Scope, cache_base, clear, cleanup, digest, update_state

EVENTS = {"SessionStart": "session_start", "PreToolUse": "pre_tool_use", "PostToolUse": "post_tool_use", "Stop": "stop"}
RECOVERY = {
    "semantic": "Verify Serena’s active project and connection before relying on symbols.",
    "context": "Check the approved retrieval provider and session scope before querying again.",
    "apple_build": "Verify the active Apple workspace, scheme and available destination before retrying.",
    "shell": "Check RTK availability and the project’s permitted shell fallback.",
    "markdown": "Check MDQ availability and the permitted section extraction fallback.",
}


def route(policy, capability, provider, note, *, fallback, exact=True):
    setting = "tools." + capability
    mode = policy.get(setting + ".mode")
    if mode == "disabled" or not policy.allows(provider) or policy.get(setting + ".provider", provider) != provider:
        return
    if mode != "required" and policy.allows(fallback) and fallback in policy.get(setting + ".fallback", ()):
        return
    return capability, note, exact and mode == "required"


def pre(event, policy, scope):
    tool = event.get("tool_name")
    apple = (policy.version == 2 and policy.hook_setting("hooks.routing.apple") and policy.allows("mobilebuildmcp")
             and policy.get("tools.apple_build.mode") in ("preferred", "required")
             and policy.get("tools.apple_build.provider") == "mobilebuildmcp")
    if apple and isinstance(tool, str):
        if re.fullmatch(r"mcp__mobilebuildmcp__(?:build(?:_run)?|test)_(?:macos|sim)", tool):
            return "apple-destination", ("Verify MobileBuildMCP defaults, project, scheme and destination "
                                         "before the first run and after destination changes."), False
        if tool == "apply_patch":
            data = event.get("tool_input")
            patch = data.get("command", data.get("input")) if isinstance(data, dict) else data
            if isinstance(patch, str) and re.search(
                    r"(?m)^\*\*\* (?:(?:Update|Add|Delete) File|Move to): [^\r\n]+\.swift\r?$", patch):
                return "apple-swift", "Before Swift edits, check scope, project preflight and affected targets.", False
    if tool != "Bash":
        return
    command = event.get("tool_input", {}).get("command", "")
    if (command in ("git status", "git diff --stat")
            or policy.version == 2 and command in ("git status -sb", "git status --short", "git log --oneline")):
        return route(policy, "shell", "rtk", "Use RTK for this Git check.", fallback="git")
    if re.fullmatch(r"xcodebuild (?:build|test|archive)", command):
        if (policy.get("tools.apple_build.mode") == "required"
                and policy.get("tools.apple_build.provider") == "mobilebuildmcp"):
            return "apple-route", "Use the required MobileBuildMCP route for this operation.", True
        if apple and (not policy.allows("xcodebuild") or "xcodebuild" not in policy.get("tools.apple_build.fallback", [])):
            return "apple-route", "Prefer MobileBuildMCP. Verify any required CLI fallback.", False
    root = Path(scope.workspace).resolve()
    cwd = Path(event.get("cwd", root)).resolve()
    if ".log" in command and policy.hook_setting("hooks.routing.logs"):
        from .log_reads import large_log_read
        if large_log_read(command, root, cwd):
            methods = {"compare-log-errors": "reinsly compare-log-errors", "rg": "rg -c"}
            choices = " or ".join(command for name, command in methods.items() if policy.allows(name))
            note = "Read docs separately. Never cat the log. Count by type over the whole log"
            if choices:
                note += f" ({choices})"
            note += ". Limit and redact matches. Delta = current - previous."
            if policy.get("tools.context.mode") != "disabled" and policy.allows(
                    policy.get("tools.context.provider", "context-mode")):
                note += " For complex cases check approved context tools first."
            return "large-log", note, False
    # Only simple, single-file commands. A line range alone cannot establish intent.
    reader, _, name = re.sub(r"^rtk (?:proxy )?", "", command).rpartition(" ")
    if not re.fullmatch(r"[\w./-]+\.(py|md)", name) or ".." in Path(name).parts or name.startswith("-"):
        return
    lane = "semantic" if name.endswith(".py") else "markdown"
    if not policy.hook_setting("hooks.routing." + lane):
        return
    path = cwd / name
    if not path.is_relative_to(root) or path.resolve() != path or not path.is_file():
        return
    if reader == "cat":
        if path.suffix == ".md" and path.stat().st_size > 65536:
            return route(policy, "markdown", "mdq", "Use MDQ to select the relevant Markdown section first.",
                         fallback="cat")
        return
    symbol = re.fullmatch(r"""rg (?:-n )?(['"])\^?(?:async )?(?:def|class) \w+\1""", reader)
    lines = re.fullmatch(r"""sed -n (['"])\d+,\d+p\1""", reader)
    if path.suffix == ".py" and (symbol or lines):
        return route(policy, "semantic", "serena", "For symbol navigation, check the active project and use Serena.",
                     fallback="text-search" if symbol else "sed", exact=bool(symbol))
    if path.suffix == ".md" and re.fullmatch(r"""rg (?:-n )?(['"])\^?#{1,6} [\w .-]+\1""", reader):
        return route(policy, "markdown", "mdq", "Use MDQ for a Markdown section.", fallback="rg")


def failure(event):
    tool = event.get("tool_name", "")
    result = event.get("tool_response")
    if tool == "Bash":
        data = event.get("tool_input")
        command = data.get("command") if isinstance(data, dict) else None
        if not isinstance(command, str):
            return
        match = re.fullmatch(r"(rtk|mdq)(?: [\w./ -]+)?", command)
        if not match:
            return
        provider = match[1]
        if isinstance(result, dict) and result.get("exit_code") == 127:
            return provider, "command_not_found"
        # Unified exec sends output alone. Match one shell diagnostic for
        # the direct invocation. Never forward text or infer a permission.
        if isinstance(result, str) and re.fullmatch(
                rf"(?:zsh:1: command not found: {provider}|(?:ba)?sh: line 1: {provider}: command not found"
                rf"|sh: 1: {provider}: not found)\r?\n?", result):
            return provider, "command_not_found"
        return
    if not isinstance(result, dict):
        return
    match = re.fullmatch(r"mcp__(serena|mobilebuildmcp|context[-_]mode)__.+", tool)
    if match and result.get("isError") is not False:
        details = result.get("structuredContent") or result
        if isinstance(details, dict):
            return match[1].replace("_", "-"), details.get("code")


def workflow_note(policy):
    note = ("For engineering tasks, follow project instructions. Before exploring, select the applicable "
            "Reinsly skill from this session's enabled skills. Use skills.list then skills.read with the "
            "listed package when available. Use only that installation for shared files and commands. "
            "Never search plugin caches, even if the skill is missing. ")
    if not policy.get("harness.enabled"):
        return (note + "Harness disabled. Do not run or draft optional helper scripts, even documented "
                "read-only diagnostics. Inspect inputs directly. Skip optional providers and use plain "
                "shell commands from the start, without RTK, MDQ or Serena. Keep required checks.")
    excluded = ", ".join(policy.get("harness.exclude"))
    if len(excluded) > 256:
        note += "Check harness.exclude in .reinsly/config.toml first and skip all listed IDs. "
    elif excluded:
        note += ("From the first command, skip these providers and helpers, including wrappers and drafts "
                 f"(script names without extensions): {excluded}. ")
    return (note + "Check preferred tools and reuse suitable approved helpers within project permissions. "
            "For repeated nontrivial checks, privately test and reuse one script when allowed. Ask before adoption.")


def handle(event, policy, state):
    kind = event.get("hook_event_name")
    if not state or kind not in EVENTS or not policy.get("hooks." + EVENTS[kind]):
        return
    if kind == "Stop":
        from .stop import validate
        return validate(policy, event)
    now = time.time()
    field = "issued"
    remove = {}
    if kind == "SessionStart":
        source = event.get("source")
        owner = policy.get("continuity.owner")
        if source == "clear":
            clear(state)
            return
        if source not in ("startup", "resume", "fork", "compact"):
            return
        notes = [workflow_note(policy)]
        if source == "startup":
            cleanup(state, now)
            required = policy.get("policy.required_capabilities")
            if required:
                notes.append("Verify required project routes before use: " + ", ".join(required) + ".")
        elif ((source == "fork" and owner in ("auto", "reinsly"))
              or (source in ("resume", "compact") and owner == "reinsly")):
            notes.append("Read this workspace's designated checkpoint before answering, even in read-only "
                         "mode. Recheck local policy and authorization before continuing.")
        if policy.get("session.auto_title") and policy.allows("session-title"):
            notes.append('Task titles enabled. On a new or changed primary task, run the bundled '
                         'reinsly session-title "Short task summary" once. Omit private details and skip side questions.')
        if policy.version == 2:
            from .guards import session_notes
            notes.extend(session_notes(policy, source, now))
        if not update_state(state, {"issued": [source]}, now, claim=True):
            notes.clear()
        if owner in ("auto", "reinsly") and source in ("startup", "resume", "compact"):
            from .session_limit import limit
            if limit(state, "cue", now).get("remind"):
                notes.append("Session deadline reached. In your reply, give a brief handoff for the next "
                             "session with verified progress, blockers and the next permitted action.")
        if notes:
            return {"hookSpecificOutput": {"hookEventName": kind, "additionalContext": " ".join(notes)}}
        return
    if kind == "PreToolUse":
        if policy.version == 2:
            from .guards import violation
            finding = violation(policy, event)
            if finding:
                guard, message = finding
                if policy.get("hooks.guards." + guard) == "block":
                    return {"hookSpecificOutput": {"hookEventName": kind, "permissionDecision": "deny",
                                                   "permissionDecisionReason": message}}
                if update_state(state, {"issued": ["guard-" + guard]}, now, claim=True):
                    return {"hookSpecificOutput": {"hookEventName": kind, "additionalContext": message}}
                return
        advice = pre(event, policy, state)
        if not advice:
            return
        key, note, required = advice
        lane = "apple" if key.startswith("apple-") else "logs" if key == "large-log" else key
        if not policy.hook_setting("hooks.routing." + lane):
            return
        level = policy.get("enforcement.tool_routing")
        if level == "block" and required:
            return {"hookSpecificOutput": {"hookEventName": kind, "permissionDecision": "deny",
                                           "permissionDecisionReason": note + " Stop if the required route is unavailable."}}
        if level in ("warn", "block") and key not in ("large-log", "apple-swift", "apple-destination"):
            # One warning and one escalation per route, even across concurrent calls.
            if update_state(state, {field: [key]}, now, claim=True):
                return {"hookSpecificOutput": {"hookEventName": kind, "additionalContext": "Warning: " + note}}
            key, note = key + "-repeat", "Repeated deviation. " + note
    else:
        response = event.get("tool_response")
        if isinstance(response, dict) and response.get("isError") is False:
            tool = event.get("tool_name", "")
            if not tool.startswith("mcp__"):
                return
            provider = tool.split("__")[1].replace("_", "-")
            if provider in CODES and policy.allows(provider):
                cap, codes = CODES[provider]
                if policy.get(f"tools.{cap}.provider", provider) != provider:
                    return
                update_state(state, {}, now, remove={"diagnosed": [digest(cap, c) for c in codes]})
            return
        provider, code = failure(event) or (None, None)
        cap = classify({"provider": provider, "code": code})
        if not cap or not policy.allows(provider) or policy.get(f"tools.{cap}.mode") == "disabled":
            return
        if policy.get(f"tools.{cap}.provider", provider) != provider:
            return
        field, key = "diagnosed", digest(cap, code)
        remove = {"verified": [cap]}
    if not update_state(state, {field: [key]}, now, remove=remove, claim=True):
        return
    if field == "diagnosed":
        from .doctor import diagnose, observe
        observed = observe(config=policy, scope=cap) if cap in ("shell", "markdown") else {}
        report = diagnose(cap, observed, config=policy)
        note = RECOVERY[cap] + " (" + report["status"] + ")"
    return {"hookSpecificOutput": {"hookEventName": kind, "additionalContext": note}}


def package_version():
    return json.loads((PACKAGE / "plugin.json").read_bytes())["version"]


def session_scope(root, session, config):
    head = root / ".git/HEAD"
    revision = ""
    git = root / ".git"
    if git.is_symlink() or git.is_file() or head.is_symlink():
        # Never follow repository-controlled pointers outside this workspace.
        session = ""
    elif head.is_file():
        with head.open("rb") as f:
            revision = digest(f.read(512).hex())
    return Scope(str(root), session, revision, digest(package_version(), config.history), cache_base())


def dispatch(event):
    cwd, session = event.get("cwd"), event.get("session_id")
    if not isinstance(cwd, str) or not isinstance(session, str) or not session or not Path(cwd).is_absolute():
        return
    return dispatch_resolved(event, resolve(Path(cwd), discover=True))


def dispatch_resolved(event, config):
    root, session = config.root, event["session_id"]
    if event.get("hook_event_name") == "SessionStart" and not config.get("hooks.session_start"):
        return
    return handle(event, config, session_scope(root, session, config))
