import json
import shutil
from unittest.mock import patch
from common import CORE, Sandbox
from host_probe import benchmark, identity, project_instruction


class Distribution(Sandbox):
    def test_private_checkpoints_never_enter_payload_or_candidate(self):
        from host_probe import stage_marketplace
        from p6_runner import snapshot
        repo, staged = self.root / "repo", self.root / "staged"
        for folder in (".agents/plugins", "plugins", "tests", "docs"):
            (repo / folder).mkdir(parents=True)
        for file in ("AGENTS.md", "README.md", ".agents/plugins/marketplace.json"):
            (repo / file).write_text("fixture")
        with patch("p6_runner.ROOT", repo):
            before = snapshot()
            local = repo / ".agents/local"
            (local / "archive").mkdir(parents=True)
            (local / "active.md").write_text("private")
            (local / "archive/closed.md").write_text("private")
            stage_marketplace(repo, staged)
            self.assertFalse((staged / ".agents/local").exists())
            self.assertEqual(before, snapshot())
            catalog = ".agents/plugins/marketplace.json"
            self.assertTrue((staged / catalog).is_file())
            (repo / catalog).write_text("changed")
            self.assertNotEqual(before, snapshot())

    def test_staging_rejects_links_to_private_records_before_copying(self):
        from host_probe import stage, stage_marketplace
        repo = self.root / "repo"
        local = repo / ".agents/local"
        local.mkdir(parents=True)
        record = local / "active.md"
        record.write_text("private")
        catalog = repo / ".agents/plugins"
        catalog.mkdir()
        plugins = repo / "plugins"
        plugins.symlink_to(local)
        with self.assertRaises(ValueError):
            stage_marketplace(repo, self.root / "linked-root")
        plugins.unlink()
        core = plugins / "core"
        core.mkdir(parents=True)
        for link, target in ((catalog / "alias", local), (core / "note.md", record)):
            with self.subTest(link=link.name):
                link.symlink_to(target)
                destination = self.root / link.name
                with self.assertRaises(ValueError):
                    stage_marketplace(repo, destination)
                self.assertFalse(destination.exists())
                link.unlink()
        (core / "late.md").symlink_to(record)
        with self.assertRaises(ValueError):
            stage(core, self.root / "restaged", "0.1.0", alternate=False)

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
