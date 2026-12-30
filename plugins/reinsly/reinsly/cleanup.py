"""Read-only completion checks. The project attests independent events and observations."""
import re

from .config import PROTECTED, RESOURCE_CLASSES
from .ledger import MAX_DEPS, MAX_ITEMS, encode, valid_id, workspace
from .state import digest

RESULTS = ("removed", "restored", "retained", "pending", "failed", "unverified")
PROOF = {"removed": "absent", "restored": "original", "retained": "custody"}
FIELDS = {"run", "workspace", "project", "scope", "candidate", "policy", "schema_version",
          "revision", "state", "items", "veto"}
ITEM = {"id", "identity", "kind", "borrowed", "policy", "depends", "result"}


def _hash(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def check_record(data):
    encode(data)
    if (type(data) is not dict or data.keys() != FIELDS or not valid_id(data["run"])
            or type(data["schema_version"]) is not int or data["schema_version"] != 1
            or data["state"] not in ("open", "closing", "closed") or type(data["veto"]) is not bool
            or type(data["revision"]) is not int or type(data["items"]) is not list
            or len(data["items"]) > MAX_ITEMS or not all(_hash(data[k]) for k in
            ("workspace", "project", "scope", "candidate", "policy"))):
        raise ValueError("Malformed inventory")
    earlier, identities = set(), set()
    for item in data["items"]:
        if (type(item) is not dict or item.keys() != ITEM or not valid_id(item["id"])
                or item["id"] in earlier or item["kind"] not in RESOURCE_CLASSES
                or type(item["borrowed"]) is not bool or item["result"] not in RESULTS
                or (item["kind"] == "session_defaults" and not item["borrowed"])
                or item["policy"] not in ("allow", "manual", "retain")
                or type(item["depends"]) is not list or len(item["depends"]) > MAX_DEPS
                or len(set(item["depends"])) != len(item["depends"])
                or not earlier.issuperset(item["depends"])):
            raise ValueError("Malformed reservation")
        token = item["identity"]
        if token is not None:
            if not _hash(token) or token in identities:
                raise ValueError("Invalid identity")
            identities.add(token)
        elif item["result"] != "pending":
            raise ValueError("Missing binding")
        expected = "retained" if item["policy"] == "retain" else "removed"
        if item["borrowed"] and item["kind"] not in PROTECTED:
            expected = "restored"
        if (item["kind"] in PROTECTED and item["policy"] != "retain"
                or item["result"] in PROOF and item["result"] != expected):
            raise ValueError("Contradictory disposition")
        earlier.add(item["id"])
    # One initial write, one per reserve/bind, a seal, one per disposition, then close.
    revision = 1 + len(earlier) + len(identities)
    if data["state"] == "closed":
        revision += 2 + len(earlier)
    if data["state"] == "closing":
        if revision < data["revision"] <= revision + 1 + len(earlier):
            return
    elif revision == data["revision"]:
        return
    raise ValueError("Inconsistent revision")


def unavailable(reason="record_unavailable"):
    return dict(schema_version=1, status="BLOCKED", coverage="managed_run",
                inventory_verified=False, registered=0, reasons=[reason], **dict.fromkeys(RESULTS, 0))


def evaluate(config, data, *, candidate, scope_id, run_id, project, verify):
    """Only a trusted verifier with an independent event inventory can close the run."""
    veto = None
    try:
        check_record(data)
        if data["veto"]:
            veto = unavailable("project_veto")
        root = config.root.resolve(strict=True)
        policy = config.policy_digest()
        if (data["state"] != "closed" or data["workspace"] != workspace(root)
                or not all(isinstance(v, str) and v.strip() for v in (candidate, scope_id, project))
                or data["scope"] != digest(scope_id) or data["candidate"] != digest(candidate)
                or data["run"] != run_id or data["policy"] != policy or data["project"] != digest(project)):
            return veto or unavailable("binding_unverified")
        for item in data["items"]:
            kind = item["kind"]
            if ((kind in config.get("cleanup.retain", ()) and item["policy"] != "retain")
                    or (kind in config.get("cleanup.manual", ()) and item["policy"] == "allow")):
                return veto or unavailable("policy_conflict")
    except (TypeError, KeyError, ValueError, OSError, RecursionError):
        return veto or unavailable("invalid_record")
    if veto:
        count = len(data["items"])
        veto.update(registered=count, unverified=count)
        veto["reasons"] = sorted({"project_veto"} | {item["kind"] + "_unverified" for item in data["items"]})
        return veto
    inventory = digest(data)
    report = unavailable()
    report["registered"] = len(data["items"])
    proof = None
    try:
        if callable(verify):
            proof = verify(root=root, scope_id=scope_id, candidate=candidate, project=project,
                           policy=policy, run_id=run_id, revision=data["revision"], inventory=inventory)
    except Exception:
        proof = False
    if (type(proof) is not dict or proof.keys() != {"inventory", "observations"}
            or proof["inventory"] != inventory or digest(data) != inventory
            or type(proof["observations"]) is not dict
            or proof["observations"].keys() != {i["id"] for i in data["items"]}):
        report.update(unverified=report["registered"],
                      reasons=["project_veto" if proof is False else "inventory_unverified"])
        return report
    report["inventory_verified"] = True
    reasons = set()
    blocked = set()
    for item in reversed(data["items"]):
        key, result, kind = item["id"], item["result"], item["kind"]
        expected = (item["identity"], PROOF.get(result))
        if result in PROOF and (key in blocked or proof["observations"][key] != expected):
            result = "unverified"
        if result not in ("removed", "restored"):
            blocked.update(item["depends"])
        report[result] += 1
        if result not in PROOF:
            reasons.add(kind + "_" + result)
    report.update(status="BLOCKED" if reasons else "PASS", reasons=sorted(reasons))
    return report
