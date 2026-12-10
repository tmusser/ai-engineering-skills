from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_scope_gate import Repo, ROOT, run, write_scope


class ScopeBaselineTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.close)
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        self.baseline = Path(outside.name) / "scope.json"
        self.root = self.repo.root
        self.guide = self.root / "docs/guide.md"
        self.parser = self.root / "src/parser.py"

    def scope(self, *args, base="HEAD"):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/aes.py"), "scope", "--root", str(self.root),
             "--base", base, "--format", "json", *map(str, args)],
            capture_output=True, text=True, timeout=30,
        )
        return result.returncode, json.loads(result.stdout)

    def capture(self):
        code, report = self.scope("--capture-baseline", self.baseline)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["status"], "PASS")
        return report

    def check(self, code, status):
        before = self.baseline.read_bytes()
        rc, report = self.scope("--baseline", self.baseline)
        self.assertEqual((rc, report["status"]), (code, status), report)
        self.assertEqual(self.baseline.read_bytes(), before)
        return report

    def test_unchanged_user_edits_excluded_but_new_scope_violation_detected(self):
        self.guide.write_text("# User edits\n")
        self.capture()
        self.parser.write_text("VALUE = 2\n")
        report = self.check(0, "PASS")
        self.assertEqual(report["baseline_comparison"]["preexisting_unchanged"], ["docs/guide.md"])
        self.assertEqual(report["baseline_comparison"]["new_changes"], ["src/parser.py"])
        self.assertEqual([x["path"] for x in report["changed_files"]], ["src/parser.py"])
        self.guide.write_text("# User edits\n# Agent changes\n")
        report = self.check(1, "FAIL")
        self.assertIn("docs/guide.md", report["baseline_comparison"]["modified_preexisting"])
        self.assertTrue(any("read-only" in x for x in report["failures"]))
        self.assertEqual(self.guide.read_text(), "# User edits\n# Agent changes\n")

    def test_touching_in_scope_user_edits_requires_reconciliation(self):
        self.parser.write_text("VALUE = 9\n")
        self.capture()
        self.parser.write_text("VALUE = 10\n")
        report = self.check(2, "REVIEW_REQUIRED")
        self.assertIn("src/parser.py", report["baseline_comparison"]["modified_preexisting"])
        self.assertTrue(any("ownership" in x for x in report["review_required"]))

    def test_restoring_dirty_file_to_head_is_still_a_write(self):
        original = self.guide.read_bytes()
        self.guide.write_text("user changes")
        self.capture()
        self.guide.write_bytes(original)
        self.check(1, "FAIL")

    def test_index_only_changes_and_staging_preexisting_untracked(self):
        self.guide.write_text("staged user change")
        run("git", "add", "docs/guide.md", cwd=self.root)
        self.guide.write_text("unstaged user change")
        extra = self.root / "src/extra.py"
        extra.write_text("user untracked")
        self.capture()
        self.check(0, "PASS")
        run("git", "add", "src/extra.py", cwd=self.root)
        self.check(2, "REVIEW_REQUIRED")
        run("git", "add", "docs/guide.md", cwd=self.root)
        self.check(1, "FAIL")

    def test_staged_deletion_and_recreation(self):
        run("git", "rm", "docs/guide.md", cwd=self.root)
        self.capture()
        self.check(0, "PASS")
        self.guide.parent.mkdir(exist_ok=True)
        self.guide.write_text("recreated")
        self.check(1, "FAIL")

    def test_budget_and_review_triggers_apply_to_session_delta(self):
        write_scope(self.root, max_files=1, review=("tests changed",))
        self.guide.write_text("user")
        self.capture()
        (self.root / "tests/test_parser.py").write_text("changed")
        self.check(2, "REVIEW_REQUIRED")
        self.parser.write_text("changed")
        report = self.check(1, "FAIL")
        self.assertTrue(any("budget exceeded" in x for x in report["failures"]))

    def test_deletion_and_possible_rename_policy(self):
        write_scope(self.root, renames=False, deletions=False)
        self.capture()
        run("git", "mv", "src/parser.py", "src/reader.py", cwd=self.root)
        report = self.check(1, "FAIL")
        self.assertTrue(any("deletion" in x for x in report["failures"]))
        self.assertTrue(any("possible rename" in x for x in report["review_required"]))

    def test_rename_ambiguity_without_deletion_prohibition_requires_review(self):
        write_scope(self.root, renames=False, deletions=True)
        self.capture()
        run("git", "mv", "src/parser.py", "src/reader.py", cwd=self.root)
        report = self.check(2, "REVIEW_REQUIRED")
        self.assertTrue(any("possible rename" in x for x in report["review_required"]))

    def test_frozen_scope_and_head_cannot_change(self):
        self.capture()
        write_scope(self.root, allowed=("src/**", "docs/**"))
        self.check(2, "REVIEW_REQUIRED")
        run("git", "checkout", "--", "SCOPE.md", cwd=self.root)
        run("git", "commit", "--allow-empty", "-qm", "new HEAD", cwd=self.root)
        self.check(2, "REVIEW_REQUIRED")

    def test_capture_is_exclusive_outside_repo_and_requires_head(self):
        self.capture()
        before = self.baseline.read_bytes()
        self.assertEqual(self.scope("--capture-baseline", self.baseline)[0], 2)
        self.assertEqual(self.baseline.read_bytes(), before)
        self.assertEqual(self.scope("--capture-baseline", self.root / "baseline.json")[0], 2)
        self.assertFalse((self.root / "baseline.json").exists())
        run("git", "commit", "--allow-empty", "-qm", "new HEAD", cwd=self.root)
        self.assertEqual(self.scope("--capture-baseline", self.baseline.with_name("old.json"), base=self.repo.base)[0], 2)

    def test_tampered_missing_or_other_worktree_baseline_rejected(self):
        self.assertEqual(self.scope("--baseline", self.baseline)[0], 2)
        self.capture()
        raw = self.baseline.read_bytes()
        other = Repo()
        self.addCleanup(other.close)
        old_root = self.root
        self.root = other.root
        self.check(2, "REVIEW_REQUIRED")
        self.root = old_root
        payload = json.loads(raw)
        payload["dirty"] = ["docs/guide.md"]
        self.baseline.write_text(json.dumps(payload))
        self.check(2, "REVIEW_REQUIRED")
        self.baseline.write_text('{"version":1,"version":1}')
        self.check(2, "REVIEW_REQUIRED")

    def test_visible_untracked_cannot_be_hidden_by_new_ignore_rule(self):
        extra = self.root / "private.txt"
        extra.write_text("user file")
        write_scope(self.root, allowed=(".gitignore",))
        self.capture()
        (self.root / ".gitignore").write_text("private.txt\n")
        self.check(0, "PASS")
        extra.write_text("changed")
        self.check(1, "FAIL")

    def test_unsupported_index_flags_require_review(self):
        run("git", "update-index", "--assume-unchanged", "docs/guide.md", cwd=self.root)
        self.assertEqual(self.scope("--capture-baseline", self.baseline)[0], 2)
        self.assertFalse(self.baseline.exists())

    @unittest.skipIf(os.name == "nt", "POSIX symlinks and executable bits")
    def test_symlink_target_and_executable_mode_changes(self):
        link = self.root / "src/link"
        link.symlink_to("parser.py")
        self.capture()
        self.parser.chmod(0o755)
        self.check(0, "PASS")
        link.unlink()
        link.symlink_to("../docs/guide.md")
        self.check(2, "REVIEW_REQUIRED")


if __name__ == "__main__":
    unittest.main()
