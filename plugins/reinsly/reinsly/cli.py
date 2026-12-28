"""Command interface for the bundled executable."""
import argparse
import json
import sys
from pathlib import Path

from . import PACKAGE
from .config import resolve, ConfigError
from .profiles import project_root, read
from .explain import explain, render
from .validation import validate_package


def main(argv) -> int:
    parser = argparse.ArgumentParser(prog="reinsly")
    version = json.loads((PACKAGE / "plugin.json").read_text())["version"]
    parser.add_argument("--version", action="version", version=version)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--personal", type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    show = commands.add_parser("explain")
    show.add_argument("key", nargs="?")
    show.add_argument("--overrides", action="store_true")
    show.add_argument("--json", action="store_true")
    health = commands.add_parser("doctor")
    for flag in ("--hooks", "--deep", "--json"):
        health.add_argument(flag, action="store_true")
    validate = commands.add_parser("validate")
    validate.add_argument("--scope", choices=("package", "project"), default="package")
    validate.add_argument("--evidence", type=Path)
    validate.add_argument("--candidate")
    validate.add_argument("--deep", action="store_true", help="Probe required local routes")
    args = parser.parse_args(argv)
    root = args.root.resolve() if args.root else project_root(Path.cwd())
    if args.action in ("explain", "doctor") or args.scope == "project":
        try:
            config = resolve(root, read(args.personal) if args.personal else None)
            if args.action == "validate":
                from .validation import validate_project
                issues = validate_project(config, args.candidate, args.evidence, deep=args.deep)
                print("\n".join(issues) or "Project checks passed within supplied scope")
                return 2 if issues else 0
            if args.action == "doctor":
                from .doctor import diagnose, observe, render_health, EXIT
                report = diagnose("hooks" if args.hooks else "all",
                                  {} if args.hooks else observe(args.deep, config=config), args.deep, config=config)
                print(json.dumps(report) if args.json else render_health(report))
                return EXIT[report["status"]]
            report = explain(config, args.key, args.overrides)
            print(json.dumps(report) if args.json else render(report))
            return 0
        except ConfigError as error:
            if getattr(args, "json", False):
                print(json.dumps(dict(schema_version=1, status="ERROR", reason=str(error))))
            else:
                print(error, file=sys.stderr)
            return 3
    if not args.root and not (root / ".agents/plugins/marketplace.json").exists():
        root = PACKAGE
    issues = validate_package(root)
    print("\n".join(issues) or "Valid package")
    return int(bool(issues))
