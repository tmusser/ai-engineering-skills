#!/usr/bin/env python3
"""Publish workflow doctor and PR evidence output to GitHub Step Summary."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
DOCTOR = ROOT / "scripts" / "workflow_doctor.py"
EVIDENCE = ROOT / "scripts" / "render_pr_evidence.py"
SCOPE_GATE = ROOT / "scripts" / "scope_gate.py"
VERIFY_GATE = ROOT / "scripts" / "verify_gate.py"


@dataclass(frozen=True)
class ChildResult:
    name: str
    returncode: int
    stdout: str
    stderr: str


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Repository root containing workflow artifacts (default: current directory).",
    )
    parser.add_argument("--base", help="Git base passed through to doctor and evidence checks.")
    parser.add_argument(
        "--enforce", choices=("none", "scope", "verify", "both"), default="none",
        help="Opt into blocking deterministic gates; requires an explicit Git base.",
    )
    parser.add_argument(
        "--allow-review", action="store_true",
        help="In enforcement mode, allow REVIEW_REQUIRED while still blocking FAIL.",
    )
    parser.add_argument("--spec", type=Path, default=Path("SPEC.md"))
    parser.add_argument("--scope", type=Path, default=Path("SCOPE.md"))
    parser.add_argument("--verify", type=Path, default=Path("VERIFY.md"))
    handoff_group = parser.add_mutually_exclusive_group()
    handoff_group.add_argument("--handoff", type=Path, default=Path("HANDOFF.md"))
    handoff_group.add_argument(
        "--no-handoff",
        action="store_true",
        help="Omit HANDOFF.md from the PR evidence renderer.",
    )
    parser.add_argument(
        "--summary",
        type=Path,
        help="Step-summary path; defaults to $GITHUB_STEP_SUMMARY.",
    )
    return parser


def resolve_summary_path(
    explicit: Path | None,
    env: Mapping[str, str],
) -> Path | None:
    if explicit is not None:
        return explicit.expanduser().resolve()
    raw = env.get("GITHUB_STEP_SUMMARY", "").strip()
    if not raw:
        return None
    return Path(raw).expanduser().resolve()


def path_is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def run_child(name: str, argv: Sequence[str], cwd: Path) -> ChildResult:
    try:
        result = subprocess.run(
            list(argv),
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
    except OSError as exc:
        return ChildResult(
            name=name,
            returncode=127,
            stdout="",
            stderr=f"unable to run {name}: {exc}",
        )
    return ChildResult(
        name=name,
        returncode=result.returncode,
        stdout=result.stdout,
        stderr=result.stderr,
    )


def doctor_argv(args: argparse.Namespace) -> list[str]:
    argv = [
        sys.executable,
        str(DOCTOR),
        "--root",
        str(args.root),
        "--spec",
        str(args.spec),
        "--scope",
        str(args.scope),
        "--verify",
        str(args.verify),
        "--handoff",
        str(args.handoff),
        "--format",
        "text",
    ]
    if args.base:
        argv.extend(["--base", args.base])
    return argv


def evidence_argv(args: argparse.Namespace) -> list[str]:
    argv = [
        sys.executable,
        str(EVIDENCE),
        "--spec",
        str(args.spec),
        "--verify",
        str(args.verify),
    ]
    if args.no_handoff:
        argv.append("--no-handoff")
    else:
        argv.extend(["--handoff", str(args.handoff)])
    if args.base:
        argv.extend(["--base", args.base])
    return argv


def resolve_enforcement_base(root: Path, base: str | None) -> str:
    """Resolve an explicit local commit, never a path or Git option."""
    if not base or not base.strip() or base.startswith("-"):
        raise ValueError("enforcement requires an explicit, locally available Git --base")
    try:
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], cwd=root,
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        if Path(top).resolve() != root:
            raise ValueError("enforcement root must be the Git repository root")
        return subprocess.run(
            ["git", "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}"],
            cwd=root, capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError("enforcement requires a valid local Git base commit and checkout") from exc


def enforcement_results(args: argparse.Namespace) -> list[ChildResult]:
    """Run every selected gate without substituting aggregate doctor status."""
    common = [f"--base={args.base}"]
    if not args.allow_review:
        common.append("--strict-review")
    results = []
    if args.enforce in {"scope", "both"}:
        results.append(run_child(
            "Scope gate",
            [sys.executable, str(SCOPE_GATE), *common, "--scope", str(args.scope)],
            args.root,
        ))
    if args.enforce in {"verify", "both"}:
        results.append(run_child(
            "Verification gate",
            [sys.executable, str(VERIFY_GATE), *common, "--spec", str(args.spec),
             "--verify", str(args.verify)],
            args.root,
        ))
    return results


def render_enforcement(args: argparse.Namespace, results: Sequence[ChildResult]) -> str:
    """Publish the original gate output and exits, even when CI will block."""
    policy = "FAIL only" if args.allow_review else "FAIL and REVIEW_REQUIRED"
    lines = [
        "", "### CI enforcement", "",
        f"- Selected gates: `{args.enforce}`",
        f"- Blocking policy: {policy}",
        f"- Base commit: `{args.base}`",
        "- Result: **BLOCKED**" if any(r.returncode for r in results) else "- Result: **ALLOWED**",
        "",
    ]
    for result in results:
        lines.extend([f"#### {result.name} (exit {result.returncode})", ""])
        # Indented code keeps artifact-controlled text from escaping a Markdown fence.
        output = "\n".join(part for part in (result.stdout.strip(), result.stderr.strip()) if part)
        lines.extend("    " + line for line in (output or "No gate output").splitlines())
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def fenced_text(result: ChildResult) -> str:
    output = result.stdout.strip()
    if not output:
        output = result.stderr.strip() or f"{result.name} produced no output"
    return output


def render_summary(doctor: ChildResult, evidence: ChildResult, *, enforcing: bool = False) -> str:
    lines = [
        "## AI Engineering Skills — Workflow Summary",
        "",
        *(
            ["> Evidence reporting plus explicit CI enforcement; the selected gates",
             "> decide whether CI blocks. Other reported statuses remain advisory."]
            if enforcing else
            ["> Reporting only: this Step Summary preserves the underlying workflow",
             "> evidence and statuses. It does not convert review-required evidence",
             "> into success and it does not replace separate enforcement steps."]
        ),
        "",
        "### Workflow doctor",
        "",
        "```text",
        fenced_text(doctor),
        "```",
        "",
    ]

    if evidence.stdout.strip():
        lines.append(evidence.stdout.rstrip())
        lines.append("")
    else:
        lines.extend(
            [
                "## PR Evidence Summary",
                "",
                "- Evidence renderer did not produce Markdown.",
                "",
            ]
        )

    diagnostics: list[str] = []
    if doctor.stderr.strip() and doctor.stdout.strip():
        diagnostics.append(f"doctor: {doctor.stderr.strip()}")
    if evidence.stderr.strip():
        diagnostics.append(f"evidence: {evidence.stderr.strip()}")
    if doctor.returncode == 127 or evidence.returncode == 127:
        diagnostics.append("one or more child tools could not be launched")

    if diagnostics:
        lines.extend(["### Adapter diagnostics", ""])
        lines.extend(f"- {item}" for item in diagnostics)
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def append_summary(path: Path, markdown: str) -> str | None:
    try:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(markdown)
    except OSError as exc:
        return f"unable to append GitHub Step Summary: {exc}"
    return None


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    args.root = args.root.expanduser().resolve()
    summary_path = resolve_summary_path(args.summary, os.environ if env is None else env)
    if summary_path is None:
        print(
            "error: GITHUB_STEP_SUMMARY is not set; supply --summary for a local target",
            file=sys.stderr,
        )
        return 2
    if path_is_within(summary_path, args.root):
        print(
            "error: Step Summary target must be outside the repository so reporting "
            "cannot dirty live workflow state",
            file=sys.stderr,
        )
        return 2

    enforcing = args.enforce != "none"
    if enforcing:
        try:
            args.base = resolve_enforcement_base(args.root, args.base)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2

    doctor = run_child("workflow doctor", doctor_argv(args), args.root)
    evidence = run_child("PR evidence renderer", evidence_argv(args), args.root)
    gates = enforcement_results(args) if enforcing else []
    markdown = render_summary(doctor, evidence, enforcing=enforcing)
    if gates:
        markdown += render_enforcement(args, gates)

    error = append_summary(summary_path, markdown)
    if error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    if any(result.returncode == 127 for result in (doctor, evidence, *gates)):
        print(
            "error: Step Summary published with adapter diagnostics because a child tool "
            "could not be launched",
            file=sys.stderr,
        )
        return 2

    print(f"GITHUB STEP SUMMARY: PUBLISHED -> {summary_path}")
    if any(result.returncode != 0 for result in gates):
        print("CI ENFORCEMENT: BLOCKED (see Step Summary for gate results)", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
