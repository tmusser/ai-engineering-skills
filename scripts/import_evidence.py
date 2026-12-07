#!/usr/bin/env python3
"""Preview or explicitly append fresh captured command evidence to VERIFY.md."""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
from capture_evidence import normalize_verify_path, resolve_root, snapshot, GitError
from verification_evidence import (
    HEADING_RE, JSON_FENCE_RE, SECTION_NAMES, parse_structured_evidence,
)

# Match the existing schema-v1 capture envelope, not arbitrary evidence prose.
HASH = r"sha256:[0-9a-f]{64}"
COMMIT = r"(?:[0-9a-f]{40}|[0-9a-f]{64})"
CAPTURE = re.compile(
    rf"Captured merged stdout/stderr: {HASH}; bytes=[0-9]+; "
    rf"duration_ms=[0-9]+; workspace_before=(?P<before>{HASH}); "
    rf"workspace_after=(?P<after>{HASH}|unavailable); "
    rf"commit_after=(?P<commit>{COMMIT}|unavailable); excluded_verify_path=(?P<path>[^\r\n]+)"
)


class ReviewRequired(ValueError):
    """Import cannot be established safely."""


def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ReviewRequired(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def decode_json(raw: str) -> Any:
    return json.loads(raw, object_pairs_hook=unique_object)


def fenced(payload: Any) -> str:
    return "```json\n" + json.dumps(payload, indent=2, ensure_ascii=True) + "\n```"


def validate_payload(payload: Any) -> tuple[dict[str, Any], ...]:
    parsed = parse_structured_evidence(
        "## Structured verification evidence\n\n" + fenced(payload) + "\n"
    )
    if parsed.errors:
        raise ReviewRequired("; ".join(parsed.errors))
    if type(payload["schema_version"]) is not int:
        raise ReviewRequired("schema_version must be integer 1")
    return parsed.checks


def check_capture(record: dict[str, Any], live: tuple[str, str], verify_path: str) -> None:
    match = CAPTURE.fullmatch(record["evidence"])
    if record["evidence_source"] != "command" or not match:
        raise ReviewRequired("input is not a recognized capture record")
    commit, fingerprint = live
    if match["path"] != verify_path:
        raise ReviewRequired("capture excluded a different verification path")
    if (record.get("commit"), match["before"]) != live or (
        match["commit"], match["after"]
    ) != (commit, fingerprint):
        raise ReviewRequired("capture workspace anchors do not match live state; rerun capture")
    # Preserve stable failures rather than promoting them to PASS.
    expected = "PASS" if record["exit_code"] == 0 else "FAIL"
    if record["status"] != expected:
        raise ReviewRequired("capture status contradicts observed exit or workspace anchors")


def section_span(text: str) -> tuple[int, int, set[int]] | None:
    """Locate one unambiguous top-level evidence section using existing heading semantics."""
    headings = []
    json_openings: set[int] = set()
    offset = 0
    fence = None
    for line in text.splitlines(keepends=True):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line.rstrip("\r\n"))
        if marker:
            run, rest = marker.groups()
            if fence is None:
                fence = run
                if run == "```" and rest.strip().lower() == "json":
                    json_openings.add(offset + line.index(run))
            elif run[0] == fence[0] and len(run) >= len(fence) and not rest.strip():
                fence = None
        elif fence is None:
            match = HEADING_RE.match(line.rstrip("\r\n"))
            if match:
                headings.append((offset, offset + len(line), match))
        offset += len(line)
    if fence is not None:
        raise ReviewRequired("verification artifact contains an unclosed code fence")
    found = [i for i, (_, _, m) in enumerate(headings) if m["title"].strip().lower() in SECTION_NAMES]
    if len(found) > 1:
        raise ReviewRequired("multiple structured verification evidence sections")
    if not found:
        return None
    index = found[0]
    _, start, heading = headings[index]
    level = len(heading["marks"])
    end = next((pos for pos, _, m in headings[index + 1:] if len(m["marks"]) <= level), len(text))
    return start, end, json_openings


def proposed_merge(
    text: str, incoming: dict[str, Any], live: tuple[str, str], verify_path: str,
) -> str:
    checks = validate_payload(incoming)
    existing = parse_structured_evidence(text)
    span = section_span(text)
    if existing.present != (span is not None) or existing.errors:
        raise ReviewRequired("existing evidence section is ambiguous or invalid: " + "; ".join(existing.errors))
    if span is None:
        separator = "" if not text else ("\n" if text.endswith("\n") else "\n\n")
        return text + separator + "## Structured verification evidence\n\n" + fenced(incoming) + "\n"

    start, end, json_openings = span
    block = text[start:end]
    matches = list(JSON_FENCE_RE.finditer(block))
    if len(matches) != 1:
        raise ReviewRequired("existing evidence fence is ambiguous")
    match = matches[0]
    closing_line_tail = block[match.end():].split("\n", 1)[0]
    if start + match.start() not in json_openings or closing_line_tail.strip():
        raise ReviewRequired("existing evidence JSON is not a standalone code fence")
    payload = decode_json(match["body"])
    old_checks = validate_payload(payload)
    if tuple(old_checks) != existing.checks:
        raise ReviewRequired("existing evidence section does not match verification parser")
    ids = {item["check"].strip() for item in old_checks}
    duplicates = ids.intersection(item["check"].strip() for item in checks)
    if duplicates:
        raise ReviewRequired("duplicate or conflicting check ID(s): " + ", ".join(sorted(duplicates)))
    for record in old_checks:
        if record["evidence"].startswith("Captured merged stdout/stderr:"):
            try:
                check_capture(record, live, verify_path)
            except ReviewRequired as exc:
                raise ReviewRequired(
                    f"existing capture {record['check']} requires reconciliation: {exc}"
                ) from exc
    merged = {"schema_version": 1, "checks": [*old_checks, *checks]}
    validate_payload(merged)
    return text[:start + match.start()] + fenced(merged) + text[start + match.end():]


def safe_target(root: Path, raw: str) -> tuple[Path, str]:
    # Check the original absolute spelling too; normalization resolves symlinks.
    original = Path(raw)
    if original.is_absolute():
        try:
            raw = original.relative_to(root).as_posix()
        except ValueError as exc:
            raise ReviewRequired("verification path is outside repository") from exc
    relative = normalize_verify_path(raw, root)
    if any(c in relative for c in "*?[]:\r\n") or any(p.lower() == ".git" for p in Path(relative).parts):
        raise ReviewRequired("unsafe verification path")
    target = root / relative
    for part in (target, *target.parents):
        if part == root:
            break
        if part.is_symlink():
            raise ReviewRequired("verification path must not traverse symlinks")
    if not target.is_file():
        raise ReviewRequired("verification artifact must already exist as a regular file")
    return target, relative


def write_atomic(target: Path, original: bytes, updated: bytes) -> None:
    mode = stat.S_IMODE(target.stat().st_mode)
    fd, name = tempfile.mkstemp(prefix=".aes-evidence-", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(updated)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(name, mode)
        if target.is_symlink() or target.read_bytes() != original:
            raise ReviewRequired("verification artifact changed during import")
        os.replace(name, target)
    finally:
        Path(name).unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="Captured schema-v1 JSON envelope (keep outside workspace)")
    parser.add_argument("--verify", default="VERIFY.md", help="Existing repository-relative verification artifact")
    parser.add_argument("--apply", action="store_true", help="Explicitly apply the previewed merge")
    args = parser.parse_args(argv)
    try:
        root = resolve_root(None)
        target, relative = safe_target(root, args.verify)
        original = target.read_bytes()
        # Preserve native CRLF documents and avoid universal-newline rewriting.
        text = original.decode("utf-8")
        newline = "\r\n" if "\r\n" in text else "\n"
        normalized = text.replace("\r\n", "\n")
        if "\r" in normalized or (newline == "\r\n" and "\n" in text.replace("\r\n", "")):
            raise ReviewRequired("mixed or unsupported verification line endings")
        payload = decode_json(args.capture.read_text(encoding="utf-8"))
        checks = validate_payload(payload)
        if len(checks) != 1:
            raise ReviewRequired("capture input must contain exactly one command record")
        live = snapshot(root, relative)
        check_capture(checks[0], live, relative)
        merged = proposed_merge(normalized, payload, live, relative)
        parsed = parse_structured_evidence(merged)
        if parsed.errors or not parsed.present:
            raise ReviewRequired("proposed evidence is not valid")
        if args.apply:
            if snapshot(root, relative) != live:
                raise ReviewRequired("workspace changed during import; rerun capture")
            write_atomic(target, original, merged.replace("\n", newline).encode("utf-8"))
            print("IMPORT: APPLIED (verification status and freshness stamp unchanged)")
        else:
            print("IMPORT: PREVIEW (no files changed; use --apply to append)")
            sys.stdout.writelines(difflib.unified_diff(
                normalized.splitlines(keepends=True), merged.splitlines(keepends=True),
                fromfile=relative, tofile=relative + " (proposed)",
            ))
        return 0
    except (ReviewRequired, GitError, ValueError, OSError) as exc:
        print(f"IMPORT: REVIEW_REQUIRED\n- {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
