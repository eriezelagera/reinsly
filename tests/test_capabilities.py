from common import Sandbox
from reinsly.capabilities import select, Observation, adapters
from reinsly.config import resolve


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

