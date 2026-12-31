"""Offline syntax checks for the repository's single-line workflow steps."""
from fnmatch import fnmatchcase
import re
import unittest

from common import ROOT


def action_refs(text):
    # The shipping review checks upstream freshness and any other YAML forms.
    for number, line in enumerate(text.splitlines(), 1):
        match = re.match(r"""^\s*(?:-\s+)?(?:uses|'uses'|"uses")\s*:\s*(.*)$""", line)
        if not match:
            continue
        value = re.split(r"\s+#", match[1], maxsplit=1)[0].strip()
        if len(value) >= 2 and value[0] in "'\"" and value[-1] == value[0]:
            value = value[1:-1]
        if value.startswith(("./", "docker://")):
            continue
        if "/.github/workflows/" in value.partition("@")[0] and not line.lstrip().startswith("-"):
            continue
        if not re.fullmatch(r"[^@\s/]+/[^@\s]+@v(?:0|[1-9][0-9]*)", value):
            raise ValueError(f"Line {number} requires an action with a stable major tag")
        yield value


class WorkflowActions(unittest.TestCase):
    def test_protected_pr_targets(self):
        workflow = (ROOT / ".github/workflows/validate.yml").read_text()
        # Check this workflow's inline branch list. These globs use only literals and **.
        match = re.search(r"(?m)^on:\n  pull_request:\n    branches: \[([^\n\]]+)\]$", workflow)
        self.assertIsNotNone(match)
        patterns = [item.strip().strip("'") for item in match[1].split(",")]
        self.assertCountEqual(patterns, ["main", "release", "release/**"])
        for branch in ("main", "release", "release/v1", "release/v1/hotfix"):
            self.assertTrue(any(fnmatchcase(branch, p) for p in patterns), branch)
        for branch in ("feature/release", "releases/v1", "release-candidate"):
            self.assertFalse(any(fnmatchcase(branch, p) for p in patterns), branch)

    def test_repository_actions(self):
        workflows = ROOT / ".github/workflows"
        for path in workflows.iterdir():
            if path.suffix in (".yaml", ".yml"):
                with self.subTest(workflow=path.name):
                    refs = list(action_refs(path.read_text()))
                    if path.name == "validate.yml":
                        self.assertTrue({"actions/checkout", "actions/setup-python"}
                                        <= {ref.split("@")[0] for ref in refs})

    def test_step_references(self):
        self.assertEqual(list(action_refs("""
          - uses: 'owner/repo/path@v12' # example
          - uses: ./local
          - uses: docker://image:1
          uses: owner/repo/.github/workflows/build.yml@main
        """)), ["owner/repo/path@v12"])
        for tag in ("main", "latest", "v1.2", "v1.2.3", "v2-beta", "v03", "a" * 40, ""):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                list(action_refs(f'    uses: "owner/action@{tag}"'))
