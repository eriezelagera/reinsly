"""Command interface for the bundled executable."""
import argparse
import json
import sys
from pathlib import Path

from . import PACKAGE
from .config import resolve_project, ConfigError
from .profiles import ProjectFiles, project_root
from .explain import explain, render
from .validation import validate_name, validate_name_pair, validate_package


def main(argv) -> int:
    parser = argparse.ArgumentParser(prog="reinsly")
    version = json.loads((PACKAGE / "plugin.json").read_text())["version"]
    parser.add_argument("--version", action="version", version=version)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--personal", type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    install = commands.add_parser("verify-install", help="Check the marketplace and cached Core and Apple against the project pin")
    source = install.add_mutually_exclusive_group()
    source.add_argument("--skill-path", type=Path, help="Check an absolute SKILL.md path reported by the host")
    source.add_argument("--candidate", metavar="FULL_REVISION",
                         help="Print proposed pin lines for this reviewed revision instead of checking the saved pin")
    title = commands.add_parser("session-title", help="Update the active Codex task title when enabled")
    title.add_argument("task")
    limit = commands.add_parser("session-limit", help="Check or explicitly enable a session deadline")
    limit.add_argument("operation", choices=("enable", "status", "disable"))
    limit.add_argument("--json", action="store_true")
    compare_log = commands.add_parser("compare-log-errors", help="Count ERROR codes and compute a signed change")
    compare_log.add_argument("log", type=Path)
    compare_log.add_argument("--type", required=True)
    compare_log.add_argument("--previous", type=int, required=True)
    watch = commands.add_parser("monitor", help="Poll an approved read-only check while it returns 75")
    watch.add_argument("--timeout", type=int, required=True, help="Total seconds, at most 86400")
    watch.add_argument("--interval", type=int, default=5)
    watch.add_argument("--check", nargs=argparse.REMAINDER, required=True, help="Absolute executable and arguments")
    naming = commands.add_parser("check-name", help="Check shared Git naming defaults")
    naming.add_argument("kind", choices=("branch", "commit", "pr-title"))
    naming.add_argument("value")
    naming.add_argument("--actual", help="Exact saved value for comparison")
    pair = commands.add_parser("check-name-pair", help="Check shared commit and PR title defaults")
    pair.add_argument("commit")
    pair.add_argument("pr_title")
    pair.add_argument("--single-change", action="store_true", help="Also require identical wording")
    size = commands.add_parser("change-size", help="Count production additions and deletions")
    size.add_argument("--base", required=True)
    size.add_argument("--head")
    size.add_argument("--json", action="store_true")
    show = commands.add_parser("explain")
    show.add_argument("key", nargs="?")
    show.add_argument("--risk")
    show.add_argument("--overrides", action="store_true")
    show.add_argument("--json", action="store_true")
    health = commands.add_parser("doctor")
    health.add_argument("--tool-inventory", action="append", nargs="+", default=[])
    health.add_argument("--context-tools", nargs="+", metavar="NAME",
                        help="Reported provider ID followed by operations visible in the active workspace")
    for flag in ("--hooks", "--deep", "--json"):
        health.add_argument(flag, action="store_true")
    validate = commands.add_parser("validate")
    validate.add_argument("--scope", choices=("package", "project"), default="package")
    validate.add_argument("--evidence", type=Path)
    validate.add_argument("--candidate")
    validate.add_argument("--phase", choices=("preflight", "postflight"))
    validate.add_argument("--require-session-limit", action="store_true")
    validate.add_argument("--require-cleanup", action="store_true")
    validate.add_argument("--run-id")
    validate.add_argument("--risk")
    validate.add_argument("--scope-id")
    validate.add_argument("--base")
    validate.add_argument("--json", action="store_true")
    validate.add_argument("--deep", action="store_true", help="Probe required local routes")
    args = parser.parse_args(argv)
    if args.action == "verify-install":
        from .install import verify
        try:
            pins = verify(args.root, args.candidate, args.skill_path)
        except ValueError as error:
            print(f"Reinsly verification failed: {error}", file=sys.stderr)
            return 1
        except (OSError, KeyError, TypeError, RecursionError):
            print("Cannot read the marketplace or cached plugin pair.", file=sys.stderr)
            return 1
        if args.candidate is None:
            print("Verified project pin, marketplace and cached Core and Apple files")
            if args.skill_path:
                print("Supplied skill path matches the verified cache")
            print("Active session unverified. Check actual skill use in the host.")
        print(pins)
        return 0
    if (args.action == "validate" and args.scope != "project"
            and any((args.phase, args.risk, args.base, args.scope_id, args.json, args.require_session_limit,
                     args.require_cleanup, args.run_id is not None))):
        parser.error("Governance options require --scope project")
    if args.action == "validate" and args.run_id is not None:
        from .ledger import valid_id
        if not valid_id(args.run_id):
            parser.error("Expected an opaque cleanup run ID")
    if args.action == "compare-log-errors":
        from .log_compare import compare
        try:
            print(json.dumps(compare(args.log, args.type, args.previous), sort_keys=True))
        except (OSError, ValueError):
            print("Comparison unavailable. Check the file, format and previous count.", file=sys.stderr)
            return 2
        return 0
    if args.action == "monitor":
        from .monitor import wait_for
        try:
            status = wait_for(args.check, args.timeout, args.interval)
        except (ValueError, OSError):
            parser.error("Invalid monitor settings or inaccessible check")
        print({0: "Check completed", 1: "Check failed", 124: "Check still unverified at time limit"}[status])
        return status
    if args.action != "validate" or args.scope == "project":
        try:
            with ProjectFiles() as files:
                files.select(args.root or Path.cwd(), discover=not args.root)
                personal = files.read(args.personal) if args.personal else None
                config = resolve_project(files, personal)
            root = config.root
            if args.action in ("check-name", "check-name-pair"):
                suffix = config.get("naming.suffix")
                if args.action == "check-name-pair":
                    issues = validate_name_pair(args.commit, args.pr_title, suffix=suffix,
                                                single_change=args.single_change)
                else:
                    issues = validate_name(args.kind, args.value, args.actual, suffix=suffix)
                print("\n".join(issues) or "Shared naming syntax passed. Project acceptance unverified.")
                return 2 if issues else 0
            if args.action == "change-size":
                from .size import count
                try:
                    report = count(config, args.base, args.head)
                    line = ("{status} {total}/{reference} (+{added} -{deleted}, "
                            "{uncounted} uncounted)").format(**report)
                except (ValueError, OSError, RecursionError):
                    line = "Change size unavailable. Check scope, revisions and working tree."
                    report = dict(status="BLOCKED", reason=line)
                print(json.dumps(report) if args.json else line)
                return 0 if report["status"] == "COMPLETE" else 2
            if args.action == "session-limit":
                from .session_limit import run_limit
                report = run_limit(root, config, args.operation)
                status = report["status"]
                print(json.dumps(report) if args.json else
                      "Session limit " + status + (". Prepare a handoff." if status == "due" else ""))
                return 2 if status in ("due", "unknown") else 0
            if args.action == "session-title":
                from .session_title import rename
                try:
                    status = rename(root, config, args.task)
                except (OSError, ValueError, RuntimeError):
                    print("Session title unverified. Check the current thread and host.", file=sys.stderr)
                    return 2
                print("Session title " + status)
                return 0
            if args.action == "validate":
                from .validation import project_report
                report = project_report(config, args.candidate, args.evidence, deep=args.deep,
                                        phase=args.phase, risk=args.risk, base=args.base, scope_id=args.scope_id,
                                        require_session_limit=args.require_session_limit,
                                        require_cleanup=args.require_cleanup, run_id=args.run_id)
                lines = report["issues"] + ["Advisory: " + warning for warning in report["warnings"]]
                if "handoff" in report:
                    lines.append(report["handoff"]["text"])
                print(json.dumps(report) if args.json else
                      "\n".join(lines) or "Project checks passed within supplied scope")
                return 2 if report["issues"] else 0
            if args.action == "doctor":
                from .doctor import diagnose, observe, render_health, inventories, EXIT
                if args.hooks and args.tool_inventory:
                    raise ConfigError("Tool inventory requires a full diagnosis")
                observations = {} if args.hooks else observe(args.deep, config=config)
                if args.context_tools:
                    from .capabilities import Observation
                    provider, *operations = args.context_tools
                    if (args.hooks or not operations
                            or provider != config.get("tools.context.provider", "context-mode")
                            or provider in {"hooks", "installed_version", "apple_version", "payload_matches"}
                            or provider in observations and provider != "context-mode"):
                        raise ConfigError("Expected active context provider and operations for a full diagnosis")
                    observations[provider] = Observation("available", tuple(operations))
                inventories(config, observations, args.tool_inventory)
                report = diagnose("hooks" if args.hooks else "all", observations, args.deep, config=config)
                print(json.dumps(report) if args.json else render_health(report))
                return EXIT[report["status"]]
            report = explain(config, args.key, args.overrides, args.risk)
            print(json.dumps(report) if args.json else render(report))
            return 0
        except ConfigError as error:
            if getattr(args, "json", False):
                print(json.dumps(dict(schema_version=1, status="ERROR", reason=str(error))))
            else:
                print(error, file=sys.stderr)
            return 3
    root = args.root.resolve() if args.root else project_root(Path.cwd())
    if not args.root and not (root / ".agents/plugins/marketplace.json").exists():
        root = PACKAGE
    issues = validate_package(root)
    print("\n".join(issues) or "Valid package")
    return int(bool(issues))
