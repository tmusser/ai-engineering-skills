import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

AES = Path(__file__).resolve().parents[1] / "scripts" / "aes.py"


class ChangedMemoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def context(self, *args):
        return subprocess.run([sys.executable, str(AES), "context", *args],
                              cwd=self.root, capture_output=True, text=True)

    def test_missing_git_is_an_error(self):
        result = self.context("--changed")
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("Traceback", result.stderr)

    def test_local_guidance(self):
        self.git("init")
        (self.root / "old").write_text("original")
        (self.root / "DECISIONS.md").write_text(
            "## D1: Keep order\n- Status: ACTIVE\n- Applies to: old, new\n"
            "- Consequences: Preserve headers\n"
            "## D2: Retired\n- Status: SUPERSEDED\n- Applies to: old\n"
            "## D3: Boundary\n- Status: ACTIVE\n- Applies to: sr/**\n"
            "## D4: Global\n- Status: ACTIVE\n"
        )
        (self.root / "GOTCHAS.md").write_text(
            "## G1 - Revisions\n- Status: active\n- Applies to: src/**\n"
            "- Safe path: Check dates\n"
            "## G2 - Fixed\n- Status: resolved\n- Applies to: old\n"
            "~~~\n## G3 - Example\n- Status: active\n- Applies to: old\n~~~\n"
        )
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-m", "base")
        self.assertIn("No matching", self.context("--changed").stdout)
        self.git("mv", "old", "new")
        (self.root / "src").mkdir()
        (self.root / "src/a b").touch()
        result = self.context("--changed")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("Preserve headers"), 1)
        self.assertIn("DECISIONS.md:1", result.stdout)
        self.assertIn("src/a b", result.stdout)
        self.assertIn("Check dates", result.stdout)
        for label in ("Retired", "Boundary", "Global", "Fixed", "Example"):
            self.assertNotIn(label, result.stdout)
        self.assertIn("Check dates", self.context("--changed", "review").stdout)
        self.assertNotIn("Path-matched", self.context("--root", ".", "review").stdout)
