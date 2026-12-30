"""Owner-side allocation. Records are never executable recovery instructions."""
from contextlib import contextmanager, ExitStack
from copy import deepcopy
import os
import secrets
import sys
import threading

from .config import PROTECTED, RESOURCE_CLASSES, resolve
from .ledger import (Ledger, MAX_DEPS, MAX_ITEMS, directory, encode, read, valid_id,
                     workspace)
from .state import digest


def inspect_run(root, run_id):
    """Read exactly one inactive run. A closed record still needs independent proof."""
    from .cleanup import check_record
    if not valid_id(run_id):
        raise ValueError("Invalid run ID")
    with directory(root, run_id) as fd:
        snapshot = read(fd)[1]
        check_record(snapshot)
        if snapshot["run"] != run_id or snapshot["workspace"] != workspace(root):
            raise ValueError("Mismatched run")
        return snapshot


def pending_runs(root, *, verified=None):
    """Private resume inventory. Include active, incomplete and unreadable runs."""
    workspace(root)
    try:
        with directory(root) as parent:
            ids = os.listdir(parent)
    except FileNotFoundError:
        # No local inventory. Independent owner history must still be checked.
        return
    for key in sorted(ids):
        try:
            snapshot = inspect_run(root, key)
            if (snapshot["state"] == "closed" and not snapshot["veto"] and all(
                    item["result"] in ("removed", "restored", "retained") for item in snapshot["items"])
                    and callable(verified) and verified(key, digest(snapshot)) is True):
                continue
        except Exception:
            pass
        yield key if valid_id(key) else None


def decision(config, kind, ruling):
    if ruling not in ("allow", "manual", "retain"):
        raise ValueError("Project veto or missing authorization")
    if kind in PROTECTED or kind in config.get("cleanup.retain", ()) or ruling == "retain":
        return "retain"
    if kind in config.get("cleanup.manual", ()) or ruling == "manual":
        return "manual"
    return "allow"


class Run:
    """One trusted runner thread. Delegate work, never delegate ownership or the lock."""

    def __init__(self, config, scope_id, candidate, project, authorize):
        if not callable(authorize) or not all(isinstance(v, str) and v.strip()
                                              for v in (scope_id, candidate, project)):
            raise ValueError("Missing cleanup contract")
        self.root = config.root.resolve(strict=True)
        self._personal = deepcopy(config.personal)
        self.run_id = secrets.token_hex(16)
        self._owner = threading.current_thread()
        self._authorize = authorize
        self._data = dict(schema_version=1, workspace=workspace(self.root), scope=digest(scope_id),
                          run=self.run_id, candidate=digest(candidate), project=digest(project),
                          policy=config.policy_digest(), revision=0, state="open", veto=False, items=[])
        self._bindings = {}
        self._busy = {}
        self._entries = {}
        self._scratch = {}
        self._scratch_parent = {}
        self._releasing = None
        self._handles = ExitStack()
        self._done = False
        self._ledger = Ledger(self.root, self.run_id)
        try:
            self._current()
            self._ledger.save(self._data)
        except BaseException:
            self._ledger.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        try:
            result = self.finalize()
            if result["veto"] or any(i["result"] in ("failed", "pending", "unverified") for i in result["items"]):
                print("Cleanup incomplete. Inspect the private run before continuing.", file=sys.stderr)
        except BaseException:
            print("Cleanup record unverified. Preserve outstanding resources.", file=sys.stderr)
            if exc[0] is None:
                raise

    def _current(self):
        current = resolve(self.root, self._personal)
        if (workspace(self.root) != self._data["workspace"]
                or current.policy_digest() != self._data["policy"]):
            raise ValueError("Workspace or policy changed")
        return current

    def _open(self):
        if (self._done or self._data["state"] != "open" or threading.current_thread() is not self._owner
                or os.getpid() != self._ledger.pid):
            raise ValueError("Run unavailable")

    def reserve(self, kind, *, depends=(), borrowed=False):
        self._open()
        if (kind not in RESOURCE_CLASSES or type(borrowed) is not bool
                or (kind == "session_defaults" and not borrowed)
                or len(self._entries) >= MAX_ITEMS or not isinstance(depends, (list, tuple))
                or len(depends) > MAX_DEPS or len(set(depends)) != len(depends)
                or any(key not in self._bindings for key in depends)):
            raise ValueError("Invalid reservation")
        try:
            ruling = self._authorize(kind, "reserve")
            policy = decision(self._current(), kind, ruling)
        except BaseException:
            self._data["veto"] = True
            raise
        key = secrets.token_hex(16)
        item = dict(id=key, kind=kind, depends=list(depends), borrowed=borrowed,
                    policy=policy, identity=None, result="pending")
        # Leave space for every later binding, verdict and policy escalation.
        proposed = [dict(i, identity="0" * 64, result="unverified", policy="manual")
                    for i in [*self._data["items"], item]]
        encode(dict(self._data, revision=999999, state="closing", veto=False, items=proposed))
        self._entries[key] = item
        self._data["items"].append(item)
        self._ledger.save(self._data)
        return key

    def bind_created(self, key, identity, dispose, observe):
        self._bind(key, identity, False, dispose, observe)

    def bind_borrowed(self, key, identity, restore, observe):
        self._bind(key, identity, True, restore, observe)

    def _bind(self, key, identity, borrowed, release, observe):
        self._open()
        item = self._entries.get(key)
        if (not item or item["borrowed"] != borrowed or item["identity"] is not None
                or not isinstance(identity, str) or not identity.strip() or not callable(observe)
                or not callable(release)):
            raise ValueError("Missing ownership evidence")
        token = digest(identity)
        if any(i["identity"] == token for i in self._entries.values()):
            raise ValueError("Duplicate resource identity")
        item["identity"] = token
        self._ledger.save(self._data)
        self._bindings[key] = (release, observe)

    @contextmanager
    def use(self, key):
        self._open()
        if key not in self._bindings:
            raise ValueError("Missing binding")
        self._busy[key] = self._busy.get(key, 0) + 1
        try:
            yield
        finally:
            self._busy[key] -= 1

    def _release_policy(self, kind):
        try:
            ruling = self._authorize(kind, "finalize")
            current = decision(self._current(), kind, ruling)
            self._ledger.check()
            return current
        except Exception:
            self._data["veto"] = True
            raise

    def check_release(self, key):
        """Recheck the current release after any wait or provider read."""
        if (key is None or self._releasing != key or threading.current_thread() is not self._owner
                or os.getpid() != self._ledger.pid):
            raise ValueError("No active release for this resource")
        if self._release_policy(self._entries[key]["kind"]) != "allow":
            self._data["veto"] = True
            raise ValueError("Release no longer authorized")
        return True

    def _finish(self, item):
        key, kind = item["id"], item["kind"]
        if (key not in self._bindings or self._busy.get(key)
                or any(self._busy.get(parent) for parent in item["depends"])):
            return "pending"
        current = self._release_policy(kind)
        release, observe = self._bindings[key]
        order = ("allow", "manual", "retain")
        item["policy"] = max(item["policy"], current, key=order.index)
        if item["policy"] == "retain" and (not item["borrowed"] or kind in PROTECTED):
            return "retained" if observe() == "custody" else "unverified"
        if item["policy"] == "allow":
            self._releasing = key
            try:
                if release() is not True:
                    return "failed"
            finally:
                self._releasing = None
        if item["borrowed"]:
            return "restored" if observe() == "original" else "unverified"
        return "removed" if observe() == "absent" else "unverified"

    def finalize(self):
        if self._done:
            if self._data["state"] != "closed":
                raise ValueError("Unverified finalization")
            return deepcopy(self._data)
        self._open()
        self._done = True
        blocked = set()
        interrupted = None
        try:
            self._data["state"] = "closing"
            self._ledger.save(self._data)
            # Managed scratch depends only on its own directory. Drain all consumers
            # first, even those reserved before the files they use.
            busy_dirs = set()
            order = sorted(reversed(self._data["items"]), key=lambda i: i["id"] in self._scratch_parent)
            for item in order:
                if item["id"] not in blocked and self._scratch_parent.get(item["id"]) not in busy_dirs:
                    try:
                        item["result"] = self._finish(item)
                    except BaseException as exc:
                        item["result"] = "failed"
                        if not isinstance(exc, Exception):
                            interrupted = exc
                if item["result"] not in ("removed", "restored"):
                    blocked.update(item["depends"])
                    if item["id"] not in self._scratch_parent:
                        busy_dirs.update(item["depends"])
                self._ledger.save(self._data)
            self._data["state"] = "closed"
            self._ledger.save(self._data)
        except BaseException:
            self._data["state"] = "interrupted"
            raise
        finally:
            self._ledger.close()
            self._handles.close()
        if interrupted:
            raise interrupted
        return deepcopy(self._data)
