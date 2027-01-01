"""Read independently verified shipping evidence. No local approval or verification fallback."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from approval_bundle import admin_path, checkout_path
from reinsly.governance import valid_review
from reinsly.state import digest, unique_fields

INSTALL = Path("/Library/ReinslyShipping")


def provider(root):
    """Only an administrator can activate a trialled verifier for this checkout."""
    if sys.platform != "darwin":
        return None
    folder = INSTALL / digest(str(checkout_path(root)))
    for path in (INSTALL, folder):
        try:
            path.lstat()
        except FileNotFoundError:
            return None
        admin_path(path.parent, True)
        admin_path(path, True)
    binary = folder / "verify"
    admin_path(binary)
    if not os.access(binary, os.X_OK):
        raise ValueError("Protected shipping verifier unavailable")
    return binary


def invoke(binary, operation, context):
    if operation not in {"verify", "tests", "status"}:
        raise ValueError("Unsupported public verifier operation")
    try:
        response = subprocess.run(
            [str(binary), operation], input=json.dumps(context, sort_keys=True).encode(),
            capture_output=True, cwd="/", env={"PATH": "/usr/bin:/bin"}, timeout=60, check=True)
        if len(response.stdout) <= 65536:
            return json.loads(response.stdout, object_pairs_hook=unique_fields)
    except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
        pass
    raise ValueError("Trusted shipping evidence unavailable. Reconcile with the provider before retrying.")


def verify(binary, root, origin, request, operation):
    context = dict(version=1, project="reinsly", checkout=str(checkout_path(root)),
                   origin=origin, request=request)
    if operation != "verify":
        raise ValueError("Only the protected broker can consume permissions")
    through = request.get("delivery", {}).get("through", "postflight")
    actions = {"postflight": set(), "commit": {"commit"}, "push": {"commit", "push"}}[through]
    answer = invoke(binary, operation, context)
    if (not isinstance(answer, dict) or set(answer) != {"operation", "receipt"}
            or answer["operation"] != operation):
        raise ValueError("Unexpected verifier operation")
    receipt = answer["receipt"]
    fields = {"binding", "issued", "trial", "passed", "evidence", "authority"}
    if "independent_review" in request["checks"]:
        fields.add("review")
    if (not isinstance(receipt, dict) or set(receipt) != fields
            or receipt["binding"] != digest(context) or receipt["passed"] != request["checks"]
            or not isinstance(receipt["evidence"], dict) or set(receipt["evidence"]) != set(request["checks"])
            or not isinstance(receipt["authority"], dict) or set(receipt["authority"]) != actions
            or ("review" in fields and not valid_review(receipt["review"]))):
        raise ValueError("Incomplete or mismatched trusted shipping evidence")
    for value in (receipt["trial"], *receipt["evidence"].values(), *receipt["authority"].values()):
        if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
            raise ValueError("Invalid protected evidence digest")
    return receipt

def lookup(root, origin, operation, request):
    binary = provider(root)
    if binary is None:
        raise ValueError("Protected evidence verifier unavailable")
    context = dict(version=1, project="reinsly", checkout=str(checkout_path(root)),
                   origin=origin, request=request)
    answer = invoke(binary, operation, context)
    if not isinstance(answer, dict) or answer.pop("operation", None) != operation:
        raise ValueError("Unexpected verifier operation")
    if operation == "tests":
        if (set(answer) != {"issued", "snapshot"} or type(answer["issued"]) is not int or
                digest(answer["snapshot"]) != digest(request)):
            raise ValueError("Invalid protected test evidence")
    elif operation == "status":
        head = request["delivery"]["head"]
        expected = dict(binding=digest(context), committed=head)
        if request["delivery"]["through"] == "push":
            expected["pushed"] = head
        if answer != expected:
            raise ValueError("Protected delivery incomplete. Reconcile with the broker")
    else:
        raise ValueError("Unknown lookup")
    return answer
