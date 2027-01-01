import json
import os
import py_compile
import shutil
import subprocess
from unittest.mock import patch
from common import CORE, Sandbox
from delivery_checker import trusted_launcher
from host_probe import benchmark, identity, project_instruction, stage_marketplace
from reinsly.repository import git as isolated_git


class Distribution(Sandbox):
    def test_installed_launcher_discovers_and_checks_the_pinned_pair_offline(self):
        market = self.root / ".tmp/marketplaces/reinsly"
        cache = self.root / "plugins/cache/reinsly"
        stage_marketplace(CORE.parents[1], market)
        version = json.loads((CORE / "plugin.json").read_text())["version"]
        for name in ("reinsly", "reinsly-apple"):
            shutil.copytree(market / "plugins" / name, cache / name / version)
        launcher = cache / "reinsly" / version / "bin/reinsly"
        registration = self.root / "config.toml"
        config = self.root / ".reinsly/config.toml"

        def run(*args, error=None):
            result = subprocess.run([launcher, "verify-install", *args], cwd=self.root,
                                    env=dict(os.environ, CODEX_HOME=str(self.root)),
                                    text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0 if error is None else 1, result.stderr)
            if error:
                self.assertIn(error, result.stderr)
                self.assertEqual(result.stdout, "")
            return result.stdout

        def git(*args):
            return isolated_git(market, *args).decode().strip()

        git("init", "-q", "--object-format=sha256")
        redirected = self.root / "other.git"
        with self.subTest("Git isolation"), patch.dict(os.environ, GIT_DIR=str(redirected)):
            self.assertEqual(git("rev-parse", "--absolute-git-dir"), str(market.resolve() / ".git"))
        git("add", ".agents/plugins", "plugins")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
        head = git("rev-parse", "HEAD")
        run(error="marketplace unavailable")
        registration.write_text('[marketplaces.reinsly]\nsource_type="git"\nsource="fixture"\nref="main"\n')
        pins = run("--candidate", head)
        self.assertTrue(pins.startswith(f"# Git SHA-256 {head}\n# Offline SHA-256 "))
        self.assertFalse(config.exists())
        config.parent.mkdir()
        policy = "schema_version = 1\n"
        for invalid in (pins.splitlines()[0] + "\n" + policy, "#offline sha256 bad\n" + policy,
                        pins * 2 + policy, policy + pins):
            config.write_text(invalid)
            run(error="fingerprint")
        config.write_text(pins + policy)
        report = run()
        self.assertIn("Verified marketplace", report)
        self.assertIn(pins, report)
        self.assertIn("session unverified", report)
        config.write_text(policy)
        self.assertIn(pins, run())
        skill = "skills/plan-implementation/SKILL.md"
        self.assertIn("Supplied skill path matches", run("--skill-path", launcher.parents[1] / skill))
        run("--skill-path", market / "plugins/reinsly" / skill, error="skill path")
        extra = launcher.parents[1] / "skills/__pycache__/SKILL.md"
        extra.parent.mkdir()
        extra.write_text("unverified")
        with self.subTest("unverified cached skill"):
            run("--skill-path", extra, error="reinsly cache")
        extra.unlink()
        module = launcher.parents[1] / "reinsly/install.py"
        original = module.read_bytes()
        module.write_bytes(original + b"\nraise SystemExit('stale verifier imported')\n")
        bytecode = py_compile.compile(str(module), doraise=True,
                                      invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
        module.write_bytes(original)
        with self.subTest("stale runtime bytecode"):
            self.assertFalse(trusted_launcher(str(launcher.resolve())))
        with self.subTest("installed bytecode"):
            run(error="cache")
        os.unlink(bytecode)
        self.assertTrue(trusted_launcher(str(launcher.resolve())))
        run("--candidate", head[:8], error="revision")
        stale = pins.rstrip() + "0\nschema_version = 1\n"
        config.write_text(stale)
        run(error="fingerprint")
        self.assertEqual(run("--candidate", head), pins)
        self.assertEqual(config.read_text(), stale)
        receipt = market / ".codex-marketplace-install.json"
        metadata = dict(source_type="git", source="fixture", revision=head, ref_name="main", sparse_paths=[])
        for field in ("revision", "source", "ref_name"):
            receipt.write_text(json.dumps({**metadata, field: "other"}))
            run("--candidate", head, error="receipt")
        receipt.write_text(json.dumps(metadata))
        self.assertEqual(run("--candidate", head), pins)
        (market / "extra").touch()
        run("--candidate", head, error="local changes")
        (market / "extra").unlink()
        receipt.unlink()
        config.write_text(policy)
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-qm", "marketplace update")
        head = git("rev-parse", "HEAD")
        pins = run("--candidate", head)
        self.assertIn(pins, run())
        self.assertEqual(config.read_text(), policy)
        market = market.rename(self.root / "local")
        registration.write_text(f'[marketplaces.reinsly]\nsource_type="local"\nsource={json.dumps(str(market))}\n')
        self.assertEqual(run("--candidate", head), pins)
        for name in ("reinsly", "reinsly-apple"):
            manifest = cache / name / version / "plugin.json"
            before = manifest.stat().st_mode
            manifest.chmod(before ^ 0o100)
            run(error=name + " cache")
            manifest.chmod(before)
        (market / "plugins/reinsly/plugin.json").write_text("{}")
        run("--candidate", head, error="local changes")

    def test_private_checkpoints_never_enter_payload_or_candidate(self):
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
        self.assertEqual(set(cases), {"SessionStart", "PreToolUse", "PostToolUse", "Stop"})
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
