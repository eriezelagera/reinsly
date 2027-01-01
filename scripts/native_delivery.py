"""Resume only the exact local commit and optional branch push authorized by a protected verifier."""
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import shipping as gate
from shipping import approvals, git, require, revision


def remote(root, target):
    rows = subprocess.check_output(["git", "ls-remote", "--refs", "origin", target],
                                   cwd=root, timeout=30, text=True).splitlines()
    if not rows:
        return "0" * 64
    require(len(rows) == 1 and rows[0].split()[1:] == [target], "Ambiguous remote")
    return rows[0].split()[0]


def execute(root, token, *args, date=None):
    env = dict(os.environ, REINSLY_DELIVERY_REQUEST=token)
    if date:
        env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    subprocess.run(["git", "-c", "core.hooksPath=.githooks", *args],
                   cwd=root, env=env, check=True, timeout=120)


def resume(root, token):
    route = approvals.route(root)
    require(route != "operator", "No protected verifier")
    if route == "automatic":
        # The broker operates on a private repository. This checkout can only observe.
        import re
        require(re.fullmatch("[a-f0-9]{64}", token), "Invalid request")
        folder = gate.private(root)
        request = gate.read_proof(folder / (token + ".request.json"))
        require(gate.digest(request) == token and request["phase"] == "postflight",
                "Unexpected postflight request")
        approvals.permission(request, "commit")
        receipt = approvals.verify(root, folder, request)
        gate.current(receipt)
        result = approvals.automated.lookup(root, approvals.ORIGIN, "status", request)
        print("Verified protected delivery", result["committed"])
        return
    require(not any(k.startswith("GIT_") for k in os.environ), "Use a clean Git environment")
    for hook in ("commit-msg", "reference-transaction", "pre-push"):
        path = root / ".githooks" / hook
        require(not path.is_symlink() and os.access(path, os.X_OK), "Missing delivery hook")
    # Never displace an unrelated hook owner.
    active = Path(git_path(root))
    if active.resolve() != (root / ".githooks").resolve():
        require(not active.exists() or not any(os.access(p, os.X_OK) and not p.name.endswith(".sample")
                                                for p in active.iterdir()), "Reconcile existing hooks")
    post = gate.pinned(root, gate.private(root), "postflight")
    require(gate.digest(post) == token, "Unexpected postflight request")
    choice = post["delivery"]
    approvals.permission(post, "commit")
    target = "refs/heads/" + post["branch"]
    head = revision(root, "HEAD")
    if head == post["base"]:
        # Recompute evidence before delivery. Hooks recheck it during the transaction.
        gate.delivery(root, SimpleNamespace(action="postflight", message=post["message"],
                                            title=post["title"], through=choice["through"],
                                            expected_old=choice.get("old"), expected_request=token))
        execute(root, token, "commit", "-m", post["message"], date=choice["timestamp"] + " +0000")
    require(revision(root, "HEAD") == choice["head"] and
            gate.frozen(root, choice["head"]) == post["tree"], "Reconcile local commit")
    print("Verified commit", choice["head"])
    if choice["through"] == "commit":
        return
    gate.delivery(root, SimpleNamespace(action="push", expected_request=token))
    prior = remote(root, target)
    if prior != choice["head"]:
        approvals.permission(post, "push", choice["head"], prior)
        # Ordinary, single-ref push. Git's receive-pack compares the advertised old
        # value atomically. The pre-push hook requires that same signed old value.
        execute(root, token, "-c", "push.followTags=false", "push", "--no-recurse-submodules",
                "origin", target + ":" + target)
        require(remote(root, target) == choice["head"], "Remote outcome unknown")
    print("Verified remote", target, choice["head"])


def git_path(root):
    result = subprocess.check_output(["git", "rev-parse", "--path-format=absolute",
                                      "--git-path", "hooks"], cwd=root, text=True)
    return result.rstrip("\n")


if __name__ == "__main__":
    try:
        require(Path.cwd().resolve() == ROOT and len(sys.argv) == 2,
                "Run from repository root with one reviewed postflight request ID")
        resume(ROOT, sys.argv[1])
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        sys.exit("Delivery stopped. Reconcile existing state before continuing. " + type(error).__name__)
