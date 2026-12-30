import json
import shutil
from common import CORE, Sandbox
from host_probe import benchmark, identity, project_instruction


class Distribution(Sandbox):
    def test_log_rule_is_project_guidance(self):
        rule = project_instruction("Bounded log analysis")
        self.assertIn("entire permitted range", rule)
        self.assertIn("matching excerpts", rule)
        self.assertNotIn("\n", rule)

    def test_workspace_rule_is_project_guidance(self):
        rule = project_instruction("Workspace continuity")
        self.assertIn("checkpoint or task file before replying", rule)
        self.assertIn("read-only", rule)
        self.assertIn("prior approvals", rule)
        self.assertNotIn("\n", rule)

    def test_payload_changes(self):
        copy = shutil.copytree(CORE, self.root / "copy")
        self.assertEqual(identity(copy), identity(CORE))
        (copy / "references/boundaries.md").write_text("different")
        self.assertNotEqual(identity(copy), identity(CORE))

    def test_benchmark(self):
        cases = benchmark(CORE, self.root, 2)
        self.assertEqual(len(cases), 3)
        for case in cases.values():
            self.assertEqual(case["warm_samples"], 2)
            self.assertGreater(case["cold_ms"], 0)

    def test_candidate_payload_distinct(self):
        from common import APPLE
        from host_probe import stage
        for source in (CORE, APPLE):
            copy = self.root / source.name
            version = json.loads((source / "plugin.json").read_text())["version"]
            stage(source, copy, "2.0.0", alternate=True)
            self.assertNotEqual(identity(copy)["references/boundaries.md"],
                                identity(source)["references/boundaries.md"])
            stage(source, copy, version, alternate=False)
            self.assertEqual(identity(copy), identity(source))


    def test_same_version_bytes_modes_and_rollback(self):
        from common import APPLE
        from host_probe import stage
        for source in (CORE, APPLE):
            copy = self.root / source.name
            stage(source, copy, "0.1.0", alternate=False)
            initial = identity(copy)
            stage(source, copy, "0.1.0", alternate=True)
            self.assertNotEqual(initial, identity(copy))
            stage(source, copy, "0.1.0", alternate=False)
            self.assertEqual(initial, identity(copy))
            file = copy / "plugin.json"
            file.chmod(file.stat().st_mode ^ 0o100)
            self.assertNotEqual(initial, identity(copy))
