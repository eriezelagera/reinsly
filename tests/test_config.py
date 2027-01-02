import os
from unittest.mock import patch

from common import Sandbox
from reinsly.config import resolve, ConfigError


class Settings(Sandbox):
    def setUp(self):
        super().setUp()
        self.dir = self.root / ".reinsly"
        (self.dir / "profiles").mkdir(parents=True)
        self.file = self.dir / "config.toml"

    def test_harness_project_switch(self):
        for version in (1, 2):
            header = f"schema_version={version}\n"
            self.file.write_text(header)
            original = resolve(self.root)
            self.assertTrue(original.allows("inspect_batch"))
            self.file.write_text(header + "harness.enabled=true\nharness.exclude=[]")
            self.assertEqual(resolve(self.root).policy_digest(), original.policy_digest())
            self.file.write_text(header + 'harness.exclude=["inspect_batch","mdq"]')
            config = resolve(self.root)
            self.assertFalse(config.allows("inspect_batch"))
            self.assertTrue(config.allows("inspect_batch_extra"))
            self.assertNotEqual(config.policy_digest(), original.policy_digest())
            self.file.write_text(header + "harness.enabled=false")
            self.assertFalse(resolve(self.root).allows("rtk"))
            self.assertNotEqual(resolve(self.root).policy_digest(), original.policy_digest())

    def test_adopted_script_stems_must_be_excludable(self):
        for filename in ("check_build.py", "check-build.py", "a" * 64 + ".py",
                         "checkBuild.py", "check.build.py", "a" * 65 + ".py"):
            stem = (self.root / filename).stem
            self.file.write_text(f'schema_version=1\nharness.exclude=["{stem}"]')
            with self.subTest(filename=filename):
                if stem in ("check_build", "check-build", "a" * 64):
                    self.assertFalse(resolve(self.root).allows(stem))
                else:
                    with self.assertRaises(ConfigError):
                        resolve(self.root)

    def test_invalid_harness_settings_and_required_conflicts(self):
        required = 'tools.shell={mode="required",provider="rtk"}\n'
        for value in ('enabled=1', 'exclude="rtk"', 'exclude=["rtk","rtk"]',
                      'exclude=["../file"]', 'exclude=["*"]', 'exclude=[1]'):
            self.file.write_text("schema_version=1\nharness." + value)
            with self.subTest(value=value), self.assertRaises(ConfigError):
                resolve(self.root)
        for value in ('enabled=false', 'exclude=["rtk"]'):
            self.file.write_text("schema_version=2\n" + required + "harness." + value)
            with self.assertRaisesRegex(ConfigError, "required"):
                resolve(self.root)
        (self.dir / "profiles/locality.toml").write_text("harness.enabled=false")
        self.file.write_text('schema_version=1\nprofiles=["local/locality"]')
        with self.assertRaises(ConfigError):
            resolve(self.root)
        self.file.write_text("schema_version=1")
        with self.assertRaises(ConfigError):
            resolve(self.root, {"harness": {"exclude": ["rtk"]}})

    def test_checkpoint_location_is_optional_and_project_owned(self):
        key = "continuity.checkpoint_dir"
        self.assertIsNone(resolve(self.root).get(key))
        for folder in (".agents/local", ".git/example-checkpoints"):
            self.file.write_text(f'schema_version=1\ncontinuity.owner="none"\n{key}="{folder}"')
            config = resolve(self.root)
            self.assertEqual(config.get(key), folder)
            self.assertEqual(config.get("continuity.owner"), "none")
            self.assertFalse((self.root / folder).exists())
        with self.assertRaises(ConfigError):
            resolve(self.root, {"continuity": {"checkpoint_dir": "private"}})
        (self.dir / "profiles/locality.toml").write_text(f'{key}="private"')
        self.file.write_text('schema_version=1\nprofiles=["local/locality"]')
        with self.assertRaises(ConfigError):
            resolve(self.root)
        for bad in ("", ".", "../escape", "a/../b", "/tmp", "a//b", "a/", "~", "a\\b", "a/*", ".git"):
            self.file.write_text(f"schema_version=1\n{key}='{bad}'")
            with self.subTest(bad=bad), self.assertRaises(ConfigError):
                resolve(self.root)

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

    def test_settings_bounds_and_special_files(self):
        data = b'schema_version = 1\r\nhooks.session_start=false\n#'.ljust(65536)
        self.file.write_bytes(data)
        self.assertIs(resolve(self.root).get("hooks.session_start"), False)
        self.file.write_bytes(data + b" ")
        with self.assertRaises(ConfigError):
            resolve(self.root)
        self.file.unlink()
        os.mkfifo(self.file)
        with self.assertRaises(ConfigError):
            resolve(self.root)
        self.file.unlink()
        self.file.symlink_to("missing")
        with self.assertRaises(ConfigError):
            resolve(self.root)

    def test_schema_header_matches_toml(self):
        for header in ['schema_version=+1', 'schema_version=0x1', '"schema_version"=1',
                       'schema_version=1 # comment', ' schema_version = 1\t']:
            self.file.write_text(header + '\nhooks.session_start=false')
            self.assertIs(resolve(self.root).get("hooks.session_start"), False)
        for suffix in ['"schema_version"=1', '[schema_version]', 'schema_version.foo=1']:
            self.file.write_text('schema_version=1\n' + suffix)
            with self.assertRaises(ConfigError):
                resolve(self.root)

    def test_root_replacement_before_open(self):
        root = (self.root / "repo").resolve()
        (root / ".git").mkdir(parents=True)
        (root / "child").mkdir()
        original = os.open

        def swap(path, flags, **kwargs):
            if os.fspath(path) == os.fspath(root):
                root.rename(self.root / "old")
                (root / ".git").mkdir(parents=True)
                (root / "child").mkdir()
            return original(path, flags, **kwargs)

        with patch("os.open", swap), self.assertRaises(ConfigError):
            resolve(root / "child", discover=True)

    def test_cli_root_swap_during_personal_read(self):
        import io
        import tomllib
        from reinsly.cli import main
        root = self.root / "project"
        root.mkdir()
        personal = self.root / "personal.toml"
        personal.write_text("communication.summary=true")
        parse = tomllib.loads

        def swap(text):
            if text == "communication.summary=true":
                root.rename(self.root / "original")
                (root / ".reinsly").mkdir(parents=True)
                (root / ".reinsly/config.toml").write_text("schema_version=1\nhooks.session_start=false")
            return parse(text)

        args = ["--root", str(root), "--personal", str(personal), "explain", "hooks.session_start"]
        with patch("sys.stderr", new_callable=io.StringIO) as err, patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(main(args), 0)
            out.seek(0)
            out.truncate()
            with patch("tomllib.loads", swap):
                self.assertEqual(main(args), 3)
            self.assertIn("changed", err.getvalue())
            self.assertFalse(out.getvalue())

    def test_settings_change_during_open(self):
        original = os.open
        for action in ("grow", "replace", "link"):
            self.file.write_text('schema_version=1')

            def change(path, flags, **kwargs):
                if path == "config.toml":
                    saved = self.file.rename(self.dir / "saved")
                    if action == "link":
                        self.file.symlink_to(saved)
                    else:
                        self.file.write_text('schema_version=1' + (' ' * 65536 if action == "grow" else ''))
                return original(path, flags, **kwargs)

            with self.subTest(action=action), patch("os.open", change), self.assertRaises(ConfigError):
                resolve(self.root)
            self.file.unlink()

    def test_reject_multiply_linked_project_layers(self):
        self.file.write_text("schema_version=1\nhooks.session_start=false")
        alias = self.root / "other.toml"
        alias.hardlink_to(self.file)
        with self.assertRaises(ConfigError):
            resolve(self.root)
        alias.unlink()
        self.file.write_text('schema_version=1\nprofiles=["local/sample"]')
        local = self.dir / "profiles/sample.toml"
        local.write_text("hooks.session_start=false")
        alias.hardlink_to(local)
        with self.assertRaises(ConfigError):
            resolve(self.root)
        alias.unlink()
        with patch("reinsly.config.resolve_local", lambda result: alias.hardlink_to(local)), \
                self.assertRaises(ConfigError):
            resolve(self.root)

    def test_growth_during_read(self):
        import builtins
        self.file.write_text("schema_version=1")
        original = builtins.open

        def grow(fd, *args, **kwargs):
            if isinstance(fd, int):
                with self.file.open("ab") as stream:
                    stream.write(b" " * 65536)
            return original(fd, *args, **kwargs)

        with patch("builtins.open", grow), self.assertRaises(ConfigError):
            resolve(self.root)

    def test_directory_swap_between_layers(self):
        import tomllib
        self.file.write_text('schema_version=1\nprofiles=["local/a","local/b"]')
        for name in ("a", "b"):
            (self.dir / f"profiles/{name}.toml").write_text("communication.summary=true")
        original = tomllib.loads

        def swap(text):
            result = original(text)
            if text == "communication.summary=true" and self.file.exists():
                self.dir.rename(self.root / "old")
                (self.dir / "profiles").mkdir(parents=True)
                (self.dir / "profiles/b.toml").write_text("communication.summary=false")
            return result

        with patch("tomllib.loads", swap), self.assertRaises(ConfigError):
            resolve(self.root)

    def test_nearest_repository_and_explicit_root(self):
        (self.root / ".git").mkdir()
        child = self.root / "child"
        child.mkdir()
        self.file.write_text('schema_version=1\nhooks.session_start=false')
        self.assertTrue(resolve(child).get("hooks.session_start"))
        for cwd in [child, child / "missing"]:
            self.assertFalse(resolve(cwd, discover=True).get("hooks.session_start"))
        (child / ".git").mkdir()
        self.assertTrue(resolve(child, discover=True).get("hooks.session_start"))

    def test_physical_discovery_matches_pathlib(self):
        from reinsly.profiles import project_root
        child = self.root / "repo" / "child"
        child.mkdir(parents=True)
        (child.parent / ".git").write_text("fixture")
        alias = self.root / "alias"
        alias.symlink_to(child)
        for path in (child, alias, alias / "..", alias / "missing", self.root):
            physical = path.resolve()
            expected = next((p for p in (physical, *physical.parents) if (p / ".git").exists()), physical)
            self.assertEqual(project_root(path), expected)
            self.assertEqual(resolve(path, discover=True).root, expected)

    def test_recheck_bindings_after_layer_reads(self):
        from reinsly import config
        for change in ("create", "replace", "parent", "profile", "directory", "edit"):
            folder = self.root / change / ".reinsly"
            profiles = folder / "profiles"
            profiles.mkdir(parents=True)
            settings = folder / "config.toml"
            local = profiles / "sample.toml"
            local.write_text("communication.summary=true")
            if change != "create":
                settings.write_text('schema_version=1\nprofiles=["local/sample"]')

            def mutate(result):
                if change == "create":
                    settings.write_text("schema_version=1")
                elif change == "edit":
                    local.write_text("communication.summary=false")
                else:
                    target = dict(replace=settings, parent=folder, profile=local, directory=profiles)[change]
                    target.rename(target.with_name("old"))
                    target.mkdir() if change in ("parent", "directory") else target.write_text("")

            with self.subTest(change=change), patch.object(config, "resolve_local", mutate), \
                    self.assertRaises(ConfigError):
                resolve(folder.parent)

    def test_invalid(self):
        (self.dir / "profiles/nested.toml").write_text('profiles=["local/nested"]')
        (self.dir / "profiles/link.toml").symlink_to(self.file)
        for entry in ['a=b','schema_version=3','unknown=true','profiles=["default"]',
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

    def test_cleanup_project_only(self):
        original = resolve(self.root).policy_digest()
        for mode in ("off", "advisory", "required"):
            self.file.write_text(f'schema_version=1\n[cleanup]\nmode="{mode}"\nretain=["release_log"]')
            config = resolve(self.root)
            self.assertEqual(mode, config.get("cleanup.mode"))
            self.assertNotEqual(original, config.policy_digest())
        for bad in ('mode="auto"', 'retain=["../path"]', 'manual=["process","process"]',
                    'retain=["rm"]', 'script="x"', 'manual=[false]'):
            self.file.write_text("schema_version=1\n[cleanup]\n" + bad)
            with self.assertRaises(ConfigError):
                resolve(self.root)
        (self.dir / "profiles/local.toml").write_text('cleanup.mode="off"')
        self.file.write_text('schema_version=1\nprofiles=["local/local"]')
        with self.assertRaises(ConfigError):
            resolve(self.root)
        self.file.unlink()
        with self.assertRaises(ConfigError):
            resolve(self.root, {"cleanup": {"manual": []}})
