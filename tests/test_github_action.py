from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ACTION = ROOT / "action.yml"
RUNNER = ROOT / "scripts" / "run_github_action.sh"


class GithubActionTests(unittest.TestCase):
    def test_action_metadata_is_thin_composite_wrapper(self) -> None:
        text = ACTION.read_text(encoding="utf-8")
        self.assertIn('using: "composite"', text)
        self.assertIn("AES_BASE: ${{ inputs.base }}", text)
        self.assertIn("AES_NO_HANDOFF: ${{ inputs['no-handoff'] }}", text)
        self.assertIn("AES_ENFORCE: ${{ inputs.enforce }}", text)
        self.assertIn("AES_STRICT_REVIEW: ${{ inputs['strict-review'] }}", text)
        self.assertIn('bash "$GITHUB_ACTION_PATH/scripts/run_github_action.sh"', text)
        self.assertNotIn("scope_gate.py", text)
        self.assertNotIn("verify_gate.py", text)

    def test_runner_publishes_reporting_summary_from_consumer_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            summary = Path(temp_dir) / "summary.md"
            env = os.environ.copy()
            env.update(
                {
                    "GITHUB_WORKSPACE": str(ROOT),
                    "GITHUB_STEP_SUMMARY": str(summary),
                    "AES_BASE": "",
                    "AES_NO_HANDOFF": "true",
                }
            )
            result = subprocess.run(
                ["bash", str(RUNNER)],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            rendered = summary.read_text(encoding="utf-8")
            self.assertIn("AI Engineering Skills — Workflow Summary", rendered)
            self.assertIn("Reporting only", rendered)
            self.assertIn("PR Evidence Summary", rendered)

    def test_runner_rejects_invalid_no_handoff_value(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            summary = Path(temp_dir) / "summary.md"
            env = os.environ.copy()
            env.update(
                {
                    "GITHUB_WORKSPACE": str(ROOT),
                    "GITHUB_STEP_SUMMARY": str(summary),
                    "AES_NO_HANDOFF": "sometimes",
                }
            )
            result = subprocess.run(
                ["bash", str(RUNNER)],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 2)
            self.assertIn("no-handoff must be 'true' or 'false'", result.stderr)
            self.assertFalse(summary.exists())


class EnforcementActionTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory(prefix="aes-ci-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "consumer project"
        self.root.mkdir()
        self.summary = Path(temp.name) / "summary.md"
        self.git("init", "-q")
        self.write("src/app.py", "VALUE = 1\n")
        self.write("docs/guide.md", "# Guide\n")
        self.write("SPEC.md", "# Spec\n\n## Compatibility seams to preserve\n\n"
                   "- src/api.py\n\n## Invalid if\n\n- output shape changes\n")
        self.write("VERIFY.md", "# Verify\n\n## Verify gate\n\nStatus: PASS\n\n"
                   "## Verify gate evidence\n\n- Protected paths declared: src/api.py\n"
                   "- Forbidden paths declared: none\n")
        self.write("SCOPE.md", "SCOPE FREEZE\nTask: bounded app change\nAllowed writes:\n"
                   "- src/**\nRead-only:\n- docs/**\nForbidden:\n- .env\n"
                   "Review required if:\n- tests changed\n"
                   "Stop when: app works\nInvalid if: writes escape scope\n")
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.write("src/app.py", "VALUE = 2\n")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, capture_output=True,
                              text=True, check=True).stdout

    def write(self, name: str, body: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    def invoke(self, mode: str = "both", **overrides: str) -> subprocess.CompletedProcess[str]:
        self.summary.unlink(missing_ok=True)
        env = {**os.environ, "GITHUB_WORKSPACE": str(self.root),
               "GITHUB_STEP_SUMMARY": str(self.summary), "AES_BASE": self.base,
               "AES_NO_HANDOFF": "true", "AES_ENFORCE": mode,
               "AES_STRICT_REVIEW": "true", **overrides}
        return subprocess.run(["bash", str(RUNNER)], cwd=ROOT, env=env,
                              capture_output=True, text=True, timeout=30)

    def rendered(self) -> str:
        return self.summary.read_text(encoding="utf-8")

    def test_both_green_even_when_doctor_has_advisory_findings(self) -> None:
        before = self.git("status", "--porcelain")
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr + self.rendered())
        self.assertIn("CI enforcement", self.rendered())
        self.assertIn("SCOPE GATE: PASS", self.rendered())
        self.assertIn("VERIFY GATE: PASS", self.rendered())
        self.assertIn("Result: **ALLOWED**", self.rendered())
        self.assertEqual(self.git("status", "--porcelain"), before)
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), self.base)

    def test_scope_failure_blocks_but_verify_still_runs_and_publishes(self) -> None:
        self.write("docs/guide.md", "# Changed unexpectedly\n")
        result = self.invoke()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("SCOPE GATE: FAIL", self.rendered())
        self.assertIn("VERIFY GATE: PASS", self.rendered())
        self.assertIn("Result: **BLOCKED**", self.rendered())
        self.assertIn("PR Evidence Summary", self.rendered())
        # Explicit relaxed review does not permit hard failures.
        self.assertEqual(self.invoke(AES_STRICT_REVIEW="false").returncode, 1)

    def test_scope_review_is_strict_by_default_but_can_be_advisory(self) -> None:
        (self.root / "SCOPE.md").unlink()
        result = self.invoke("scope")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("SCOPE GATE: REVIEW_REQUIRED", self.rendered())
        self.assertIn("Scope gate (exit 2)", self.rendered())
        self.assertNotIn("#### Verification gate", self.rendered())
        result = self.invoke("scope", AES_STRICT_REVIEW="false")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("SCOPE GATE: REVIEW_REQUIRED", self.rendered())

    def test_verify_review_is_strict_by_default_but_can_be_advisory(self) -> None:
        (self.root / "SPEC.md").unlink()
        result = self.invoke("verify")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("VERIFY GATE: REVIEW_REQUIRED", self.rendered())
        self.assertNotIn("#### Scope gate", self.rendered())
        self.assertEqual(self.invoke("verify", AES_STRICT_REVIEW="false").returncode, 0)
        self.assertIn("VERIFY GATE: REVIEW_REQUIRED", self.rendered())

    def test_selected_gates_only_and_report_only_default(self) -> None:
        (self.root / "VERIFY.md").unlink()
        self.assertEqual(self.invoke("scope").returncode, 1)  # deletion is outside scope
        # Commit the missing verification artifact to isolate the verify-specific failure.
        self.git("add", "-u")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "missing verify")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.assertEqual(self.invoke("scope").returncode, 0)
        self.assertIn("SCOPE GATE: PASS", self.rendered())
        self.assertEqual(self.invoke("verify", AES_STRICT_REVIEW="false").returncode, 1)
        self.assertIn("VERIFY GATE: FAIL", self.rendered())
        self.assertEqual(self.invoke("none").returncode, 0)
        self.assertIn("Reporting only", self.rendered())
        self.assertNotIn("### CI enforcement", self.rendered())

    def test_invalid_configuration_fails_instead_of_bypassing_gate(self) -> None:
        for overrides in (
            {"AES_ENFORCE": ""}, {"AES_ENFORCE": "typo"},
            {"AES_STRICT_REVIEW": "yes"}, {"AES_BASE": ""},
            {"AES_BASE": "nonexistent-ref"}, {"AES_BASE": "--help"},
            {"AES_BASE": "src/app.py"},
        ):
            with self.subTest(overrides=overrides):
                result = self.invoke(**overrides)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertFalse(self.summary.exists())


if __name__ == "__main__":
    unittest.main()
