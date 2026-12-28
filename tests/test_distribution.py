import shutil
from common import CORE, Sandbox
from host_probe import identity, benchmark


class Distribution(Sandbox):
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
            stage(source, copy, "1.0.1", alternate=True)
            self.assertNotEqual(identity(copy)["references/boundaries.md"],
                                identity(source)["references/boundaries.md"])
            stage(source, copy, "1.0.0", alternate=False)
            self.assertEqual(identity(copy), identity(source))

