#!/usr/bin/env python3
"""Release-candidate smoke: upgrade real v0.8.0 installs in temporary targets."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE_COMMIT = "33003ca685e0f9ebbd90e7fc21a565e5da196487"
MANIFEST = "AI_ENGINEERING_SKILLS_VERSION.json"
SELECTED = "mini-spec,verify-contract"
INITIAL = SELECTED + ",handoff"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()


def run(root: Path, script: str, args: list[str], env: dict[str, str],
        expected: int = 0) -> str:
    result = subprocess.run(
        [sys.executable, str(root / "scripts" / script), *args],
        cwd=root, env=env, capture_output=True, text=True, timeout=60,
    )
    require(result.returncode == expected,
            f"{script}: expected exit {expected}, got {result.returncode}\n"
            f"{result.stdout}\n{result.stderr}")
    return result.stdout


def tree(path: Path) -> dict[str, bytes | None]:
    return {
        item.relative_to(path).as_posix(): item.read_bytes() if item.is_file() else None
        for item in path.rglob("*")
    }


def manifest(path: Path) -> dict:
    return json.loads((path / MANIFEST).read_text(encoding="utf-8"))


def smoke(baseline: Path, candidate_commit: str, target: str, location: str) -> None:
    agent_dir = ".claude" if target == "claude" else ".agents"
    installer = "install_claude_code.py" if target == "claude" else "install_codex.py"
    with tempfile.TemporaryDirectory(prefix="aes-release-upgrade-") as temp:
        sandbox = Path(temp)
        home = sandbox / "home"
        home.mkdir()
        project = sandbox / "project"
        project.mkdir()
        env = dict(os.environ, HOME=str(home), USERPROFILE=str(home),
                   PYTHONDONTWRITEBYTECODE="1")
        location_args = ["--target", location]
        drift_args = ["--target", target]
        if location == "project":
            location_args += ["--project-path", str(project)]
            drift_args += ["--project-path", str(project)]
            skills = project / agent_dir / "skills"
            backups = project / "docs" / "ai-engineering-skills" / "backups" / "skills"
        else:
            skills = home / agent_dir / "skills"
            backups = home / agent_dir / "ai-engineering-skills" / "backups" / "skills"

        # Real fresh installation from the previous release, not a synthetic manifest.
        run(baseline, installer, [*location_args, "--only", INITIAL], env)
        for name in INITIAL.split(","):
            require(manifest(skills / name)["repo_commit"] == BASELINE_COMMIT,
                    f"{name}: missing previous release provenance")
        prior = {name: tree(skills / name) for name in INITIAL.split(",")}
        original = tree(sandbox)

        # A candidate dry-run must not mutate skills, manifests or backup directories.
        run(ROOT, installer, [*location_args, "--only", SELECTED, "--backup", "--dry-run"], env)
        require(tree(sandbox) == original, "dry-run changed the isolated target")

        report = json.loads(run(ROOT, "check_skill_install.py",
                                [*drift_args, "--only", SELECTED, "--format", "json"], env, 1))
        require(all(item["status"] == "OUTDATED" for item in report["skills"]),
                "expected both clean previous-release skills to be outdated")

        # Upgrade only the two requested skills, preserving the third and old bytes.
        run(ROOT, installer, [*location_args, "--only", SELECTED, "--backup"], env)
        require(set(p.name for p in skills.iterdir()) == set(INITIAL.split(",")),
                "partial upgrade changed the installed skill set")
        require(tree(skills / "handoff") == prior["handoff"], "unselected skill changed")
        for name in SELECTED.split(","):
            require(manifest(skills / name)["repo_commit"] == candidate_commit,
                    f"{name}: candidate provenance missing")
            copies = list(backups.glob(f"{name}-*"))
            require(len(copies) == 1 and tree(copies[0]) == prior[name],
                    f"{name}: backup differs from previous installed bytes")
        report = json.loads(run(ROOT, "check_skill_install.py",
                                [*drift_args, "--only", SELECTED, "--format", "json"], env))
        require(report["status"] == "CURRENT" and
                all(item["status"] == "CURRENT" for item in report["skills"]),
                "upgraded skills not current")

        # Local customizations must be refused, even with backup requested.
        custom = skills / "handoff" / "SKILL.md"
        with custom.open("a", encoding="utf-8") as handle:
            handle.write("\nLocal release smoke customization.\n")
        modified = tree(sandbox)
        run(ROOT, installer, [*location_args, "--only", "handoff", "--backup"], env, 1)
        require(tree(sandbox) == modified, "refused update changed local bytes")
        report = json.loads(run(ROOT, "check_skill_install.py",
                                [*drift_args, "--only", "handoff", "--format", "json"], env, 1))
        require(report["skills"][0]["status"] == "LOCALLY_MODIFIED",
                "local customization was not classified correctly")
        print(f"PASS: {target} {location}: install, dry-run, upgrade, backup, drift, local protection")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, type=Path,
                        help="Clean checkout of the v0.8.0 release commit")
    args = parser.parse_args()
    baseline = args.baseline.resolve()
    try:
        require(git(baseline, "rev-parse", "HEAD") == BASELINE_COMMIT,
                "baseline must be the v0.8.0 release commit")
        require(not git(baseline, "status", "--porcelain"), "baseline checkout is dirty")
        candidate = git(ROOT, "rev-parse", "HEAD")
        for target in ("claude", "codex"):
            for location in ("user", "project"):
                smoke(baseline, candidate, target, location)
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"RELEASE UPGRADE: FAIL: {exc}", file=sys.stderr)
        return 1
    print("RELEASE UPGRADE: PASS (4 isolated target/location combinations)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
