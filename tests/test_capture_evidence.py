from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from verification_evidence import parse_structured_evidence


@unittest.skipUnless(shutil.which("git"), "git required")
class CommandCaptureTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name)
        self.git("init", "-q")
        (self.repo / "tracked.txt").write_text("original", encoding="utf-8")
        self.git("add", "tracked.txt")
        self.git("-c", "user.name=Capture Test", "-c", "user.email=capture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True)

    def capture(self, *args, cwd=None):
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "aes.py"), "capture", *args],
            cwd=cwd or self.repo, capture_output=True, text=True, timeout=30,
        )

    def record(self, result):
        payload = json.loads(result.stdout)
        parsed = parse_structured_evidence(
            "## Structured verification evidence\n\n```json\n" + result.stdout + "```\n"
        )
        self.assertTrue(parsed.present)
        self.assertEqual(parsed.errors, ())
        self.assertEqual(len(parsed.checks), 1)
        self.assertEqual(payload["schema_version"], 1)
        return parsed.checks[0]

    def test_success_hashes_binary_merged_output_without_exposing_it(self):
        raw = b"private-output\xff\n" * 10000
        result = self.capture("--criterion", "AC-2", "--", sys.executable, "-c",
                              "import os; os.write(1, b'private-output\\xff\\n' * 10000)")
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.record(result)
        self.assertEqual(record["status"], "PASS")
        self.assertEqual(record["check"], "AC-2")
        self.assertEqual(record["acceptance_criterion"], "AC-2")
        self.assertIn(hashlib.sha256(raw).hexdigest(), record["evidence"])
        self.assertIn(f"bytes={len(raw)}", record["evidence"])
        self.assertIn("duration_ms=", record["evidence"])
        self.assertEqual(record["commit"], self.git("rev-parse", "HEAD").stdout.decode().strip())
        self.assertNotIn("private-output", record["evidence"])
        self.assertEqual(result.stderr, "")

    def test_failure_keeps_actual_exit_code_and_hashes_stderr(self):
        result = self.capture("--check", "negative", "--", sys.executable, "-c",
                              "import os, sys; os.write(2, b'failure'); sys.exit(7)")
        self.assertEqual(result.returncode, 7)
        record = self.record(result)
        self.assertEqual(record["status"], "FAIL")
        self.assertEqual(record["exit_code"], 7)
        self.assertIn(hashlib.sha256(b"failure").hexdigest(), record["evidence"])

    def test_zero_exit_with_workspace_change_requires_review(self):
        for filename in ("tracked.txt", "new.txt"):
            with self.subTest(filename=filename):
                result = self.capture("--check", "mutating", "--", sys.executable, "-c",
                                      "from pathlib import Path; Path(__import__('sys').argv[1]).write_text('changed')",
                                      filename)
                self.assertEqual(result.returncode, 3)
                record = self.record(result)
                self.assertEqual(record["status"], "REVIEW_REQUIRED")
                self.assertEqual(record["exit_code"], 0)
                self.assertIn("Workspace changed", record["remaining_uncertainty"])

    def test_verify_artifact_is_excluded_like_existing_freshness_contract(self):
        result = self.capture("--check", "verify-edit", "--", sys.executable, "-c",
                              "from pathlib import Path; Path('VERIFY.md').write_text('review me')")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.record(result)["status"], "PASS")

    def test_inherits_caller_cwd_and_preserves_literal_argv(self):
        nested = self.repo / "nested"
        nested.mkdir()
        literal = "a b; echo $(not-a-command)"
        result = self.capture("--check", "literal", "--", sys.executable, "-c",
                              "import os, sys; assert os.path.basename(os.getcwd()) == 'nested'; "
                              "assert sys.argv[1] == 'a b; echo $(not-a-command)'",
                              literal, cwd=nested)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.record(result)["status"], "PASS")

    def test_launch_failure_has_no_evidence(self):
        result = self.capture("--check", "missing", "--", str(self.repo / "no-such-executable"))
        self.assertEqual(result.returncode, 127)
        self.assertEqual(result.stdout, "")

    def test_invalid_options_do_not_launch_command(self):
        command = (sys.executable, "-c", "from pathlib import Path; Path('sentinel').touch()")
        for options in ((), ("--criterion", "AC-0"), ("--check", "_TBD_"),
                        ("--check", "glob", "--verify", "*")):
            with self.subTest(options=options):
                result = self.capture(*options, "--", *command)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertFalse((self.repo / "sentinel").exists())
        result = self.capture("--check", "missing-command", "--")
        self.assertEqual(result.returncode, 2)

    def test_non_repository_does_not_execute(self):
        with tempfile.TemporaryDirectory() as outside:
            result = self.capture("--check", "outside", "--", sys.executable, "-c",
                                  "from pathlib import Path; Path('sentinel').touch()", cwd=outside)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertFalse((Path(outside) / "sentinel").exists())


if __name__ == "__main__":
    unittest.main()
