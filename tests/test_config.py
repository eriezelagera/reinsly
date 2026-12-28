from common import Sandbox
from reinsly.config import resolve, ConfigError


class Settings(Sandbox):
    def setUp(self):
        super().setUp()
        self.dir = self.root / ".reinsly"
        (self.dir / "profiles").mkdir(parents=True)
        self.file = self.dir / "config.toml"

    def test_defaults_and_layers(self):
        self.assertEqual(resolve(self.root).get("hooks.stop"), False)
        (self.dir / "profiles/apple.toml").write_text(
            'tools.semantic.fallback=["ast-grep"]\ncommunication.summary=true')
        self.file.write_text('schema_version=1\nprofiles=["strict","apple","local/apple"]\n'
                            'communication.summary=false\ntools.semantic.fallback=["text-search"]')
        result = resolve(self.root, {"communication": {"summary": False}})
        self.assertEqual(result.get("tools.semantic.fallback"), ["text-search"])
        self.assertEqual(result.get("tools.apple_build.provider"), "mobilebuildmcp")
        self.assertEqual(result.get("enforcement.validation"), "required")
        self.assertEqual([step["source"] for step in result.history["communication.summary"]],
                         ["default", "personal", "local/apple", "project"])

    def test_invalid(self):
        (self.dir / "profiles/nested.toml").write_text('profiles=["local/nested"]')
        (self.dir / "profiles/link.toml").symlink_to(self.file)
        for entry in ['a=b','schema_version=2','unknown=true','profiles=["default"]',
                      'profiles=["strict","strict"]','profiles=["missing"]','profiles=["local/link"]',
                      'profiles=["local/../escape"]','profiles=["local/nested"]','hooks.stop="yes"',
                      'schema_version=true','tools.shell.mode="preferred"','hooks.stop=true',
                      'tools.shell.provider="/bin/sh"','tools.shell.fallback="shell"',
                      'policy.required_capabilities=["shell"]\ntools.shell.mode="disabled"']:
            with self.subTest(entry=entry), self.assertRaises(ConfigError):
                self.file.write_text(('' if entry.startswith('schema') else 'schema_version=1\n') + entry)
                resolve(self.root)
        self.file.unlink()
        with self.assertRaises(ConfigError):
            resolve(self.root, {"hooks": {"stop": False}})
