"""Optional Apple owner adapter. No discovery, shell or Core dependency."""
from copy import deepcopy
import json


def require(ok):
    if not ok:
        raise ValueError("Apple ownership or observation unavailable")


def token(value):
    return type(value) is str and 0 < len(value) <= 256 and value.isprintable() and value.strip() == value


def paired(view, device):
    return any(device in pair for pair in view["pairs"].values())


class Session:
    """A trusted runner supplies a run and a scoped provider with conditional writes."""

    def __init__(self, run, provider, target, destination):
        require(callable(getattr(run, "check_release", None)))
        require(type(target) is tuple and len(target) == 5 and all(map(token, target)))
        self.run = run
        self.provider = provider
        self.target = target
        self.revision = -1
        self.owned = {}
        self.baseline = self._read()
        self.destination = destination
        require(self.baseline["defaults"]["destination"] == destination
                and self.baseline["devices"][destination][1] == target[3])

    def _read(self, *required):
        view = deepcopy(self.provider.inventory())
        require(type(view) is dict and type(view["schema_version"]) is int
                and view["schema_version"] == 1 and view["target"] == self.target
                and type(view["revision"]) is int and view["revision"] > self.revision)
        self.revision = view["revision"]
        operations = view["operations"]
        require(type(operations) is set and {"inventory", "session_show_defaults", *required} <= operations)
        devices, pairs, defaults = view["devices"], view["pairs"], view["defaults"]
        require(type(devices) is dict and type(pairs) is dict and type(defaults) is dict
                and defaults["destination"] in devices)
        instances = set()
        for key, row in devices.items():
            require(token(key) and type(row) is tuple and len(row) == 4 and token(row[0])
                    and row[0] not in instances and token(row[1])
                    and type(row[2]) is bool and type(row[3]) is bool)
            instances.add(row[0])
        seen = set()
        for key, ends in pairs.items():
            require(token(key) and type(ends) is tuple and len(ends) == 2
                    and ends[0] != ends[1] and set(ends) <= devices.keys() and not seen.intersection(ends))
            seen.update(ends)
        return view

    def _owned(self, view, key):
        lease, identity = self.owned[key]
        row = view["devices"][key]
        require(row[:2] == identity and not row[3])
        return lease

    def _ready(self, *operations):
        view = self._read(*operations)
        require(view["defaults"] == self.baseline["defaults"]
                and view["devices"][self.destination][:2] == self.baseline["devices"][self.destination][:2])
        return view

    def create(self, *, source=None):
        before = self._ready("clone" if source is not None else "create",
                             "creation_identity", "shutdown", "delete")
        require(all(callable(getattr(self.provider, name, None)) for name in ("create", "shutdown", "delete")))
        if source is not None:
            require(source in self.baseline["devices"] and not before["devices"][source][3]
                    and before["devices"][source][:2] == self.baseline["devices"][source][:2])
        lease = self.run.reserve("simulator")
        receipt = self.provider.create(self.revision, source)
        require(type(receipt) is tuple and len(receipt) == 2 and all(map(token, receipt)))
        key, instance = receipt
        require(key not in before["devices"] and key not in self.baseline["devices"]
                and key not in self.owned)
        for view in (self.baseline, before):
            require(all(row[0] != instance for row in view["devices"].values()))
        after = self._read("shutdown", "delete")
        identity = (instance, self.target[3])
        require(key in after["devices"] and after["devices"][key][:2] == identity
                and not paired(after, key))
        binding = json.dumps(["simulator", self.target, key, instance], separators=(",", ":"))
        self.run.bind_created(lease, binding, lambda: self._dispose(key),
                              lambda: "absent" if key not in self._read()["devices"] else "present")
        self.owned[key] = lease, identity
        return key

    def dependency(self, key):
        """Use the lease when reserving dependent producers, recordings and tests."""
        return self.owned[key][0]

    def _dispose(self, key):
        view = self._read("shutdown", "delete")
        lease = self._owned(view, key)
        require(not paired(view, key) and view["defaults"]["destination"] != key)
        if view["devices"][key][2]:
            require(self.run.check_release(lease) is True)
            require(self.provider.shutdown(self.revision, key) is True)
            view = self._read("delete")
            self._owned(view, key)
        require(not view["devices"][key][2] and not paired(view, key)
                and view["defaults"]["destination"] != key)
        require(self.run.check_release(lease) is True)
        return self.provider.delete(self.revision, key) is True

    def pair(self, left, right):
        before = self._ready("pair", "unpair")
        require(left != right and not paired(before, left) and not paired(before, right)
                and callable(getattr(self.provider, "unpair", None)))
        ends = (left, right)
        lease = self.run.reserve("simulator_pair", depends=[self._owned(before, k) for k in ends])
        pair = self.provider.pair(self.revision, *ends)
        require(token(pair) and pair not in before["pairs"] and pair not in self.baseline["pairs"]
                and self._read()["pairs"][pair] == ends)

        def unpair():
            view = self._read("unpair")
            require(view["pairs"][pair] == ends)
            for key in ends:
                self._owned(view, key)
            require(self.run.check_release(lease) is True)
            return self.provider.unpair(self.revision, pair) is True

        def observe():
            view = self._read()
            return "absent" if pair not in view["pairs"] and not any(paired(view, k) for k in ends) else "present"

        self.run.bind_created(lease, "pair:" + pair, unpair, observe)
        return lease

    def select(self, key):
        before = self._ready("select")
        lease = self.run.reserve("session_defaults", depends=[self._owned(before, key)], borrowed=True)
        original = self.destination

        def restored(view):
            return (view["devices"][original][:2] == self.baseline["devices"][original][:2]
                    and view["defaults"]["destination"] == original)

        def restore():
            view = self._read("select")
            if restored(view):
                return True
            self._owned(view, key)
            require(view["defaults"]["destination"] == key
                    and view["devices"][original][:2] == self.baseline["devices"][original][:2])
            require(self.run.check_release(lease) is True)
            return self.provider.select(self.revision, original) is True

        self.run.bind_borrowed(lease, "defaults:destination", restore,
                               lambda: "original" if restored(self._read()) else "conflict")
        require(self.provider.select(self.revision, key) is True
                and self._read()["defaults"]["destination"] == key)
        return lease
