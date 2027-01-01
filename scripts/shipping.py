"""Local Reinsly delivery gates. No network, reviewer dispatch or Git delivery writes."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import stat
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "plugins/reinsly"))
from reinsly.config import identifier, resolve
from reinsly.governance import read_proof, valid_review
from reinsly.repository import check_workspace, content_gaps, git, revision, working_gaps
from reinsly.state import digest
from reinsly.validation import project_report, validate_name, validate_name_pair, validate_package

LEVELS = ("low", "medium", "high", "very_high")
MAIN = "refs/remotes/origin/main"
DAY = 86400


def require(condition, message):
    if not condition:
        raise ValueError(message)


def classify(path):
    if path in ("README.md", "docs/reinsly.png") or (
            path.startswith("docs/") and path.endswith(".md") and path != "docs/shipping.md"):
        return "low"
    if path.startswith("tests/") and path != "tests/test_shipping.py":
        return "medium"
    if path.startswith("plugins/"):
        if Path(path).name in {"install.py", "governance.py", "validation.py", "repository.py",
                               "guards.py", "cleanup.py", "resources.py", "plugin.json"}:
            return "very_high"
        if "/skills/" in path or "/references/" in path:
            return "medium"
        return "high"
    return "very_high"


def policy(config):
    require(config.get("governance.mode") == "required", "Required governance missing")
    require(config.get("governance.levels") == list(LEVELS), "Unexpected risk levels")
    for level in LEVELS:
        rows = config.requirements(level)
        require("scope" in rows["preflight"] and
                {"offline", "independent_review"} <= set(rows["postflight"]),
                "Mandatory shipping checks missing")
    require({"direction", "independent_review"} <= set(config.requirements("very_high")["preflight"]),
            "Design review missing")


def address(value):
    require(re.fullmatch(r"(?:[0-9]+\+)?[a-zA-Z0-9-]+@users\.noreply\.github\.com", value),
            "Git author and committer must use approved GitHub noreply addresses")
    return digest(value.lower().split("+")[-1])


def identities(root):
    result = []
    for role in ("AUTHOR", "COMMITTER"):
        line = subprocess.check_output(["git", "var", "GIT_" + role + "_IDENT"], cwd=root, text=True)
        name, email = line.rsplit(" <", 1)
        result.append((digest(name), address(email.split(">")[0]), digest(email.split(">")[0])))
    return result


def current(record):
    stamp = record["issued"]
    require(type(stamp) is int and 0 <= time.time() - stamp < DAY, "Expired or future receipt")


def private(root):
    folder = root / ".agents/local/shipping"
    for parent in (root / ".agents", folder.parent, folder):
        require(not parent.is_symlink(), "Linked evidence directory")
        parent.mkdir(mode=0o700, exist_ok=True)
        require(parent.is_dir() and parent.stat().st_uid == os.getuid(), "Unowned evidence directory")
    require(not folder.stat().st_mode & 0o077, "Evidence directory must be owner-only")
    git(root, "check-ignore", "-q", ".agents/local/shipping/proof.json")
    require(not git(root, "ls-files", "--", ".agents/local"), "Tracked private records")
    return folder


def save(path, record):
    # Immutable per request. Never replace an old receipt or follow an existing link.
    if path.exists():
        require(digest(read_proof(path)) == digest(record), "Conflicting receipt")
        return
    with path.open("x") as stream:
        json.dump(record, stream, sort_keys=True, indent=2)


def frozen(root, base):
    check_workspace(root)
    hidden, links, tracked = working_gaps(root, base)
    require(not hidden and not links and not any(content_gaps(root, tracked)),
            "Hidden, nested or unstaged changes")
    require(not git(root, "diff", "--name-only", "-z") and
            not git(root, "ls-files", "--others", "--exclude-standard", "-z"),
            "Stage exactly the candidate first")
    tree = git(root, "write-tree").decode().strip()
    require(all(mode in (b"100644", b"100755") for mode, _ in tracked.values()),
            "Linked or unsupported file")
    return tree


def check_risk(paths, risk):
    floor = max((classify(p) for p in paths), key=LEVELS.index, default="low")
    require(LEVELS.index(risk) >= LEVELS.index(floor), f"Scope requires {floor} preflight")


def inspect_range(root, base, tree, risk):
    changed = git(root, "diff", "--no-renames", "--name-only", "-z", base, tree)
    paths = [p.decode() for p in changed.split(b"\0") if p]
    require(paths, "Empty candidate")
    check_risk(paths, risk)
    require(not any(p.startswith(".agents/local/") for p in paths), "Private material in scope")
    git(root, "diff", "--check", base, tree)
    if any(p.startswith(("plugins/", ".agents/plugins/")) for p in paths):
        require(not validate_package(root), "Package validation failed")
    return paths


def history(root, main, head, risk):
    git(root, "merge-base", "--is-ancestor", main, head)
    commits = git(root, "rev-list", main + ".." + head).decode().splitlines()
    if commits:
        require(not git(root, "rev-list", "-1", "--full-history", main + ".." + head,
                        "--", ".agents/local"), "Private material in outgoing history")
    for oid in commits:
        # Include reversals, both sides of moves and the changes against each merge parent.
        paths = git(root, "diff-tree", "--root", "-m", "-r", "--no-renames",
                    "--no-commit-id", "--name-only", "-z", oid)
        check_risk((p.decode() for p in paths.split(b"\0") if p), risk)
        author, committer, subject = git(root, "show", "-s", "--format=%ae%x00%ce%x00%s", oid
                                        ).decode().rstrip("\n").split("\0")
        address(author)
        address(committer)
        require(not validate_name("commit", subject), "Invalid commit in delivery range")
    return commits


def run_suite(root):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"],
                   cwd=root, env=env, check=True, timeout=1200)


def dispatch(root, request):
    """Use the existing isolated reviewer and require its successful exit."""
    args = [str(Path.home() / ".codex/bin/reinsly-review"), digest(request),
            "--evidence", json.dumps(request["observations"]), "--dispatch"]
    if request["phase"] == "preflight":
        args.extend(["--design", request["scope"] + "-proposal.md"])
    subprocess.run(args, cwd=root, check=True, timeout=660)


def proposal_digest(folder, scope):
    path = folder / (scope + "-proposal.md")
    require(path.is_file() and not path.is_symlink(), "Missing design proposal")
    return digest(path.read_text())


def review(folder, request):
    if "independent_review" not in request["checks"]:
        return {}
    token = digest(request)
    kind = "design" if request["phase"] == "preflight" else "postflight"
    if "proposal" in request:
        require(request["proposal"] == proposal_digest(folder, request["scope"]), "Design changed")
    suffix = "-" + token if "observations" in request else ""
    path = folder / (request["scope"] + "-" + kind + suffix + ".md")
    require(path.is_file(), f"Awaiting independent review for {token}")
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
            and info.st_nlink == 1 and info.st_size <= 65536, "Unsafe review file")
    report = path.read_text()
    labels = [line.split() for line in report.splitlines() if line.startswith("Reinsly-Review:")]
    verdict = report.partition("\n")[0]
    passed = verdict == "PASS 0" or (kind == "design" and "observations" not in request
                                     and verdict == "PASS — 0 P0/P1 findings.")
    require(len(labels) == 1 and len(labels[0]) == 5
            and labels[0][1] == token and passed
            and not re.search(r"\b(BLOCKED|FAIL|FAILED)\b", report)
            and request.get("tree", request["base"]) in report, "Independent review mismatch")
    _, _, author, reviewer, provenance = labels[0]
    result = dict(author=author, reviewer=reviewer, provenance=provenance,
                  eligible=True, fresh=True, isolated=True, outstanding=0)
    require(valid_review(result), "Invalid review roles")
    return dict(review=result, report=digest(report))


def evidence(folder, request, earliest=0, *, run=False):
    token = digest(request)
    path = folder / (token + ".quality.json")
    if run:
        required = set(request["checks"]) - {"offline", "independent_review"}
        notes = request["observations"]
        require(set(notes) == required and all(v.strip() for v in notes.values()),
                "Provide evidence for each required check: " + ", ".join(sorted(required)))
        save(folder / (token + ".request.json"), request)
        if "independent_review" in request["checks"]:
            dispatch(folder.parents[2], request)
    verified = review(folder, request)
    if run and not path.exists():
        save(path, dict(request=token, issued=int(time.time()), passed=request["checks"], **verified))
    record = read_proof(path)
    current(record)
    require(record["issued"] >= earliest and record == dict(
        request=token, issued=record["issued"], passed=request["checks"], **verified),
        "Quality evidence changed or predates prerequisite checks")
    return record


def destination(root):
    urls = git(root, "remote", "get-url", "--push", "--all", "origin").decode().splitlines()
    require(len(urls) == 1 and urls[0], "Expected one origin push destination")
    return digest(urls[0])


def branch_record(folder, common, phase, base, tree=None):
    return folder / (digest(dict(common, phase=phase, base=base, tree=tree)) + ".stage.json")


def build_record(config, pre, request, receipt, candidate):
    stage = request["phase"]
    checks = []
    for name in receipt["passed"]:
        item = dict(id=name, source="project", outcome="pass", subject=candidate)
        if name == "independent_review":
            item["review"] = receipt["review"]
        checks.append(item)
    record = dict(schema_version=2, phase=stage, risk=request["risk"], scope_id=request["scope"],
                  reason_code="shipping", base=request["base"], candidate=candidate, checks=checks,
                  policy_digest=config.policy_digest(), status="pass")
    if pre is not None:
        record["preflight"] = pre
    return record


def envelope(config, folder, pre, request, receipt, candidate):
    stage = request["phase"]
    record = build_record(config, pre, request, receipt, candidate)
    proof = folder / (digest(record) + ".proof.json")
    save(proof, record)
    # Both envelopes were reconstructed from independently verified records.
    trusted = {stage: record}
    if pre is not None:
        trusted["preflight"] = pre

    def verify(phase, scope, subject, check, fingerprint):
        expected = trusted[phase]
        return (scope == expected["scope_id"] and subject == expected["candidate"]
                and fingerprint == digest(expected) and
                (check in {"delta", "timing"} or any(c["id"] == check for c in expected["checks"])))

    result = project_report(config, candidate, proof, phase=stage, base=request["base"],
                            scope_id=request["scope"], risk=request["risk"], verify=verify)
    require(result["status"] == "PASS" and not result["warnings"], "Project validation blocked")
    return record


def commit_details(root, oid, parent, tree):
    raw = git(root, "show", "-s", "--format=%P%x00%T%x00%an%x00%ae%x00%cn%x00%ce%x00%B", oid)
    parents, actual_tree, author, ae, committer, ce, message = raw.decode().rstrip("\n").split("\0")
    require(parents == parent and actual_tree == tree, "Unexpected commit parent or tree")
    return message, [[digest(author), address(ae), digest(ae)], [digest(committer), address(ce), digest(ce)]]


def context(root):
    config = resolve(root)
    policy(config)
    check_workspace(root)
    branch = git(root, "symbolic-ref", "--short", "HEAD").decode().removesuffix("\n")
    require(branch != "main" and not validate_name("branch", branch), "Use a named delivery branch")
    return config, dict(branch=branch, main=revision(root, MAIN), policy=config.policy_digest())


def check_final(root, folder, common, base, tree, message=None, people=None):
    post = read_proof(branch_record(folder, common, "postflight", base, tree))
    require(post["destination"] == destination(root), "Push destination changed")
    start = read_proof(branch_record(folder, common, "preflight", base))
    before = evidence(folder, start)
    require(post["preflight"] == digest(before), "Preflight evidence changed")
    snapshot = {k: post[k] for k in (*common, "base", "tree", "scope", "risk", "preflight")}
    require(snapshot == dict(common, base=base, tree=tree, scope=start["scope"],
                             risk=start["risk"], preflight=digest(before)), "Reviewed snapshot changed")
    tests = read_proof(folder / (digest(snapshot) + ".tests.json"))
    require(tests["snapshot"] == snapshot and digest(tests) == post["tests"], "Test evidence changed")
    evidence(folder, post, tests["issued"])
    require(message is None or (message == post["message"] and people == post["identities"]),
            "Commit metadata changed")
    return post


def pending_update(root, lines):
    """Check the actual commit in the branch transaction."""
    updates = [line.split(" ", 2) for line in lines if line.rpartition(" ")[2].startswith("refs/heads/")]
    if not updates:
        return
    target = git(root, "rev-parse", "--symbolic-full-name", "HEAD").decode().removesuffix("\n")
    for old, new, ref in updates:
        if old == new and old.strip("0"):
            continue
        if ref != target:
            # Only create or retire branches whose tip is already on upstream main.
            if new.strip("0"):
                existing = git(root, "for-each-ref", "--format=%(refname)", ref).split(b"\n")
                require(not old.strip("0") and ref.encode() not in existing, "Update the checked-out branch only")
                tip = new
            else:
                tip = revision(root, ref)
                require(not old.strip("0") or old == tip, "Branch tip changed")
            git(root, "merge-base", "--is-ancestor", tip, MAIN)
            continue
        require(old.strip("0") and new.strip("0"), "Expected explicit branch parent and successor")
        if ref == "refs/heads/main" and new == revision(root, MAIN):
            git(root, "merge-base", "--is-ancestor", old, new)
            continue
        require(len(updates) == 1, "Expected one reviewed branch update")
        verify_update(root, old, new)


def verify_update(root, old, new):
    _, common = context(root)
    tree = git(root, "rev-parse", "--verify", new + "^{tree}").decode().strip()
    message, people = commit_details(root, new, old, tree)
    check_final(root, private(root), common, old, tree, message, people)


def delivery(root, args):
    # A delivery check must see one consistent stage through verification.
    writing = args.action in {"preflight", "test", "postflight"}
    directory = os.open(private(root), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX if writing else fcntl.LOCK_SH)
        if args.action == "reference-transaction":
            return pending_update(root, protocol_lines())
        return check_delivery(root, args)
    finally:
        os.close(directory)


def check_delivery(root, args):
    if os.environ.get("GIT_INDEX_FILE"):
        normal = root / git(root, "rev-parse", "--git-path", "index").decode().strip()
        require((root / os.environ["GIT_INDEX_FILE"]).resolve() == normal.resolve(),
                "Partial commits and alternate indexes are unsupported")
    config, common = context(root)
    branch, main = common["branch"], common["main"]
    head = revision(root, "HEAD")
    folder = private(root)
    start_path = branch_record(folder, common, "preflight", head)
    if args.action == "preflight":
        previous = read_proof(start_path) if start_path.exists() else None
        start_path.unlink(missing_ok=True)
    tree = frozen(root, head)
    if args.action == "preflight":
        history(root, main, head, args.risk)
        require(identifier(args.scope), "Invalid scope ID")
        require(tree == git(root, "rev-parse", "HEAD^{tree}").decode().strip(), "Start before edits")
        request = dict(common, phase="preflight", base=head, scope=args.scope, risk=args.risk,
                       destination=destination(root),
                       checks=config.requirements(args.risk)["preflight"], observations=dict(args.check))
        if "independent_review" in request["checks"]:
            request["proposal"] = proposal_digest(folder, args.scope)
        if previous == request:
            evidence(folder, request)
            save(start_path, request)
            return
        receipt = evidence(folder, request, run=True)
        envelope(config, folder, None, request, receipt, head)
        save(start_path, request)
        return

    if args.action in {"push", "pre-push"}:
        base = revision(root, head + "^")
        message, people = commit_details(root, head, base, tree)
        post = check_final(root, folder, common, base, tree, message, people)
        history(root, main, head, post["risk"])
        if args.action == "pre-push":
            url = git(root, "remote", "get-url", "--push", "origin").decode().strip()
            require(args.remote == "origin" and args.url == url, "Unexpected remote")
            old = validate_refs(root, protocol_lines(), "refs/heads/" + branch, head)
        else:
            old = git(root, "for-each-ref", "--format=%(objectname)",
                      "refs/remotes/origin/" + branch).decode().strip()
        exclusions = [main]
        if old and old.strip("0"):
            git(root, "merge-base", "--is-ancestor", old, head)
            exclusions.append(old)
        outgoing = git(root, "rev-list", head, "--not", *exclusions).decode().splitlines()
        for commit in outgoing:
            if commit == head:
                continue
            parent = revision(root, commit + "^")
            prior_tree = git(root, "rev-parse", commit + "^{tree}").decode().strip()
            subject, identities_at_commit = commit_details(root, commit, parent, prior_tree)
            check_final(root, folder, common, parent, prior_tree, subject, identities_at_commit)
        return

    pre = read_proof(start_path)
    risk, scope = pre["risk"], pre["scope"]
    target = destination(root)
    if "observations" in pre:
        require(pre["destination"] == target, "Push destination changed")
    else:
        # The original migration preflight predates destination capture.
        require(target in {digest(prefix + "eriezelagera/reinsly.git") for prefix in
                           ("https://github.com/", "git@github.com:")}, "Unexpected migration origin")
    require({k: v for k, v in pre.items() if k not in ("observations", "proposal", "destination")} ==
            dict(common, phase="preflight", base=head, scope=scope, risk=risk,
                 checks=config.requirements(risk)["preflight"]), "Preflight context changed")
    before = evidence(folder, pre)
    outgoing = history(root, main, head, risk)
    inspect_range(root, main, tree, risk)
    if main != head:
        inspect_range(root, head, tree, risk)
    snapshot = dict(common, base=head, tree=tree, scope=scope, risk=risk, preflight=digest(before))
    test_path = folder / (digest(snapshot) + ".tests.json")
    if args.action == "test" and not test_path.exists():
        run_suite(root)
        require(tree == frozen(root, head) and revision(root, "HEAD") == head and context(root)[1] == common,
                "Changed during tests")
        save(test_path, dict(issued=int(time.time()), snapshot=snapshot))
    tests = read_proof(test_path)
    require(tests["snapshot"] == snapshot and tests["issued"] >= before["issued"], "Stale tests")
    if args.action == "test":
        return

    if args.action == "commit-msg":
        post = check_final(root, folder, common, head, tree)
        require(args.file.read_text().rstrip("\n") == post["message"]
                and [list(row) for row in identities(root)] == post["identities"], "Commit metadata changed")
        return

    message, title = args.message, args.title or args.message
    stage_path = branch_record(folder, common, "postflight", head, tree)
    previous = read_proof(stage_path) if stage_path.exists() else None
    stage_path.unlink(missing_ok=True)
    require(not validate_name_pair(message, title, single_change=not outgoing),
            "Invalid subject or PR title")
    post = dict(snapshot, phase="postflight", checks=config.requirements(risk)["postflight"],
                message=message, title=title, identities=identities(root), tests=digest(tests),
                destination=target, observations=dict(args.check))
    if previous and digest(previous) == digest(post):
        evidence(folder, post, tests["issued"])
        save(stage_path, post)
        return
    receipt = evidence(folder, post, tests["issued"], run=True)
    prior = build_record(config, None, pre, before, head)
    candidate = head + "+" + digest(snapshot)
    envelope(config, folder, prior, post, receipt, candidate)
    require(frozen(root, head) == tree and revision(root, "HEAD") == head and context(root)[1] == common,
            "Candidate drift")
    save(stage_path, post)


def protocol_lines():
    return [line.removesuffix(b"\n").decode() for line in sys.stdin.buffer]


def validate_refs(root, lines, target, head):
    require(len(lines) == 1, "Push one reviewed branch only")
    source, oid, dest, old = lines[0].split(" ")
    require(source in (target, "HEAD") and oid == head and dest == target, "Wrong source or destination")
    if old != "0" * len(head):
        require(revision(root, old) == old, "Unknown remote commit")
        git(root, "merge-base", "--is-ancestor", old, head)
    return old


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    start = sub.add_parser("preflight")
    start.add_argument("scope")
    start.add_argument("risk", choices=LEVELS)
    sub.add_parser("test")
    final = sub.add_parser("postflight")
    final.add_argument("message")
    final.add_argument("--title")
    for command in (start, final):
        command.add_argument("--check", nargs=2, action="append", default=[], metavar=("ID", "RESULT"))
    sub.add_parser("commit-msg").add_argument("file", type=Path)
    sub.add_parser("reference-transaction")
    sub.add_parser("push")
    hook = sub.add_parser("pre-push")
    hook.add_argument("remote")
    hook.add_argument("url")
    args = parser.parse_args()
    require(Path.cwd().resolve() == ROOT, "Run from the repository root")
    delivery(ROOT, args)
    if args.action != "reference-transaction":
        print("Passed", args.action)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, TypeError, KeyError, AttributeError, RecursionError,
            subprocess.SubprocessError) as error:
        reason = str(error) if type(error) is ValueError else "Missing or invalid shipping evidence"
        sys.exit("Blocked: " + reason)
