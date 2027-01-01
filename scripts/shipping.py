"""Local Reinsly delivery gates. No network, reviewer dispatch or Git delivery writes."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "plugins/reinsly"))
import approvals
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


def key(root, name):
    return git(root, "config", "--local", "--no-includes", "--get-all", "reinsly." + name).decode().strip()


def approved(root, phase, record):
    expected = digest(record)
    if phase == "commit":
        # Shared Git config must identify the protected ref before reading worktree-local records.
        expected = record["target"] + ":" + expected
    try:
        if key(root, phase) == expected:
            return
    except ValueError:
        pass
    raise ValueError(f"Owner verification missing for reinsly.{phase} {expected}")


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


def receive(root, folder, request, confirm=False):
    """Obtain fresh confirmation of the original record from the selected authority."""
    token = digest(request)
    path = folder / (token + ".json")
    save(folder / (token + ".request.json"), request)
    if approvals.route(root) != "operator":
        receipt = approvals.verify(root, folder, request, "confirm" if confirm else "verify")
        current(receipt)
        if request["phase"] == "preflight" or approvals.route(root) == "native-required":
            save(approvals.index(folder, request["branch"], request["phase"]), request)
        return receipt
    require(not confirm, "Native confirmation requires protected enrollment")
    require(path.is_file(), f"Awaiting {request['phase']} receipt {path.name}")
    receipt = read_proof(path)
    current(receipt)
    fields = {"request", "issued", "passed"}
    require(receipt["request"] == token and receipt["passed"] == request["checks"],
            "Wrong receipt or incomplete checks")
    if "independent_review" in request["checks"]:
        fields.add("review")
        require(valid_review(receipt["review"]), "Missing independent sign-off")
    require(set(receipt) == fields, "Unexpected receipt fields")
    approved(root, request["phase"], receipt)
    return receipt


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


def pinned(root, folder, phase):
    if approvals.route(root) != "operator":
        branch = git(root, "symbolic-ref", "--short", "HEAD").decode().strip()
        request = approvals.lookup(folder, branch, phase)
        receipt = receive(root, folder, request)
        if phase == "preflight":
            return read_proof(folder / (digest(receipt) + ".verified.json"))
        original = read_proof(folder / (digest(receipt) + ".verified.json"))
        require(digest(original) == digest(request), "Protected postflight changed")
        return request
    pointer = key(root, phase)
    require(re.fullmatch("[0-9a-f]{64}", pointer), "Invalid owner pin")
    return read_proof(folder / (pointer + ".verified.json"))


def commit_details(root, oid, parent, tree):
    raw = git(root, "show", "-s", "--format=%P%x00%T%x00%an%x00%ae%x00%cn%x00%ce%x00%B", oid)
    parents, actual_tree, author, ae, committer, ce, message = raw.decode().rstrip("\n").split("\0")
    require(parents == parent and actual_tree == tree, "Unexpected commit parent or tree")
    return message, [[digest(author), address(ae), digest(ae)], [digest(committer), address(ce), digest(ce)]]


def pending_update(root, lines):
    """Inspect the actual commit while Git still holds the branch lock."""
    updates = [line.split(" ", 2) for line in lines if line.rpartition(" ")[2].startswith("refs/heads/")]
    if not updates:
        return
    route = approvals.route(root)
    managed = route != "operator"
    if managed:
        # Git creates a new branch before switching HEAD. Only permit a fresh
        # named ref at the exact upstream baseline, never a new commit here.
        if len(updates) == 1:
            old, new, ref = updates[0]
            if old == "0" * len(new):
                require(not validate_name("branch", ref[11:]) and new == revision(root, MAIN)
                        and approvals.absent(root, ref),
                        "Create a named branch at origin/main")
                return
        require(route != "automatic", "Only the protected broker may update delivery refs")
        target = git(root, "symbolic-ref", "HEAD").decode().strip()
        require(len(updates) == 1 and updates[0][2] == target, "Unexpected protected branch update")
    elif b"reinsly.commit" not in git(
            root, "config", "--local", "--no-includes", "--name-only", "--list", "-z").split(b"\0"):
        return
    else:
        target, _, pin = key(root, "commit").partition(":")
        require(target.startswith("refs/heads/") and not validate_name("branch", target[11:])
                and re.fullmatch("[0-9a-f]{64}", pin), "Invalid branch-scoped commit pin")
    if all(ref != target for _, _, ref in updates):
        return
    folder = private(root)
    post = pinned(root, folder, "postflight")
    if managed:
        require(digest(post) == os.environ.get("REINSLY_DELIVERY_REQUEST"), "Delivery request changed")
    receipt = receive(root, folder, post)
    require(target == "refs/heads/" + post["branch"], "Wrong approved branch")
    start = pinned(root, folder, "preflight")
    before = receive(root, folder, start["request"])
    require(digest(before) == post["preflight"], "Preflight approval changed")
    require(revision(root, MAIN) == post["main"] and resolve(root).policy_digest() == post["policy"],
            "Preflight context changed")
    for old, new, ref in updates:
        if ref != target:
            continue
        require(old == post["base"] and revision(root, new) == new, "Unexpected branch update")
        snapshot = {k: post[k] for k in ("branch", "main", "policy", "base", "tree",
                                        "scope", "risk", "preflight")}
        if managed:
            approvals.permission(post, "commit", new)
        else:
            approved(root, "commit", dict(target=target, candidate=old + "+" + digest(snapshot),
                                          postflight=digest(receipt)))
        actual, people = commit_details(root, new, old, post["tree"])
        require(actual == post["message"] and people == post["identities"], "Commit metadata changed")
        if managed:
            require(digest(approvals.verify(root, folder, post, "consume-commit")) == digest(receipt),
                    "Verification changed during commit")


def delivery(root, args):
    route = approvals.route(root)
    managed = route != "operator"
    require(route != "automatic" or args.action in {"preflight", "test", "postflight"},
            "Only the protected broker may deliver")
    confirm = getattr(args, "confirm", False)
    require(managed or not (confirm or getattr(args, "through", None) or getattr(args, "expected_old", None)),
            "Delivery options require a protected verifier")
    if os.environ.get("GIT_INDEX_FILE"):
        normal = root / git(root, "rev-parse", "--git-path", "index").decode().strip()
        require((root / os.environ["GIT_INDEX_FILE"]).resolve() == normal.resolve(),
                "Partial commits and alternate indexes are unsupported")
    config = resolve(root)
    setting = config.history["governance.approval.mode"][-1]
    selection = setting["value"] if setting["source"] == "project" else None
    require(selection == approvals.baseline_mode(root), "Approval policy differs from baseline")
    policy(config)
    check_workspace(root)
    branch = git(root, "symbolic-ref", "--short", "HEAD").decode().removesuffix("\n")
    require(not validate_name("branch", branch), "Use a named delivery branch")
    main, head = revision(root, MAIN), revision(root, "HEAD")
    folder = private(root)
    tree = frozen(root, head)
    common = dict(branch=branch, main=main, policy=config.policy_digest())
    if args.action == "preflight":
        history(root, main, head, args.risk)
        require(identifier(args.scope), "Invalid scope ID")
        require(tree == git(root, "rev-parse", "HEAD^{tree}").decode().strip(), "Start before edits")
        request = dict(common, phase="preflight", base=head, scope=args.scope, risk=args.risk,
                       checks=config.requirements(args.risk)["preflight"])
        receipt = receive(root, folder, request, confirm)
        proof = envelope(config, folder, None, request, receipt, head)
        save(folder / (digest(receipt) + ".verified.json"), dict(request=request, proof=proof))
        return

    start = pinned(root, folder, "preflight")
    pre = start["request"]
    base, risk = pre["base"], pre["risk"]
    outgoing = history(root, main, head, risk)
    require(pre == dict(common, phase="preflight", base=base, scope=pre["scope"], risk=risk,
                        checks=config.requirements(risk)["preflight"]), "Preflight context changed")
    before = receive(root, folder, pre)
    if not managed:
        require(digest(before) == key(root, "preflight"), "Preflight pin changed")
    require(digest(start["proof"]) == digest(build_record(config, None, pre, before, base)),
            "Original preflight changed")
    pushing = args.action in {"push", "pre-push"}
    if pushing:
        actual, people = commit_details(root, head, base, tree)
    else:
        require(base == head, "Preflight belongs to another parent")
    inspect_range(root, main, tree, risk)
    if main != base:
        inspect_range(root, base, tree, risk)
    snapshot = dict(common, base=base, tree=tree, scope=pre["scope"], risk=risk,
                    preflight=digest(before))
    test_path = folder / (digest(snapshot) + ".tests.json")
    if route == "automatic":
        tests = approvals.automated.lookup(root, approvals.ORIGIN, "tests", snapshot)
        current(tests)
        test_path = folder / (digest(tests) + ".tests.json")
        if test_path.exists():
            require(digest(read_proof(test_path)) == digest(tests), "Conflicting protected test evidence")
        save(test_path, tests)
    elif args.action == "test" and not test_path.exists():
        run_suite(root)
        require(tree == frozen(root, base) and revision(root, "HEAD") == base, "Changed during tests")
        save(test_path, dict(issued=int(time.time()), snapshot=snapshot))
    tests = read_proof(test_path)
    require(tests["snapshot"] == snapshot and tests["issued"] >= before["issued"], "Stale tests")
    if args.action == "test":
        return

    if args.action == "postflight":
        message, title = args.message, args.title or args.message
    else:
        checked = pinned(root, folder, "postflight")
        message, title = checked["message"], checked["title"]
    require(not validate_name_pair(message, title, single_change=len(outgoing) == int(pushing)),
            "Invalid subject or PR title")
    if pushing:
        require(actual == message, "Commit message changed")
    else:
        people = identities(root)
    post = dict(snapshot, phase="postflight", checks=config.requirements(risk)["postflight"],
                message=message, title=title, identities=people, tests=digest(tests))
    if managed:
        if args.action == "postflight":
            post["delivery"] = approvals.plan(root, post, args.through or "postflight",
                                              tests["issued"], args.expected_old)
        else:
            post["delivery"] = checked["delivery"]
        # This correlation ID never grants permission. Require the same verified
        # request across resumption, both Git commands and all three hooks.
        expected = getattr(args, "expected_request", None)
        if args.action in {"commit-msg", "pre-push"}:
            expected = os.environ.get("REINSLY_DELIVERY_REQUEST")
            require(expected is not None, "Use the native delivery runner")
        if expected is not None:
            require(digest(post) == expected, "Delivery request changed")
    receipt = receive(root, folder, post, confirm)
    require(receipt["issued"] >= tests["issued"], "Review predates tests")
    candidate = base + "+" + digest(snapshot)
    target = "refs/heads/" + branch
    consent = dict(target=target, candidate=candidate, postflight=digest(receipt))
    if pushing:
        if managed:
            approvals.permission(post, "push", head)
        else:
            approved(root, "commit", consent)
        require(digest(checked) == digest(post), "Final approval changed")
        url = git(root, "remote", "get-url", "--push", "origin").decode().removesuffix("\n")
        if args.action == "pre-push":
            require(args.remote == "origin" and args.url == url, "Unexpected remote")
            lines = protocol_lines()
            validate_refs(root, lines, target, head)
            if managed:
                approvals.permission(post, "push", head, lines[0].split(" ")[3])
                require(digest(approvals.verify(root, folder, post, "consume-push")) == digest(receipt),
                        "Verification changed during push")
        if managed:
            return
        approved(root, "push", dict(head=head, target=target, destination=digest(url),
                                    postflight=digest(receipt)))
        return

    envelope(config, folder, start["proof"], post, receipt, candidate)
    require(frozen(root, base) == tree, "Candidate drift")
    if args.action == "commit-msg":
        require(args.file.read_text().rstrip("\n") == message, "Commit message changed")
    if managed:
        if args.action == "commit-msg":
            approvals.permission(post, "commit")
    else:
        approved(root, "commit", consent)
    save(folder / (digest(receipt) + ".verified.json"), post)


def protocol_lines():
    return [line.removesuffix(b"\n").decode() for line in sys.stdin.buffer]


def validate_refs(root, lines, target, head):
    require(len(lines) == 1, "Push one reviewed branch only")
    source, oid, dest, old = lines[0].split(" ")
    require(source in (target, "HEAD") and oid == head and dest == target, "Wrong source or destination")
    if old != "0" * len(head):
        require(revision(root, old) == old, "Unknown remote commit")
        git(root, "merge-base", "--is-ancestor", old, head)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("approval-mode")
    start = sub.add_parser("preflight")
    start.add_argument("scope")
    start.add_argument("risk", choices=LEVELS)
    start.add_argument("--confirm", action="store_true")
    sub.add_parser("test")
    final = sub.add_parser("postflight")
    final.add_argument("message")
    final.add_argument("--title")
    final.add_argument("--confirm", action="store_true")
    final.add_argument("--through", choices=("postflight", "commit", "push"))
    final.add_argument("--expected-old")
    sub.add_parser("commit-msg").add_argument("file", type=Path)
    sub.add_parser("reference-transaction")
    sub.add_parser("push")
    hook = sub.add_parser("pre-push")
    hook.add_argument("remote")
    hook.add_argument("url")
    args = parser.parse_args()
    require(Path.cwd().resolve() == ROOT, "Run from the repository root")
    if args.action == "approval-mode":
        print(approvals.route(ROOT))
        return
    if args.action == "reference-transaction":
        return pending_update(ROOT, protocol_lines())
    delivery(ROOT, args)
    print("Passed", args.action)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, TypeError, KeyError, AttributeError, RecursionError,
            subprocess.SubprocessError) as error:
        reason = str(error) if type(error) is ValueError else "Missing or invalid shipping evidence"
        sys.exit("Blocked: " + reason)
