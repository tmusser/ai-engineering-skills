"""Retrieve advisory ledger entries for paths changed locally."""

import os
import subprocess
from pathlib import Path

from check_decision_ledger import read_entries


def changed_paths(root: Path) -> list[str]:
    def git(*args: str) -> bytes:
        result = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
        if result.returncode:
            raise ValueError(os.fsdecode(result.stderr).strip() or "Cannot inspect Git changes")
        return result.stdout

    if git("rev-parse", "--show-prefix").strip():
        raise ValueError("--changed requires the Git repository root")
    tracked = git("diff", "--no-renames", "--name-only", "-z", "HEAD", "--")
    new = git("ls-files", "--others", "--exclude-standard", "-z")
    return sorted({os.fsdecode(p) for p in (tracked + new).split(b"\0") if p})


def matches(path: str, pattern: str) -> bool:
    if pattern.endswith("/**"):
        return path.startswith(pattern[:-2])
    return path == pattern


def changed_memory(root: Path) -> list[str]:
    paths = changed_paths(root)
    lines = ["## Path-matched decisions and gotchas", ""]
    for name, field in (("DECISIONS.md", "Consequences"), ("GOTCHAS.md", "Safe path")):
        source = root / name
        if source.is_symlink() or not source.is_file():
            continue
        entries, issues = read_entries(source.read_text(encoding="utf-8"), gotchas=name == "GOTCHAS.md")
        for entry in entries:
            if entry.fields.get("Status", "").lower() != "active":
                continue
            if any(issue.startswith(entry.id + " ") for issue in issues):
                continue
            scopes = entry.fields.get("Applies to", "").split(",")
            hit = next((p for p in paths if any(matches(p, s.strip()) for s in scopes)), None)
            if hit:
                action = entry.fields.get(field, "See source")
                lines.append(f"- {entry.id} {entry.title} ({name}:{entry.line}, {hit!r}) — {action}")
    if len(lines) == 2:
        lines.append("No matching active entries.")
    return lines
