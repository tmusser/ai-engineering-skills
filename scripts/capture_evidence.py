#!/usr/bin/env python3
"""Run one explicit verification command and emit schema-v1 command evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# Reuse the existing freshness contract rather than introducing a second hash.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "verify-contract" / "scripts"))
from verification_freshness import (  # noqa: E402
    GitError, current_commit, normalize_verify_path, resolve_root, workspace_fingerprint,
)


def snapshot(root: Path, verify_path: str) -> tuple[str, str]:
    return current_commit(root), workspace_fingerprint(root, verify_path)


def run_command(argv: list[str]) -> tuple[int, str, int, int]:
    """Hash merged output incrementally, retaining neither raw output nor logs."""
    digest = hashlib.sha256()
    size = 0
    start = time.monotonic_ns()
    with subprocess.Popen(
        argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, shell=False,
    ) as process:
        try:
            assert process.stdout is not None
            for chunk in iter(lambda: process.stdout.read(65536), b""):
                size += len(chunk)
                digest.update(chunk)
            exit_code = process.wait()
        except (KeyboardInterrupt, OSError):
            process.kill()
            process.wait()
            raise
    duration_ms = (time.monotonic_ns() - start) // 1_000_000
    return exit_code, digest.hexdigest(), size, duration_ms


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        description=__doc__, usage="%(prog)s [--check ID] [--criterion AC-N] [--verify PATH] -- COMMAND [ARGS...]",
    )
    parser.add_argument("--check", help="Unique check ID; defaults to the criterion ID.")
    parser.add_argument("--criterion", help="Optional exact SPEC acceptance criterion ID.")
    parser.add_argument("--verify", default="VERIFY.md", help="Verification artifact excluded from the workspace hash.")
    if "--" not in args:
        parser.parse_args(args)
        parser.error("an explicit -- COMMAND separator is required")
    separator = args.index("--")
    options = parser.parse_args(args[:separator])
    command = args[separator + 1:]
    if not command or not command[0].strip():
        parser.error("a non-empty command is required")
    if options.criterion is not None and not re.fullmatch(r"AC-[1-9][0-9]*", options.criterion):
        parser.error("--criterion must be an exact AC-N identifier")
    check = options.check if options.check is not None else options.criterion
    if check is None or not check.strip() or check.strip().lower() in {"tbd", "_tbd_", "none", "n/a"}:
        parser.error("a non-placeholder --check or --criterion is required")
    try:
        root = resolve_root(None)
        verify_path = normalize_verify_path(options.verify, root)
        # The existing freshness helper uses a Git pathspec exclusion. Do not
        # allow a glob to broaden that exclusion beyond one evidence artifact.
        if any(char in verify_path for char in "*?[]") or verify_path.startswith(":"):
            raise ValueError("verification path must not contain Git pathspec syntax")
        before_commit, before_hash = snapshot(root, verify_path)
    except (GitError, ValueError, OSError):
        print("error: unable to establish pre-command Git workspace evidence", file=sys.stderr)
        return 2

    try:
        exit_code, output_hash, size, duration_ms = run_command(command)
    except OSError:
        print("error: unable to launch or capture command; no evidence emitted", file=sys.stderr)
        return 127
    except KeyboardInterrupt:
        print("error: interrupted; no evidence emitted", file=sys.stderr)
        return 130

    try:
        after_commit, after_hash = snapshot(root, verify_path)
    except (GitError, ValueError, OSError):
        after_commit, after_hash = None, None

    stable = (before_commit, before_hash) == (after_commit, after_hash)
    status = "FAIL" if exit_code != 0 else ("PASS" if stable else "REVIEW_REQUIRED")
    uncertainty = (
        "Exit status alone does not prove assertion quality or criterion coverage. "
        "Fingerprint excludes the verification artifact, ignored files and external state; "
        "before/after equality does not rule out transient changes."
    )
    if not stable:
        uncertainty += " Workspace changed or post-command fingerprint was unavailable; review and rerun."
    record = {
        "check": check.strip(),
        "command": shlex.join(command),
        "exit_code": exit_code,
        "evidence_source": "command",
        "status": status,
        "evidence": (
            f"Captured merged stdout/stderr: sha256:{output_hash}; bytes={size}; "
            f"duration_ms={duration_ms}; workspace_before={before_hash}; "
            f"workspace_after={after_hash or 'unavailable'}; "
            f"commit_after={after_commit or 'unavailable'}; excluded_verify_path={verify_path}"
        ),
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "commit": before_commit,
        "acceptance_criterion": options.criterion,
        "remaining_uncertainty": uncertainty,
    }
    print(json.dumps({"schema_version": 1, "checks": [record]}, indent=2))
    if exit_code != 0:
        return exit_code if exit_code > 0 else 128 - exit_code
    return 0 if stable else 3


if __name__ == "__main__":
    raise SystemExit(main())
