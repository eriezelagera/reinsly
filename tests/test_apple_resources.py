"""Only an in-memory provider. Never enumerate local destinations."""
from copy import deepcopy
import runpy

from common import APPLE
from test_resources import Fixture

Session = runpy.run_path(str(APPLE / "resources.py"))["Session"]
TARGET = ("workspace", "developer", "isolated-set", "runtime", "approved-route")


class Fake:
    def __init__(self):
        self.revision = 0
        self.devices = {"existing": ("old", "runtime", True, False)}
        self.pairs = {}
        self.defaults = {"destination": "existing", "scheme": "synthetic"}
        self.operations = {"inventory", "session_show_defaults", "create", "clone", "creation_identity",
                           "shutdown", "delete", "pair", "unpair", "select"}
        self.changes = []
        self.target = TARGET
        self.lost = self.noop = self.fail_shutdown = self.stale = False

    def inventory(self):
        self.revision += not self.stale
        return deepcopy(dict(schema_version=1, target=self.target, revision=self.revision,
                             devices=self.devices, defaults=self.defaults, pairs=self.pairs,
                             operations=self.operations))

    def create(self, revision, source):
        assert revision == self.revision
        key = f"new-{len(self.devices)}"
        instance = "instance-" + key
        self.devices[key] = (instance, "runtime", True, False)
        if self.lost:
            raise TimeoutError
        return key, instance

    def select(self, revision, dest):
        assert revision == self.revision
        self.defaults["destination"] = dest
        return True

    def pair(self, revision, left, right):
        assert revision == self.revision and "existing" not in (left, right)
        self.pairs["pair-id"] = left, right
        return "pair-id"

    def unpair(self, revision, pair):
        assert revision == self.revision and pair == "pair-id"
        del self.pairs[pair]
        self.changes.append("unpair")
        return True

    def shutdown(self, revision, key):
        assert revision == self.revision and key.startswith("new-")
        self.changes.append(("stop", key))
        if self.fail_shutdown:
            return False
        self.devices[key] = (*self.devices[key][:2], False, False)
        return True

    def delete(self, revision, key):
        assert revision == self.revision and key.startswith("new-")
        self.changes.append(("delete", key))
        if not self.noop:
            del self.devices[key]
        return True


class Apple(Fixture):
    def setUp(self):
        super().setUp()
        self.run = self.begin()
        self.provider = Fake()
        self.apple = Session(self.run, self.provider, TARGET, "existing")

    def test_pair_then_restore_and_dispose(self):
        first = self.apple.create()
        other = self.apple.create(source="existing")
        self.apple.pair(first, other)
        self.apple.select(first)
        results = [i["result"] for i in self.run.finalize()["items"]]
        self.assertEqual(results, ["removed"]*3 + ["restored"])
        self.assertEqual(self.provider.defaults["destination"], "existing")
        self.assertEqual(self.provider.changes[0], "unpair")
        self.assertEqual(list(self.provider.devices), ["existing"])
        self.assertTrue(self.provider.devices["existing"][2])

    def test_failure_matrix_preserves_controls(self):
        for case in ("active", "paired", "replaced", "set", "stale", "fail_shutdown", "noop",
                     "operation", "inaccessible", "different_default", "dependent"):
            with self.subTest(case=case):
                run, host = self.begin(), Fake()
                apple = Session(run, host, TARGET, "existing")
                key = apple.create()
                if case == "active":
                    host.devices[key] = (*host.devices[key][:3], True)
                elif case == "paired":
                    host.pairs["alien"] = (key, "existing")
                elif case == "replaced":
                    host.devices[key] = ("replacement", "runtime", False, False)
                elif case == "set":
                    host.target = (*TARGET[:-2], "other", "approved-route")
                elif case == "operation":
                    host.operations.remove("delete")
                elif case == "inaccessible":
                    host.inventory = lambda: None
                elif case == "different_default":
                    apple.select(key)
                    host.devices["user"] = ("user", "runtime", False, False)
                    host.defaults["destination"] = "user"
                elif case == "dependent":
                    run.reserve("recording", depends=[apple.dependency(key)])
                else:
                    setattr(host, case, True)
                result = run.finalize()["items"][0]["result"]
                self.assertIn(result, ("failed", "pending", "unverified"))
                self.assertIn(key, host.devices)
                self.assertIn("existing", host.devices)
                if case == "different_default":
                    self.assertEqual(host.defaults["destination"], "user")
                if case not in ("noop", "fail_shutdown"):
                    self.assertFalse(host.changes)

    def test_missing_operation_before_allocation(self):
        for op in ("shutdown", "delete", "session_show_defaults", "create", "creation_identity"):
            self.provider.operations.remove(op)
            with self.assertRaises(ValueError):
                self.apple.create()
            self.provider.operations.add(op)
        self.assertFalse(self.run.finalize()["items"])
        self.assertEqual(list(self.provider.devices), ["existing"])

    def test_no_inference_from_lost_response(self):
        self.provider.lost = True
        with self.assertRaises(TimeoutError):
            self.apple.create()
        self.assertEqual(self.run.finalize()["items"][0]["result"], "pending")
        self.assertFalse(self.provider.changes)

    def test_wrong_destination_or_borrowed_pair(self):
        with self.assertRaises(ValueError):
            Session(self.run, self.provider, TARGET, "wrong")
        device = self.apple.create()
        with self.assertRaises(KeyError):
            self.apple.pair(device, "existing")
        self.assertEqual(self.run.finalize()["items"][0]["result"], "removed")
        self.assertEqual(list(self.provider.devices), ["existing"])

    def test_active_pair_blocks_both_and_unrelated_change_survives(self):
        left, right = self.apple.create(), self.apple.create()
        self.apple.pair(left, right)
        self.apple.select(left)
        self.provider.defaults["scheme"] = "user"
        self.provider.devices[right] = (*self.provider.devices[right][:3], True)
        self.run.finalize()
        self.assertEqual(self.provider.defaults, {"destination": "existing", "scheme": "user"})
        self.assertEqual(self.provider.pairs, {"pair-id": (left, right)})
        self.assertFalse(self.provider.changes)

    def test_replaced_before_first_inventory_cannot_be_acquired(self):
        for source in (None, "existing"):
            with self.subTest(source=source):
                run, host = self.begin(), Fake()
                session = Session(run, host, TARGET, "existing")
                create = host.create

                def replace(revision, source):
                    receipt = create(revision, source)
                    host.devices["new-1"] = ("unrelated-instance", "runtime", False, False)
                    return receipt

                host.create = replace
                with self.assertRaises(ValueError):
                    session.create(source=source)
                result = run.finalize()["items"][0]
                self.assertFalse(host.changes)
                self.assertIn("new-1", host.devices)
                self.assertFalse(session.owned)
                self.assertEqual(result["result"], "pending")
                self.assertIsNone(result["identity"])

    def test_missing_or_malformed_creation_identity(self):
        for bad in ("new-1", ("new-1", ""), ("new-1", "old"), ("new-1", "wrong"), None):
            with self.subTest(bad=bad):
                run, host = self.begin(), Fake()
                session = Session(run, host, TARGET, "existing")
                create = host.create

                def malformed(*args):
                    create(*args)
                    return bad

                host.create = malformed
                with self.assertRaises(ValueError):
                    session.create()
                self.assertEqual(run.finalize()["items"][0]["result"], "pending")
                self.assertFalse(host.changes)

    def test_binding_distinguishes_instances_under_the_same_udid(self):
        bindings = []
        for instance in ("instance-a", "instance-b"):
            run, host = self.begin(), Fake()
            session = Session(run, host, TARGET, "existing")
            create = host.create

            def allocate(*args):
                key, _ = create(*args)
                host.devices[key] = (instance, *host.devices[key][1:])
                return key, instance

            host.create = allocate
            self.assertEqual(session.create(), "new-1")
            entry = run.finalize()["items"][0]
            self.assertEqual(entry["result"], "removed")
            self.assertNotIn(instance, str(entry))
            bindings.append(entry["identity"])
        self.assertNotEqual(*bindings)

    def test_authority_change_during_shutdown_preserves_device(self):
        device = self.apple.create()
        shutdown = self.provider.shutdown

        def revoke(revision, key):
            stopped = shutdown(revision, key)
            settings = self.repo / ".reinsly/config.toml"
            settings.parent.mkdir()
            settings.write_text('schema_version=1\ncleanup.retain=["simulator"]')
            return stopped

        self.provider.shutdown = revoke
        result = self.run.finalize()
        self.assertEqual(self.provider.changes, [("stop", device)])
        self.assertIn(device, self.provider.devices)
        self.assertTrue(result["veto"])

    def test_authority_revoked_during_final_inventory_blocks_each_write(self):
        for action in ("restore", "unpair", "shutdown"):
            with self.subTest(action=action):
                allowed = True
                run = self.begin(lambda *_: "allow" if allowed else "deny")
                host = Fake()
                session = Session(run, host, TARGET, "existing")
                key = session.create()
                if action == "restore":
                    session.select(key)
                if action == "unpair":
                    session.pair(key, session.create())
                inventory = host.inventory

                def revoke():
                    nonlocal allowed
                    allowed = False
                    return inventory()

                host.inventory = revoke
                self.assertTrue(run.finalize()["veto"])
                self.assertEqual(host.changes, [])
                self.assertEqual(host.defaults["destination"], key if action == "restore" else "existing")
