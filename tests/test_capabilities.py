import copy
from dataclasses import asdict, replace

from common import Sandbox
from reinsly.capabilities import select, Observation, adapters
from reinsly.config import resolve, ConfigError
from reinsly.doctor import diagnose
from reinsly.validation import project_report


class Routes(Sandbox):
    def setUp(self):
        super().setUp()
        self.dir = self.root / ".reinsly"
        self.dir.mkdir()

    def policy(self, data=""):
        (self.dir / "config.toml").write_text("schema_version=1\n" + data)
        return resolve(self.root)

    def test_compatibility(self):
        self.assertEqual(len(adapters()), 5)
        for observed in [Observation("available", operations=()), Observation("operational", aligned=False)]:
            route = select("semantic", self.policy(), {"serena": observed})
            self.assertIsNone(route.provider)
        route = select("semantic", self.policy(), {"serena": Observation("operational")})
        self.assertEqual(route.provider, "serena")

    def test_harness_filters_primary_fallback_and_local_inventory(self):
        policy = self.policy('harness.exclude=["serena","ast-grep","team-linter"]\n'
                             'tools.semantic.fallback=["ast-grep","text-search"]\n'
                             'tools.local_lint={mode="auto",provider="team-linter",operations=["lint"]}')
        obs = {name: Observation("available", ("lint",))
               for name in ("serena", "ast-grep", "text-search", "team-linter")}
        route = select("semantic", policy, obs)
        self.assertEqual((route.provider, route.alternatives), ("text-search", ("text-search",)))
        report = diagnose("local_lint", obs, config=policy)
        self.assertEqual(report["status"], "SKIPPED")
        self.assertEqual(report["checks"][0]["source"], "policy")
        off = self.policy("harness.enabled=false")
        for cap in off.capabilities:
            self.assertEqual(select(cap, off, obs).status, "skipped")
        disabled = self.policy('harness.enabled=true\ntools.semantic.mode="disabled"')
        self.assertEqual(select("semantic", disabled, obs).status, "skipped")

    def test_required_operations_across_consumers(self):
        contracts = {
            "apple_build": ("mobilebuildmcp", ("session_show_defaults",)),
            "semantic": ("serena", ("serena_repl",)),
            "shell": ("rtk", ("rtk",)),
            "markdown": ("mdq", ("mdq",)),
            "context": ("context-mode", ("ctx_index", "ctx_search")),
        }
        for cap, (provider, ops) in contracts.items():
            config = self.policy(f'[tools.{cap}]\nmode="required"\nprovider="{provider}"')
            matching = Observation("operational", ops, True)
            for case, proof, ready in [
                ("missing", {}, False),
                ("omitted", {provider: Observation("operational", aligned=True)}, False),
                ("empty", {provider: Observation("operational", (), True)}, False),
                ("wrong", {provider: Observation("operational", ("other",), True)}, False),
                ("duplicate", {provider: Observation("operational", ops + ops, True)}, False),
                ("inventory", {provider: Observation("available", ops, True)}, False),
                ("implicit alignment", {provider: Observation("operational", ops)}, cap != "apple_build"),
                ("misaligned", {provider: Observation("operational", ops, False)}, False),
                ("nonboolean alignment", {provider: Observation("operational", ops, 1)}, False),
                ("wrong provider", {"unrelated": matching}, False),
                ("matching", {provider: matching}, True),
                ("superset", {provider: Observation("operational", ops + ("extra",), True)}, True),
            ]:
                with self.subTest(cap=cap, case=case):
                    route = select(cap, config, proof)
                    self.assertEqual(route.status == "operational", ready)
                    report = project_report(config, None, None, observations=proof)
                    self.assertEqual(report["status"], "PASS" if ready else "BLOCKED")
                    health = diagnose(cap, proof, config=config)
                    self.assertEqual(health["status"], "READY" if ready else "BLOCKED")

    def test_copy_preserves_alignment_and_legacy_discovery(self):
        for cap, provider, operation in [("apple_build", "mobilebuildmcp", "session_show_defaults"),
                                         ("semantic", "serena", "serena_repl")]:
            config = self.policy(f'[tools.{cap}]\nmode="required"\nprovider="{provider}"')
            implicit = Observation("operational", (operation,))
            explicit = Observation("operational", (operation,), aligned=True)
            for obs, ready in [(implicit, cap == "semantic"), (explicit, True)]:
                for clone in (copy.copy(obs), copy.deepcopy(obs), replace(obs), Observation(**asdict(obs))):
                    with self.subTest(cap=cap, ready=ready):
                        self.assertIs(clone.aligned, True)
                        self.assertEqual(select(cap, config, {provider: clone}).status == "operational", ready)
        discovered = copy.deepcopy(Observation("available"))
        self.assertEqual(select("semantic", self.policy(), {"serena": discovered}).status, "available")

    def test_optional_context_operations(self):
        required = ("ctx_index", "ctx_search")
        policy = self.policy('tools.context.provider="private"\ntools.context.mode="required"')
        for extra in [(), ("ctx_execute",), ("ctx_resume", "ctx_batch", "ctx_stats")]:
            obs = {"private": Observation("available", required + extra + ("unrelated",))}
            route = select("context", policy, obs)
            self.assertEqual(route.provider, "private")
            self.assertEqual(set(route.optional_operations), set(extra))
            self.assertEqual(route.status, "available")
        for obs in [Observation("available", ("ctx_execute",)), Observation("available", required, False)]:
            self.assertIsNone(select("context", policy, {"private": obs}).provider)

    def test_context_operation_restrictions(self):
        obs = {"context-mode": Observation("operational", ("ctx_index", "ctx_search", "ctx_resume",
                                                          "ctx_stats", "ctx_batch", "ctx_execute"))}
        for options, expected in [('tools.context.optional_operations=[]', ()),
                                  ('tools.context.optional_operations=["ctx_stats"]', ("ctx_stats",)),
                                  ('tools.context.mode="disabled"', ())]:
            self.assertEqual(select("context", self.policy(options), obs).optional_operations, expected)
        self.assertEqual(select("context", self.policy(), {"context-mode": Observation("available")})
                         .optional_operations, ())
        with self.assertRaises(ConfigError):
            self.policy('tools.context.optional_operations=["ctx_purge"]')

    def test_scoped(self):
        obs = {"context-mode": Observation("operational")}
        for mode in ("preferred", "required", "disabled"):
            policy = self.policy(f'[tools.context]\nmode="{mode}"\nprovider="isolated"')
            self.assertIsNone(select("context", policy, obs).provider)

    def test_fallback(self):
        for mode in ("preferred", "required"):
            policy = self.policy('[tools.semantic]\nprovider="serena"\n'
                                 f'mode="{mode}"\nfallback=["text-search"]')
            route = select("semantic", policy, {"text-search": Observation("available")})
            self.assertEqual(route.provider, "text-search" if mode == "preferred" else None)
            if route.provider:
                self.assertIn("candidate", route.reason)

    def test_provider_cannot_impersonate_other_capability(self):
        policy = self.policy('tools.semantic.mode="required"\ntools.semantic.provider="rtk"')
        self.assertIsNone(select("semantic", policy, {"rtk": Observation("operational")}).provider)
        policy = self.policy('tools.context.mode="required"\ntools.context.provider="private"')
        for operations in [None, ("ctx_index",)]:
            route = select("context", policy, {"private": Observation("operational", operations)})
            self.assertIsNone(route.provider)
        ok = Observation("operational", ("ctx_search", "ctx_index"))
        self.assertEqual(select("context", policy, {"private": ok}).provider, "private")

