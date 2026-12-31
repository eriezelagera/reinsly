"""Read-only package and marketplace checks."""
import json
import os
import re
from pathlib import Path

NAMES = ("reinsly", "reinsly-apple")
SKILLS = {
    "reinsly": {"plan-implementation", "implement-change", "investigate-bug",
                "review-code", "validate-change", "prepare-delivery",
                "compare-log-errors", "resume-project-work"},
    "reinsly-apple": {"build-apple-app", "run-apple-tests", "debug-apple-runtime",
                      "review-swift-code", "validate-apple-platforms", "prepare-apple-release"},
}


def validate_name(kind, value, actual=None, *, suffix=None):
    """Check the shared naming defaults and an optional exact readback."""
    if kind == "branch":
        if not re.fullmatch(r"(?:feat|fix|hotfix|chore|release)/[a-z0-9]+(?:-[a-z0-9]+)*", value):
            return ["Expected a purpose prefix and lowercase hyphenated branch description"]
    elif kind in ("commit", "pr-title"):
        if suffix:
            if not value.endswith(" " + suffix) or value.count(suffix) != 1:
                return ["Expected exactly one terminal project suffix"]
            subject = value[:-(len(suffix) + 1)]
        else:
            subject = value
        pattern = r"[a-z][a-z0-9-]*(?:\([a-z0-9][a-z0-9._/-]*\))?!?: \S(?:.*\S)?"
        if not subject.isprintable() or not re.fullmatch(pattern, subject):
            return ["Expected a one-line Conventional Commit subject with a lowercase type and optional scope"]
    else:
        return ["Unknown naming target"]
    if actual is not None and actual != value:
        return ["Saved name differs from the checked value"]
    return []


def validate_name_pair(commit, pr_title, *, single_change=False, suffix=None):
    """Shared defaults only. A saved-value comparison remains a separate check."""
    issues = [f"{kind}: {issue}" for kind, value in (("commit", commit), ("pr-title", pr_title))
              for issue in validate_name(kind, value, suffix=suffix)]
    if single_change and not issues and commit != pr_title:
        issues.append("Single-change PR title differs from the commit subject")
    return issues


def check_skills(root, name):
    skills = root / "skills"
    if not skills.is_dir() or {item.name for item in skills.iterdir()} != SKILLS[name]:
        raise ValueError("Missing skills")
    for folder in skills.iterdir():
        file = contained(folder, "SKILL.md")
        content = file.read_text()
        match = re.match(r"---\nname: ([a-z0-9-]+)\ndescription: (\S[^\n]+)\n---\n", content)
        if not match or match[1] != folder.name:
            raise ValueError("Invalid skill")
        if content.count("](../../references/boundaries.md)") != 1:
            raise ValueError("Expected a single shared boundaries reference")
        for link in re.findall(r"\]\(([^)]+)\)", content):
            relative = (folder / link).resolve().relative_to(root.resolve())
            if not contained(root, relative).is_file():
                raise ValueError("Broken reference")


def validate_project(config, candidate, evidence, **options):
    return project_report(config, candidate, evidence, **options)["issues"]


def _policy_current(config, expected):
    from .config import resolve
    try:
        return (config.policy_digest() == expected
                and resolve(config.root, config.personal).policy_digest() == expected)
    except (OSError, ValueError, RecursionError):
        return False


def project_report(config, candidate, evidence, *, observations=None, deep=False,
                   require_session_limit=False, handoff=None, verify_handoff=None,
                   require_cleanup=False, run_id=None, cleanup_scope=None, cleanup_project=None,
                   verify_cleanup=None, _delivery_phase=None, **context):
    issues = []
    warnings = []
    policy = config.policy_digest()
    mode = config.get("governance.mode", "off")
    report = dict(issues=issues, warnings=warnings, mode=mode, external_policy="unverified",
                  approval_mode=config.get("governance.approval.mode"), approval="unchecked")
    phase = context.get("phase") or _delivery_phase

    def changed_policy():
        from .cleanup import unavailable
        issues.append("Project policy changed or could not be verified. Resolve settings again.")
        report.update(status="BLOCKED", cleanup=unavailable("binding_changed"))
        report.pop("handoff", None)
        return report

    if not _policy_current(config, policy):
        return changed_policy()

    from .capabilities import select
    from .doctor import observe
    for cap in config.capabilities:
        if config.get(f"tools.{cap}.mode") != "required":
            continue
        proof = observations if observations is not None else observe(deep, config=config, scope=cap)
        if select(cap, config, proof).status != "operational":
            issues.append(f"Required capability unverified: {cap}")
    strict = config.get("enforcement.validation") == "required"
    cleanup_mode = config.get("cleanup.mode", "off")
    managed = cleanup_mode != "off" or require_cleanup or run_id is not None
    if mode != "off":
        from .governance import assess
        problems = assess(config, candidate, evidence, vetoes=issues, **context)
        if mode == "required" or strict:
            issues.extend(problems)
        else:
            warnings.extend(problems)
    elif any(value is not None for key, value in context.items() if not (managed and key == "phase")):
        issues.append("Governance is disabled for this project")
    elif evidence is not None or strict:
        try:
            if not candidate or not evidence or not evidence.is_file() or evidence.stat().st_size > 65536:
                raise ValueError
            proof = json.loads(evidence.read_bytes())
            if (not isinstance(proof, dict) or type(proof.get("schema_version")) is not int
                    or proof["schema_version"] != 1
                    or proof.get("candidate") != candidate or proof.get("status") != "pass"):
                raise ValueError
        except (ValueError, OSError, RecursionError):
            issues.append("Missing, malformed, failed or mismatched candidate evidence")
    if managed and phase == "preflight":
        if require_cleanup or run_id is not None:
            issues.append("Cleanup completion requires postflight")
    elif managed:
        from .cleanup import evaluate, unavailable
        from .resources import inspect_run
        try:
            data = inspect_run(config.root, run_id)
            cleanup = evaluate(config, data, candidate=candidate, scope_id=context.get("scope_id") or cleanup_scope,
                               run_id=run_id, project=cleanup_project, verify=verify_cleanup)
            if cleanup["status"] == "PASS" and inspect_run(config.root, run_id) != data:
                cleanup = unavailable("binding_changed")
        except (ValueError, OSError, TypeError, RecursionError):
            cleanup = unavailable()
        report["cleanup"] = cleanup
        if cleanup["status"] != "PASS":
            mandatory = (strict or require_cleanup or cleanup_mode == "required" or cleanup_mode == "off"
                         or "project_veto" in cleanup["reasons"] or "binding_changed" in cleanup["reasons"])
            target = issues if mandatory else warnings
            target.append("Cleanup incomplete. Reconcile the private run with its owner. "
                          + ", ".join(cleanup["reasons"]))
    if phase or require_session_limit:
        from .session_limit import run_limit
        status = run_limit(config.root, config, "status")["status"]
        report["session_limit"] = status
        if status == "due" or (require_session_limit and status != "active"):
            issues.append("Session deadline due or freshness unverified")
    report["status"] = "BLOCKED" if issues else "ADVISORY" if warnings else "PASS"
    if require_session_limit is True and report.get("session_limit") == "due":
        from .session_limit import _format_handoff
        report["handoff"] = _format_handoff(config, candidate, context.get("scope_id"),
                                            handoff, verify_handoff)
    if not _policy_current(config, policy):
        return changed_policy()
    return report


def delivery_report(config, candidate, evidence, *, trusted_policy, phase, base, scope_id,
                    risk=None, verify=None, verify_approval=None, cleanup_scope=None, **options):
    """Check a phase against the shipping caller's protected baseline. Grants no Git authority."""
    from .config import identifier, PHASES

    context = dict(phase=phase, base=base, risk=risk, scope_id=scope_id)
    if config.get("governance.mode", "off") == "off":
        quality = dict(_delivery_phase=phase, cleanup_scope=scope_id)
    else:
        quality = dict(context, verify=verify)
    report = project_report(config, candidate, evidence, **quality, **options)

    def block(reason):
        report["issues"].append(reason)
        report.update(status="BLOCKED", approval="unverified")
        return report

    if (phase not in PHASES or not identifier(scope_id) or not isinstance(base, str) or not base
            or (cleanup_scope is not None and cleanup_scope != scope_id)
            or not isinstance(candidate, str) or not candidate or (phase == "preflight" and candidate != base)
            or not _policy_current(config, trusted_policy)):
        return block("Delivery context or trusted project policy mismatch")
    if report["issues"]:
        return report
    mode = report["approval_mode"]
    if mode == "off":
        report["approval"] = "off"
        return report
    try:
        verified = (mode in ("manual", "biometric") and callable(verify_approval) and
                    verify_approval(root=config.root, mode=mode, candidate=candidate,
                                    policy_digest=trusted_policy, **context) is True)
    except Exception:
        verified = False
    if not verified or not _policy_current(config, trusted_policy):
        return block("Required project approval unavailable or invalid")
    # Approval can take time. Recheck policy, deadlines, candidate and vetoes before returning.
    report = project_report(config, candidate, evidence, **quality, **options)
    report["approval"] = "verified"
    return report


def review_for_delivery(config, candidate, evidence, *, base, risk, scope_id, verify, invoke, **options):
    """Trusted shipping caller only. Never dispatch from validation, hooks or settings."""
    from .governance import missing_check

    preflights = set()

    def check(path):
        return project_report(config, candidate, path, base=base, phase="postflight",
                              risk=risk, scope_id=scope_id, verify=verify,
                              _review_preflights=preflights, **options)

    report = check(evidence)
    # A missing final review must be the sole blocker. A rejected review,
    # missing preflight or project veto must never trigger a replacement.
    if (report["issues"] != [missing_check("postflight", "independent_review")]
            or report["warnings"] or not callable(verify) or not callable(invoke)):
        return report
    try:
        reviewed = invoke(base=base, candidate=candidate, scope_id=scope_id, risk=risk,
                          policy_digest=config.policy_digest())
    except Exception:
        report["issues"].append("Review dispatch uncertain. Reconcile with the project before retrying.")
        return report
    if not isinstance(reviewed, Path):
        return report
    return check(reviewed)


def contained(root, relative):
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError("Unsafe relative path")
    current = root
    for part in path.parts:
        if part not in {p.name for p in current.iterdir()}:
            raise ValueError("Missing resource or case mismatch")
        current = current / part
        if current.is_symlink():
            raise ValueError("Linked resources are unsupported")
    return current


def manifest(root):
    meta = json.loads(contained(root, "plugin.json").read_text())
    if meta["name"] not in NAMES or not re.fullmatch(r"\d+\.\d+\.\d+", meta["version"]):
        raise ValueError("Invalid plugin identity")
    if not meta.get("description"):
        raise ValueError("Missing description")
    for key in ("skills", "mcpServers"):
        if key in meta:
            contained(root, meta[key])
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError("Linked resources are unsupported")
    if meta["name"] == "reinsly":
        for directory, suffix, names in (
            ("profiles", "toml", "default apple strict"),
            ("adapters", "toml", "rtk mdq context-mode mobilebuildmcp serena"),
            ("reinsly", "py", "__init__ __main__ capabilities cli config doctor explain failures "
             "governance guards hook_entry hooks install log_compare log_reads monitor profiles repository "
             "cleanup ledger resources scratch session_limit session_title size state stop validation"),
        ):
            for resource in names.split():
                target = contained(root, f"{directory}/{resource}.{suffix}")
                if not target.is_file() or not target.stat().st_size:
                    raise ValueError("Missing runtime resource")
        from .capabilities import load_adapters
        load_adapters(root)
        if not os.access(contained(root, "bin/reinsly"), os.X_OK):
            raise ValueError("Launcher is not executable")
        file = meta["extensions"]["com.openai"]["hooks"]
        hooks = json.loads(contained(root, file).read_text())["hooks"]
        if set(hooks) != {"SessionStart", "PreToolUse", "PostToolUse", "Stop"}:
            raise ValueError("Hook events")
        for entries in hooks.values():
            if len(entries) != 1 or len(entries[0]["hooks"]) != 1:
                raise ValueError("Duplicate hook")
            handler = entries[0]["hooks"][0]
            if (handler.get("type") != "command" or handler.get("timeout") != 1 or
                    handler.get("command") != 'exec python3 -ISB "$PLUGIN_ROOT/reinsly/hook_entry.py"'):
                raise ValueError("Unexpected hook target")
    elif ((root / "hooks/hooks.json").exists() or "hooks" in meta
          or "hooks" in meta.get("extensions", {}).get("com.openai", {})):
        raise ValueError("Only core owns hooks")
    else:
        for name in ("resources.py", "references/resource-lifecycle.md"):
            target = contained(root, name)
            if not target.is_file() or not target.stat().st_size:
                raise ValueError("Missing Apple lifecycle support")
    check_skills(root, meta["name"])
    return meta


def marketplace_sources(root):
    """Resolve the two declared package roots without importing marketplace code."""
    catalog = json.loads(contained(root, ".agents/plugins/marketplace.json").read_text())
    entries = catalog["plugins"]
    if catalog["name"] != "reinsly" or sorted(e["name"] for e in entries) != sorted(NAMES):
        raise ValueError("Expected one entry per plugin")
    sources = {}
    for entry in entries:
        name = entry["name"]
        source = entry["source"]
        if source != {"source": "local", "path": f"./plugins/{name}"}:
            raise ValueError("Incorrect marketplace source")
        sources[name] = contained(root, source["path"])
    return sources


def validate_package(root: Path) -> list[str]:
    try:
        if (root / "plugin.json").exists():
            manifest(root)
            return []
        versions = set()
        for name, source in marketplace_sources(root).items():
            meta = manifest(source)
            if meta["name"] != name:
                return ["Plugin name mismatch"]
            versions.add(meta["version"])
        return [] if len(versions) == 1 else ["Plugin versions differ"]
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return ["Invalid package metadata, missing resource or unsafe path"]
