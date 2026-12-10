#!/usr/bin/env python3
"""Thin command dispatcher for AI Engineering Skills repository tooling."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Command:
    name: str
    summary: str
    target: Path
    runner: str = "python"
    root_cwd: bool = False


COMMANDS = {
    command.name: command
    for command in (
        Command(
            "doctor",
            "Inspect current workflow state and print the safest next move.",
            ROOT / "scripts" / "workflow_doctor.py",
        ),
        Command(
            "spec",
            "Check whether SPEC.md is concrete enough to serve as an auditable contract.",
            ROOT / "scripts" / "spec_gate.py",
        ),
        Command(
            "scope",
            "Enforce SCOPE.md against the live Git diff.",
            ROOT / "scripts" / "scope_gate.py",
        ),
        Command(
            "loop",
            "Check retry limits or explicitly reserve and reconcile an attempt.",
            ROOT / "scripts" / "loop_gate.py",
        ),
        Command(
            "lineage",
            "Check optional contract identity across durable workflow artifacts.",
            ROOT / "scripts" / "check_contract_lineage.py",
        ),
        Command(
            "consistency",
            "Check durable workflow artifacts for cross-artifact contradictions.",
            ROOT / "scripts" / "check_artifact_consistency.py",
        ),
        Command(
            "change-proof",
            "Validate optional baseline-to-post-change proof evidence.",
            ROOT / "scripts" / "change_proof.py",
        ),
        Command(
            "sensitivity",
            "Validate optional test fault-injection sensitivity evidence.",
            ROOT / "scripts" / "test_sensitivity.py",
        ),
        Command(
            "drift",
            "Check installed Claude or Codex skills against their install snapshot and this repo.",
            ROOT / "scripts" / "check_skill_install.py",
        ),
        Command(
            "verify",
            "Run the deterministic verification gate.",
            ROOT / "scripts" / "verify_gate.py",
        ),
        Command(
            "capture",
            "Execute one explicit command and emit structured verification evidence.",
            ROOT / "scripts" / "capture_evidence.py",
        ),
        Command(
            "import-evidence",
            "Preview or apply a freshness-checked captured evidence merge.",
            ROOT / "scripts" / "import_evidence.py",
        ),
        Command(
            "evidence",
            "Render workflow artifacts into PR-ready evidence.",
            ROOT / "scripts" / "render_pr_evidence.py",
        ),
        Command(
            "summary",
            "Publish workflow doctor and PR evidence output to GitHub Step Summary.",
            ROOT / "scripts" / "render_github_step_summary.py",
        ),
        Command(
            "context",
            "Generate an integrity-aware context packet.",
            ROOT / "scripts" / "context_pack.py",
        ),
        Command(
            "eco",
            "Check selected context bytes against a local budget.",
            ROOT / "scripts" / "eco_budget.py",
        ),
        Command(
            "manifest",
            "Propose a reviewable SPEC-backed context manifest.",
            ROOT / "scripts" / "context_manifest.py",
        ),
        Command(
            "decisions",
            "Check optional decision ledger and supersession consistency.",
            ROOT / "scripts" / "check_decision_ledger.py",
        ),
        Command(
            "files",
            "Propose or query an optional reviewed file-purpose ledger.",
            ROOT / "scripts" / "file_ledger.py",
        ),
        Command(
            "data",
            "Freeze explicit data and analysis context; check and diff snapshots.",
            ROOT / "scripts" / "data_freeze.py",
        ),
        Command(
            "install",
            "Install or uninstall skills through the existing install wrapper.",
            ROOT / "install.sh",
            runner="sh",
            root_cwd=True,
        ),
    )
}


def print_help() -> None:
    """Print the stable dispatcher surface without reproducing child help."""
    print("AI Engineering Skills unified CLI")
    print()
    print("Usage:")
    print("  aes <command> [args...]")
    print("  python scripts/aes.py <command> [args...]")
    print()
    print("Commands:")
    width = max(len(name) for name in COMMANDS)
    for name, command in COMMANDS.items():
        print(f"  {name:<{width}}  {command.summary}")
    print()
    print("Arguments after <command> are passed unchanged to the existing tool.")
    print("Run 'aes <command> --help' or use the checkout dispatcher for command-specific help.")


def child_argv(
    command: Command,
    forwarded: Sequence[str],
) -> tuple[list[str] | None, int | None]:
    """Build the delegated process argv or return an infrastructure exit code."""
    if not command.target.is_file():
        print(f"error: command target not found: {command.target}", file=sys.stderr)
        return None, 127

    if command.runner == "python":
        return [sys.executable, str(command.target), *forwarded], None

    if command.runner == "sh":
        shell = shutil.which("sh")
        if shell is None:
            print("error: 'sh' is required for the install command", file=sys.stderr)
            return None, 127
        return [shell, str(command.target), *forwarded], None

    print(f"error: unsupported command runner: {command.runner}", file=sys.stderr)
    return None, 127


def run(command: Command, forwarded: Sequence[str]) -> int:
    """Run one existing tool without translating its arguments or exit status."""
    argv, infrastructure_exit = child_argv(command, forwarded)
    if infrastructure_exit is not None:
        return infrastructure_exit
    assert argv is not None

    kwargs: dict[str, object] = {}
    if command.root_cwd:
        kwargs["cwd"] = ROOT
        kwargs["env"] = {**os.environ, "AES_INSTALL_PYTHON": sys.executable}

    try:
        return subprocess.call(argv, **kwargs)
    except OSError as exc:
        print(f"error: unable to run {command.name}: {exc}", file=sys.stderr)
        return 127


def main(argv: Sequence[str] | None = None) -> int:
    """Dispatch to one existing repository tool."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help", "help"}:
        print_help()
        return 0

    name = args[0]
    command = COMMANDS.get(name)
    if command is None:
        print(f"error: unknown command: {name}", file=sys.stderr)
        print(
            "Run 'aes --help' or 'python scripts/aes.py --help' for available commands.",
            file=sys.stderr,
        )
        return 2

    return run(command, args[1:])


if __name__ == "__main__":
    raise SystemExit(main())
