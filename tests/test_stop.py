"""Exercise the isolated entry point with disposable Git workspaces."""
import json
import os
import subprocess
import sys

from common import CORE, Sandbox


class Stop(Sandbox):
    def setUp(self):
        super().setUp()
        self.git("init", "-q")
        (self.root / ".reinsly").mkdir()
        self.config = self.root / ".reinsly/config.toml"
        self.settings = ('schema_version=2\nhooks.stop=true\n'
                         'hooks.validation.whitespace=true\nhooks.validation.structured_files=true')
        self.config.write_text(self.settings)

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def stop(self, active=False):
        payload = dict(hook_event_name="Stop", cwd=str(self.root), session_id="test",
                       stop_hook_active=active)
        result = subprocess.run([sys.executable, "-ISB", CORE / "reinsly/hook_entry.py"],
                                cwd=self.root, input=json.dumps(payload), check=True,
                                text=True, capture_output=True, timeout=1)
        self.assertFalse(result.stderr)
        return json.loads(result.stdout or "{}")

    def test_whitespace_staged_and_unstaged(self):
        path = self.root / "example"
        path.write_text("ok\n")
        self.git("add", "example")
        self.assertFalse(self.stop())
        path.write_text("space \n")
        self.assertIn("whitespace", self.stop()["systemMessage"])
        self.git("add", "example")
        path.write_text("ok\n")
        self.assertIn("whitespace", self.stop()["systemMessage"])

    def test_only_one_corrective_request(self):
        path = self.root / "sensitive.json"
        path.write_text("not-json")
        self.assertIn("systemMessage", self.stop())
        self.config.write_text(self.settings + "\nhooks.validation.retry=true")
        first = self.stop()
        self.assertEqual(first["decision"], "block")
        self.assertNotIn("sensitive", str(first))
        self.assertNotIn("decision", self.stop(True))
        self.assertNotIn("decision", self.stop(None))
        self.git("add", path.name)
        path.write_text("{}")
        self.assertEqual(self.stop()["decision"], "block")
        self.git("add", path.name)
        self.assertFalse(self.stop())

    def test_catalog_selected_and_parent_veto(self):
        (self.root / "App.xcstrings").write_text("{")
        self.assertFalse(self.stop())
        self.config.write_text('profiles=["apple"]\n' + self.settings + "\nhooks.validation.catalogs=true")
        self.assertIn("systemMessage", self.stop())
        self.config.write_text(self.config.read_text().replace("stop=true", "stop=false"))
        self.assertFalse(self.stop())

    def test_bare_cr_is_invalid_in_both_toml_passes(self):
        (self.root / "data.toml").write_bytes(b"a=1\rb=2")
        self.assertIn("syntax", self.stop()["systemMessage"])
        self.git("add", "data.toml")
        self.assertIn("syntax", self.stop()["systemMessage"])

    def test_invalid_json_constant_and_staged_link(self):
        (self.root / "sample.json").write_text("[NaN,Infinity]")
        self.assertIn("syntax", self.stop()["systemMessage"])
        self.config.write_text(self.settings + "\nhooks.validation.retry=true")
        (self.root / "alias.json").symlink_to("sample.json")
        self.git("add", "alias.json")
        self.assertIn("incomplete", self.stop()["systemMessage"])

    def test_filter_and_link_are_incomplete(self):
        self.config.write_text(self.settings + "\nhooks.validation.retry=true")
        (self.root / "unsafe.json").symlink_to(self.config)
        self.assertIn("incomplete", self.stop()["systemMessage"])
        (self.root / ".gitattributes").write_text("*.txt filter=unsafe\n")
        (self.root / "a.txt").write_text("test")
        self.git("add", "a.txt")
        self.git("config", "filter.unsafe.clean", "touch ran")
        (self.root / "a.txt").write_text("changed")
        self.assertIn("incomplete", self.stop()["systemMessage"])
        self.assertFalse((self.root / "ran").exists())
