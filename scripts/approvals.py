"""Transport for the optional macOS operator. Local files are untrusted indexes only."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

from reinsly.governance import read_proof, valid_review
from reinsly.repository import git
from reinsly.state import digest

INSTALL = Path("/Library/ReinslyApproval")
ORIGIN = "https://github.com/eriezelagera/reinsly.git"
ACTIONS = ("preflight", "postflight", "commit", "push")


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def protected(path, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    check(kind(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022
          and not os.access(path, os.W_OK), "Unprotected approval installation")


def absent(root, ref):
    # During a prepared transaction the ref is locked. A zero old object
    # alone can also mean that the caller supplied no old-value condition.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_OPTIONAL_LOCKS="0")
    result = subprocess.run(["git", "show-ref", "--exists", ref], cwd=root, env=env,
                            timeout=15, capture_output=True)
    return result.returncode == 2


def enrolled(root):
    if sys.platform != "darwin":
        return False
    # Enrollment belongs to the canonical checkout, independent of user settings,
    # local Git configuration, branch, remote and all files inside that checkout.
    profile = INSTALL / hashlib.sha256(os.fsencode(root.resolve())).hexdigest()
    try:
        INSTALL.lstat()
    except FileNotFoundError:
        return False
    protected(INSTALL.parent, True)
    protected(INSTALL, True)
    try:
        profile.lstat()
    except FileNotFoundError:
        return False
    protected(profile)
    return True


def invoke(root, operation, fields):
    binary = INSTALL / "ReinslyApproval"
    protected(binary)
    path = INSTALL / hashlib.sha256(os.fsencode(root.resolve())).hexdigest()
    protected(path)
    profile = read_proof(path)
    check(profile["checkout"] == str(root.resolve()) and profile["uid"] == str(os.getuid())
          and profile["binary"] == hashlib.sha256(binary.read_bytes()).hexdigest(),
          "Wrong enrolled checkout, account or companion")
    result = subprocess.run([str(binary), operation], cwd="/", env={"PATH": "/usr/bin:/bin"},
                            input=json.dumps(fields).encode(), stdout=subprocess.PIPE,
                            timeout=180, check=True)
    check(re.fullmatch(rb"[0-9]{1,12} [0-9a-f]{64}\n", result.stdout), "Invalid companion result")
    issued, decision = result.stdout.decode().split()
    return int(issued), decision


def review(folder, request):
    check(re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", request["scope"]), "Invalid review scope")
    if "independent_review" not in request["checks"]:
        return {}, {}
    phase = "design" if request["phase"] == "preflight" else "postflight"
    path = folder / (request["scope"] + "-" + phase + ".md")
    check(path.exists(), f"Awaiting independent review for {digest(request)}")
    info = path.lstat()
    check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 65536,
          "Invalid review file")
    raw = path.read_bytes()
    text = raw.decode()
    lines = [line.split() for line in text.splitlines() if line.startswith("Reinsly-Review:")]
    check(len(lines) == 1 and len(lines[0]) == 5 and lines[0][:2] == ["Reinsly-Review:", digest(request)]
          and re.search(r"\bPASS\b", text) and request.get("tree", request["base"]) in text,
          "Missing matching independent review")
    _, _, author, reviewer, provenance = lines[0]
    labels = dict(author=author, reviewer=reviewer, provenance=provenance)
    attestation = dict(**labels, eligible=True, isolated=True, fresh=True, outstanding=0)
    check(valid_review(attestation), "Invalid role separation")
    return dict(**labels, report=hashlib.sha256(raw).hexdigest()), dict(review=attestation)


def prospective(root, post, timestamp):
    """Predict the ordinary unsigned, single-parent Git commit. Never write an object."""
    date = f"{timestamp} +0000"
    env = dict(os.environ, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    def identity(role):
        return subprocess.check_output(["git", "var", "GIT_" + role + "_IDENT"],
                                       cwd=root, env=env).decode().rstrip("\n")
    raw = (f"tree {post['tree']}\nparent {post['base']}\nauthor {identity('AUTHOR')}\n"
           f"committer {identity('COMMITTER')}\n\n{post['message']}\n")
    check(git(root, "rev-parse", "--show-object-format").strip() == b"sha256",
          "Native approval requires SHA-256 Git")
    data = raw.encode()
    return hashlib.sha256(b"commit " + str(len(data)).encode() + b"\0" + data).hexdigest()


def plan(root, post, through, timestamp, old):
    check(through in ACTIONS[1:], "Unsupported delivery permission")
    result = dict(through=through)
    if through in ("commit", "push"):
        result.update(head=prospective(root, post, timestamp), timestamp=str(timestamp))
    if through == "push":
        check(old in ("0" * 64, post["base"]), "Expected absence or exact parent required")
        result["old"] = old
    else:
        check(old is None, "Unexpected remote permission")
    return result


def index(folder, branch, phase):
    return folder / (digest("native-v1", branch, phase) + ".index.json")


def lookup(folder, branch, phase):
    request = read_proof(index(folder, branch, phase))
    check(request["phase"] == phase and request["branch"] == branch, "Stale native index")
    return request


def verify(root, folder, request, operation="verify"):
    """Never accept an unsigned owner assertion or a caller-supplied verification key."""
    check(enrolled(root), "No protected enrollment")
    if request["phase"] == "postflight":
        delivery = request["delivery"]
        allowed = {"postflight": {"through"},
                   "commit": {"through", "head", "timestamp"},
                   "push": {"through", "head", "timestamp", "old"}}
        check(isinstance(delivery, dict) and all(isinstance(value, str) for value in delivery.values())
              and set(delivery) == allowed.get(delivery.get("through")), "Invalid delivery fields")
    check(git(root, "remote", "get-url", "--push", "--all", "origin").decode() == ORIGIN + "\n"
          and git(root, "remote", "get-url", "--all", "origin").decode() == ORIGIN + "\n",
          "Unexpected repository destination")
    labels, evidence = review(folder, request)
    fields = {k: request[k] for k in ("branch", "scope", "risk", "base", "main", "policy", "phase")}
    fields.update(checkout=str(root.resolve()), origin=ORIGIN, request=digest(request),
                  checks=",".join(request["checks"]), **labels)
    if request["phase"] == "postflight":
        fields.update({k: request[k] for k in ("tree", "message", "title", "preflight", "tests")})
        fields.update(identities=digest(request["identities"]))
        check(fields.keys().isdisjoint(delivery), "Conflicting delivery fields")
        fields.update(delivery)
    # A receipt is reconstructed only after the protected companion verifies the
    # exact decision. No native approval is inferred from the index or Git pins.
    issued, decision = invoke(root, operation, fields)
    return dict(request=digest(request), issued=issued, decision=decision,
                passed=request["checks"], **evidence)


def permission(post, action, head=None, old=None):
    choice = post["delivery"]
    check(action in ("commit", "push") and ACTIONS.index(choice["through"]) >= ACTIONS.index(action),
          "Delivery action not authorized")
    if head is not None:
        check(choice["head"] == head, "Unexpected commit object")
    if old is not None:
        check(choice["old"] == old, "Unexpected remote revision")
