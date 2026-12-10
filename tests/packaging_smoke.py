"""Build a wheel and exercise installed AES from a separate Git project."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import venv
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def run(*args: object, cwd: Path, env: dict[str, str] | None = None,
        expected: int | None = 0) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [str(arg) for arg in args], cwd=cwd, env=env, text=True,
        capture_output=True, timeout=120,
    )
    if expected is not None and result.returncode != expected:
        raise AssertionError(f"{args}: {result.returncode}\n{result.stdout}\n{result.stderr}")
    return result


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="aes-package-") as tmp:
        temp = Path(tmp)
        source = temp / "source"
        shutil.copytree(
            ROOT, source,
            ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc",
                                          "build", "dist", "*.egg-info", ".venv"),
        )
        wheels = temp / "wheels"
        run(sys.executable, "-m", "pip", "wheel", "--no-build-isolation",
            "--no-deps", "--no-index", "--wheel-dir", wheels, source, cwd=temp)
        wheel, = wheels.glob("*.whl")
        with ZipFile(wheel) as archive:
            names = archive.namelist()
            assert "ai_engineering_skills/skills/verify-contract/scripts/verification_freshness.py" in names
            assert not any("__pycache__" in name or name.endswith(".pyc") for name in names)
            assert not any(name.startswith(("scripts/", "skills/", "templates/")) for name in names)

        repo = temp / "consumer"
        repo.mkdir()
        home = temp / "home"
        home.mkdir()
        env = {**os.environ, "HOME": str(home)}
        env.pop("PYTHONPATH", None)
        run("git", "init", "-q", cwd=repo, env=env)
        (repo / ".gitignore").write_text(".venv/\n", encoding="utf-8")
        (repo / "VERIFY.md").write_text("# Verify\n\nStatus: REVIEW_REQUIRED\n", encoding="utf-8")
        (repo / "source.txt").write_text("original\n", encoding="utf-8")
        run("git", "add", ".", cwd=repo, env=env)
        run("git", "-c", "user.name=Smoke", "-c", "user.email=smoke@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "-qm", "fixture", cwd=repo, env=env)
        run("git", "update-ref", "refs/remotes/origin/main", "HEAD", cwd=repo, env=env)

        # Intentionally place the environment inside the consumer Git repo:
        # the installer must not mistake its HEAD for AES provenance.
        virtual = repo / ".venv"
        venv.EnvBuilder(with_pip=True).create(virtual)
        python = virtual / "bin/python"
        aes = virtual / "bin/aes"
        run(python, "-m", "pip", "install", "--no-index", "--no-deps", wheel, cwd=repo, env=env)
        assert not (home / ".claude").exists()
        assert not (home / ".agents").exists()
        assert not (repo / ".agents").exists()

        def installed(*args: object, expected: int | None = 0):
            return run(aes, *args, cwd=repo, env=env, expected=expected)

        commands = ("doctor spec scope loop lineage consistency change-proof sensitivity "
                    "drift verify capture import-evidence evidence summary context eco "
                    "manifest decisions files data install").split()
        help_text = installed("--help").stdout
        for command in commands:
            assert command in help_text
            installed(command, "--help")
        installed("unknown-command", expected=2)

        # Preserve gate exit/status semantics in the same caller repository.
        for args in (("doctor", "--base", "origin/main", "--format", "json"),
                     ("verify", "--base", "origin/main", "--format", "json")):
            direct = run(sys.executable, ROOT / "scripts/aes.py", *args,
                         cwd=repo, env=env, expected=None)
            packaged = installed(*args, expected=direct.returncode)
            assert json.loads(packaged.stdout)["status"] == json.loads(direct.stdout)["status"]

        captured = installed("capture", "--criterion", "AC-1", "--", python, "-c", "pass")
        capture_path = temp / "capture.json"
        capture_path.write_text(captured.stdout, encoding="utf-8")
        assert json.loads(captured.stdout)["checks"][0]["status"] == "PASS"
        assert "PREVIEW" in installed("import-evidence", capture_path).stdout
        installed("import-evidence", capture_path, "--apply")
        assert "AC-1" in (repo / "VERIFY.md").read_text(encoding="utf-8")

        assert "verification" in installed("context", "--list-routes").stdout
        missing = installed("drift", "--target", "codex", "--project-path", repo,
                            "--only", "handoff", "--format", "json", expected=1)
        assert json.loads(missing.stdout)["repair_command"].startswith("aes install ")

        flags = ("--codex-project", repo, "--only", "verify-contract,handoff", "--include-templates")
        installed("install", *flags, "--dry-run")
        assert not (repo / ".agents").exists()
        installed("install", *flags)
        assert (repo / "docs/ai-engineering-skills/templates/SPEC.md").is_file()
        skills = repo / ".agents/skills"
        for skill in ("verify-contract", "handoff"):
            manifest = json.loads((skills / skill / "AI_ENGINEERING_SKILLS_VERSION.json").read_text())
            assert manifest["repo_commit"] == "unknown"
            assert not list((skills / skill).rglob("*.pyc"))
            # Runtime cache generation must not produce false drift.
            cache = skills / skill / "__pycache__"
            cache.mkdir()
            (cache / "generated.pyc").write_bytes(b"cache")
        drift = installed("drift", "--target", "codex", "--project-path", repo,
                          "--only", "verify-contract,handoff", "--format", "json")
        assert all(item["status"] == "CURRENT" for item in json.loads(drift.stdout)["skills"])
        installed("install", *flags, "--uninstall")
        assert not (skills / "handoff").exists()
        assert not (skills / "verify-contract").exists()

    print("Installed AES wheel smoke passed.")


if __name__ == "__main__":
    main()
