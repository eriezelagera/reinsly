"""Check supplied records. Only a project-owned caller can attest external facts."""
import json
import os
import re
import stat

from .config import identifier
from .repository import check_workspace, content_gaps, git, revision, working_gaps
from .state import digest, unique_fields


def read_proof(path):
    if not path or any(parent.is_symlink() for parent in path.parents):
        raise ValueError("Missing or linked proof")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 65536:
            raise ValueError("Invalid evidence")
        data = stream.read(65537)
        if len(data) > 65536:
            raise ValueError("Oversize evidence")
        return json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields)


def valid_review(review):
    return (isinstance(review, dict) and set(review) == {
        "author", "reviewer", "eligible", "fresh", "isolated", "outstanding", "provenance"}
        and all(identifier(review[k]) for k in ("author", "reviewer", "provenance"))
        and review["author"] != review["reviewer"]
        and all(review[k] is True for k in ("eligible", "fresh", "isolated"))
        and type(review["outstanding"]) is int and review["outstanding"] == 0)


def missing_check(stage, key):
    return f"{stage} {key} missing"


def subject(root, value):
    if not isinstance(value, str):
        raise ValueError
    oid, sep, delta = value.partition("+")
    if not re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", oid) or revision(root, oid) != oid:
        raise ValueError
    if sep and not re.fullmatch("[0-9a-f]{64}", delta):
        raise ValueError
    return oid


def assess(config, candidate, evidence, *, vetoes, phase=None, risk=None, base=None, scope_id=None,
           verify=None, _review_preflights=None):
    """verify(phase, scope_id, candidate, check_id, envelope_digest) is supplied in process.

    The verifier must match its own authorized records to the exact envelope.
    Never deserialize a callback or an assertion of verifier identity.
    """
    if (phase not in ("preflight", "postflight") or risk not in config.get("governance.levels", ())
            or not identifier(scope_id) or not base or not candidate or not evidence):
        return ["Missing phase, declared risk, scope, base, candidate or evidence"]
    requirements = config.requirements(risk)
    root = config.root
    problems = []

    def inspect(record, stage, expected):
        if not isinstance(record, dict):
            raise ValueError
        fixed = dict(schema_version=2, base=base, candidate=expected, phase=stage, risk=risk,
                     scope_id=scope_id, policy_digest=config.policy_digest())
        fields = set(fixed) | {"checks", "status", "reason_code"}
        if stage == "postflight":
            fields.add("preflight")
        if (set(record) != fields or type(record.get("schema_version")) is not int
                or any(record[k] != v for k, v in fixed.items()) or not identifier(record["reason_code"])
                or not isinstance(record["checks"], list)):
            raise ValueError

        def attest(name):
            if verify is None:
                problems.append(f"{stage} {name} needs project verification")
                return
            try:
                accepted = verify(stage, scope_id, expected, name, digest(record))
            except Exception:
                # External project diagnostics may contain private details.
                accepted = False
            if accepted is not True:
                vetoes.append(f"{stage} {name} declined or unverified by project")

        if record["status"] != "pass":
            problems.append(f"{stage} did not pass")
        if "+" in expected:
            attest("delta")
        if stage == "postflight":
            pre = record["preflight"]
            if not isinstance(pre, dict) or pre.get("reason_code") != record["reason_code"]:
                raise ValueError
            if _review_preflights is not None:
                # Bind the same parsed record we verify, including its reason, across dispatch.
                _review_preflights.add(digest(pre))
                if len(_review_preflights) != 1:
                    vetoes.append("Original preflight changed during independent review")
                    return
            subject(root, pre.get("candidate"))
            inspect(pre, "preflight", pre["candidate"])
        elif phase == "postflight" and (requirements[stage] or expected != base):
            # An empty row has no review requirement, but a different starting
            # snapshot still needs confirmation from the project's own records.
            attest("timing")

        remaining = set(requirements[stage])
        for check in record["checks"]:
            if not isinstance(check, dict) or not identifier(check.get("id")):
                raise ValueError
            key = check["id"]
            keys = {"id", "subject", "source", "outcome"}
            if key == "independent_review":
                keys.add("review")
                if not valid_review(check.get("review")):
                    raise ValueError
            if (key not in remaining or set(check) != keys or check["subject"] != expected
                    or not identifier(check["source"])):
                raise ValueError
            remaining.remove(key)
            if check["outcome"] != "pass":
                problems.append(f"{stage} {key} did not pass")
            if verify is not None or key in ("direction", "independent_review"):
                attest(key)
        problems.extend(missing_check(stage, key) for key in sorted(remaining))

    try:
        proof = read_proof(evidence)
        check_workspace(root)
        head = revision(root, "HEAD")
        if revision(root, base) != base or subject(root, candidate) != head:
            raise ValueError
        hidden, links, tracked = working_gaps(root, head)
        if links:
            return ["Nested repository contents cannot be verified from the parent checkout"]
        if hidden:
            return ["Git index prevents verification of all tracked paths"]
        dirty = git(root, "status", "--porcelain=v1", "-z", "--untracked-files=normal",
                    "--ignore-submodules=all")
        if bool(dirty) != ("+" in candidate):
            raise ValueError
        if not dirty and any(content_gaps(root, tracked)):
            return ["Working content differs from index or cannot be verified"]
        inspect(proof, phase, candidate)
    except (ValueError, OSError, RecursionError, TypeError, OverflowError):
        return ["Missing, malformed, stale or mismatched governance evidence"]
    return problems
