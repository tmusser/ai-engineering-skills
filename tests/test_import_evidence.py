from __future__ import annotations

import json
import os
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
class EvidenceImportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        self.repo.mkdir()
        self.capture_path = Path(tmp.name) / "capture.json"
        self.verify = self.repo / "VERIFY.md"
        self.verify.write_text("# Verify\n\nStatus: REVIEW_REQUIRED\n", encoding="utf-8")
        self.source = self.repo / "source.txt"
        self.source.write_text("original", encoding="utf-8")
        self.git("init", "-q")
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True)

    def aes(self, *args):
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "aes.py"), *map(str, args)],
            cwd=self.repo, capture_output=True, text=True, timeout=30,
        )

    def capture(self, check="AC-1", code=0, *options):
        result = self.aes("capture", "--criterion", check, *options,
                          "--", sys.executable, "-c", f"raise SystemExit({code})")
        self.assertEqual(result.returncode, code, result.stderr)
        self.capture_path.write_text(result.stdout, encoding="utf-8")
        return json.loads(result.stdout)

    def import_evidence(self, *options):
        return self.aes("import-evidence", self.capture_path, *options)

    def rejected(self, *options):
        before = self.verify.read_bytes()
        result = self.import_evidence("--apply", *options)
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("REVIEW_REQUIRED", result.stderr)
        self.assertEqual(self.verify.read_bytes(), before)
        return result

    def test_preview_then_apply_preserves_prose_status_and_mode(self):
        self.verify.chmod(0o640)
        payload = self.capture()
        before = self.verify.read_bytes()
        preview = self.import_evidence()
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertIn("PREVIEW", preview.stdout)
        self.assertIn("AC-1", preview.stdout)
        self.assertEqual(self.verify.read_bytes(), before)
        applied = self.import_evidence("--apply")
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertTrue(self.verify.read_bytes().startswith(before))
        self.assertEqual(parse_structured_evidence(self.verify.read_text()).checks,
                         tuple(payload["checks"]))
        self.assertIn("Status: REVIEW_REQUIRED", self.verify.read_text())
        if os.name != "nt":
            self.assertEqual(self.verify.stat().st_mode & 0o777, 0o640)

    def test_append_preserves_existing_record_and_following_section(self):
        first = self.capture()
        self.assertEqual(self.import_evidence("--apply").returncode, 0)
        with self.verify.open("a") as out:
            out.write("\n## Other evidence\n\nKeep this prose.\n")
        second = self.capture("AC-2", 7)
        result = self.import_evidence("--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        text = self.verify.read_text()
        self.assertTrue(text.endswith("## Other evidence\n\nKeep this prose.\n"))
        parsed = parse_structured_evidence(text)
        self.assertEqual(parsed.errors, ())
        self.assertEqual(parsed.checks, tuple(first["checks"] + second["checks"]))
        self.assertEqual(parsed.checks[-1]["status"], "FAIL")

    def test_stale_tracked_staged_untracked_and_head(self):
        for change in ("tracked", "staged", "untracked", "head"):
            with self.subTest(change=change):
                self.capture()
                if change == "tracked":
                    self.source.write_text("changed")
                elif change == "staged":
                    self.source.write_text("changed")
                    self.git("add", "source.txt")
                elif change == "untracked":
                    (self.repo / "new.txt").write_text("changed")
                else:
                    self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                             "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-qm", "moved")
                self.assertIn("anchors", self.rejected().stderr)
                self.git("reset", "--hard", "HEAD")
                (self.repo / "new.txt").unlink(missing_ok=True)

    def test_fresh_input_cannot_silently_carry_forward_stale_capture(self):
        self.capture()
        self.assertEqual(self.import_evidence("--apply").returncode, 0)
        self.source.write_text("changed")
        self.capture("AC-2")
        self.assertIn("existing capture AC-1", self.rejected().stderr)

    def test_duplicate_id_even_identical_is_refused(self):
        self.capture()
        self.assertEqual(self.import_evidence("--apply").returncode, 0)
        self.assertIn("duplicate", self.rejected().stderr)

    def test_malformed_existing_section_and_duplicate_sections_refused(self):
        self.capture()
        for body in (
            "## Structured verification evidence\n```json\n{}\n```\n",
            "## Structured verification evidence\n\n## Machine-readable evidence\n",
            "```md\n## Structured verification evidence\n```\n",
        ):
            self.verify.write_text(body)
            self.rejected()

    def test_malformed_capture_wrong_path_and_contradictory_status(self):
        original = self.capture()
        for mutate in (
            lambda p: p["checks"][0].update(evidence="not captured"),
            lambda p: p["checks"][0].update(status="FAIL"),
            lambda p: p["checks"][0].update(evidence=p["checks"][0]["evidence"].replace(
                "excluded_verify_path=VERIFY.md", "excluded_verify_path=OTHER.md")),
            lambda p: p.update(schema_version=True),
            lambda p: p["checks"].append(p["checks"][0]),
        ):
            with self.subTest(mutate=mutate):
                payload = json.loads(json.dumps(original))
                mutate(payload)
                self.capture_path.write_text(json.dumps(payload))
                self.rejected()
        self.capture_path.write_text('{"schema_version":1,"schema_version":1,"checks":[]}')
        self.rejected()

    def test_custom_path_and_symlink_exclusion(self):
        custom = self.repo / "custom.md"
        custom.write_text("# Custom\n")
        self.capture("AC-1", 0, "--verify", "custom.md")
        self.rejected()
        result = self.import_evidence("--verify", "custom.md", "--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("AC-1", custom.read_text())
        if hasattr(os, "symlink") and os.name != "nt":
            (self.repo / "link.md").symlink_to(custom)
            self.rejected("--verify", "link.md")
        self.rejected("--verify", ".git/config")

    def test_capture_with_workspace_change_rejected(self):
        result = self.aes("capture", "--check", "changed", "--", sys.executable, "-c",
                          "from pathlib import Path; Path('source.txt').write_text('new')")
        self.assertEqual(result.returncode, 3)
        self.capture_path.write_text(result.stdout)
        self.rejected()

    def test_crlf_preserved(self):
        self.verify.write_bytes(b"# Verify\r\n\r\nStatus: REVIEW_REQUIRED\r\n")
        self.capture()
        result = self.import_evidence("--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(b"\n", self.verify.read_bytes().replace(b"\r\n", b""))


if __name__ == "__main__":
    unittest.main()
