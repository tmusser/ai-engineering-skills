#!/usr/bin/env python3
"""Opt-in, content-aware snapshot of a Git worktree for temporal scope checks."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess


class BaselineError(ValueError):
    """A trustworthy comparison cannot be made."""


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False,
    ).encode("ascii")).hexdigest()


def git(root: Path, *args: str) -> bytes:
    result = subprocess.run(
        ["git", "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false", *args], cwd=root, capture_output=True, check=True,
        env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
    )
    return result.stdout


def records(raw: bytes) -> list[bytes]:
    return raw.rstrip(b"\0").split(b"\0") if raw else []


def safe_path(raw: str) -> str:
    # The existing scope matcher normalizes whitespace, backticks and backslashes.
    # Refuse ambiguous spellings rather than let that normalization hide a write.
    path = PurePosixPath(raw)
    if (
        not raw or raw == "." or raw != path.as_posix() or path.is_absolute()
        or any(p in {".", ".."} or p.lower() == ".git" for p in path.parts)
        or "\\" in raw or ":" in raw or raw != raw.strip().strip("`").strip()
        or re.sub(r"\s+", " ", raw) != raw
        or any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in raw)
    ):
        raise BaselineError("Unsupported or ambiguous Git path spelling.")
    return raw


def path_text(raw: bytes) -> str:
    return safe_path(os.fsdecode(raw))


def worktree_state(root: Path, relative: str) -> dict | None:
    path = root / safe_path(relative)
    for parent in path.parents:
        if parent == root:
            break
        if parent.is_symlink():
            raise BaselineError("Path traverses a symlinked parent.")
    try:
        mode = path.lstat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        return None
    if stat.S_ISLNK(mode):
        return {"mode": "120000", "sha256": hashlib.sha256(os.fsencode(os.readlink(path))).hexdigest()}
    if stat.S_ISDIR(mode):
        # A tracked file replaced by a directory is absent at this path;
        # visible children are measured separately.
        return None
    if not stat.S_ISREG(mode):
        raise BaselineError("Unsupported worktree file type.")
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(block)
    return {"mode": "100755" if mode & stat.S_IXUSR else "100644", "sha256": hasher.hexdigest()}


def resolve_context(root: Path, base: str, scope_path: Path) -> dict:
    actual_root = Path(os.fsdecode(git(root, "rev-parse", "--show-toplevel").rstrip(b"\n"))).resolve()
    if actual_root != root.resolve():
        raise BaselineError("Baseline mode requires the actual Git worktree root.")
    head = git(root, "rev-parse", "--verify", "HEAD").decode("ascii").strip()
    resolved_base = git(root, "rev-parse", "--verify", "--end-of-options", base + "^{commit}").decode("ascii").strip()
    if resolved_base != head:
        raise BaselineError("Baseline mode requires --base to resolve to the starting HEAD.")
    git_dir = Path(os.fsdecode(git(root, "rev-parse", "--absolute-git-dir").rstrip(b"\n"))).resolve()
    common_dir = Path(os.fsdecode(git(root, "rev-parse", "--git-common-dir").rstrip(b"\n")))
    common_dir = (root / common_dir).resolve()
    scope = root / scope_path
    try:
        relative = safe_path(scope.relative_to(root).as_posix())
    except ValueError as exc:
        raise BaselineError("Scope must be inside the worktree.") from exc
    state = worktree_state(root, relative)
    if state is None or state["mode"] == "120000":
        raise BaselineError("Baseline scope must be an existing regular file.")
    return {"root": str(actual_root), "git_dir": str(git_dir), "common_dir": str(common_dir),
            "head": head, "scope_path": relative, "scope_sha256": state["sha256"]}


def snapshot(root: Path, context: dict, extra_paths: set[str] | None = None) -> dict:
    # Include HEAD paths even if already staged for deletion; index paths even
    # if missing in the working tree; and visible untracked paths.
    head_paths = set()
    for entry in records(git(root, "ls-tree", "-r", "-z", context["head"])):
        meta, raw = entry.split(b"\t", 1)
        mode, kind, oid = meta.split()
        if kind != b"blob":
            raise BaselineError("Submodules or unsupported tree entries require review.")
        head_paths.add(path_text(raw))
    index = {}
    for entry in records(git(root, "ls-files", "--stage", "-z")):
        meta, raw = entry.split(b"\t", 1)
        mode, oid, stage = meta.decode("ascii").split()
        if stage != "0" or mode not in {"100644", "100755", "120000"}:
            raise BaselineError("Unmerged index or unsupported entry requires review.")
        index[path_text(raw)] = {"mode": mode, "oid": oid}
    for entry in records(git(root, "ls-files", "-v", "-z")):
        if entry[:1] != b"H":
            raise BaselineError("Sparse, assume-unchanged or nonstandard index flags require review.")
    untracked = {path_text(raw) for raw in records(git(root, "ls-files", "--others", "--exclude-standard", "-z"))}
    dirty = set()
    for entry in records(git(root, "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all")):
        if len(entry) < 4 or entry[2:3] != b" " or b"R" in entry[:2] or b"C" in entry[:2]:
            raise BaselineError("Unsupported Git status entry.")
        dirty.add(path_text(entry[3:]))
    paths = head_paths | set(index) | untracked | (extra_paths or set())
    if not dirty <= paths:
        raise BaselineError("Git status and visible paths disagree.")
    states = {}
    for path in sorted(paths):
        state = {"index": index.get(path), "worktree": worktree_state(root, path)}
        if state["index"] is not None or state["worktree"] is not None or path in head_paths:
            states[path] = state
    return {"paths": states, "dirty": sorted(dirty)}


def stable_snapshot(root: Path, base: str, scope_path: Path, extra_paths: set[str] | None = None) -> tuple[dict, dict]:
    context = resolve_context(root, base, scope_path)
    first = snapshot(root, context, extra_paths)
    second = snapshot(root, context, extra_paths)
    if first != second or context != resolve_context(root, base, scope_path):
        raise BaselineError("Worktree or scope changed while measuring; retry on a quiescent workspace.")
    return context, first


def outside_workspace(path: Path, context: dict) -> Path:
    if path.is_symlink():
        raise BaselineError("Baseline path must not be a symlink.")
    path = path.resolve()
    if any(path.is_relative_to(Path(context[key])) for key in ("root", "git_dir", "common_dir")):
        raise BaselineError("Keep the baseline outside the worktree and Git metadata.")
    return path


def capture(
    root: Path, base: str, scope_path: Path, destination: Path, expected_scope: str,
) -> dict:
    context, state = stable_snapshot(root, base, scope_path)
    if context["scope_sha256"] != expected_scope:
        raise BaselineError("Scope changed after parsing; capture refused.")
    destination = outside_workspace(destination, context)
    payload = {"version": 1, "context": context, **state}
    envelope = {**payload, "sha256": digest(payload)}
    # Exclusive creation: never overwrite an earlier baseline.
    raw = json.dumps(envelope, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
    fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
    except OSError:
        destination.unlink(missing_ok=True)
        raise
    return {"status": "PASS", "baseline": str(destination), "head": context["head"],
            "preexisting_paths": state["dirty"], "sha256": envelope["sha256"]}


def validate_baseline(payload: object) -> dict:
    if not isinstance(payload, dict) or set(payload) != {"version", "context", "paths", "dirty", "sha256"}:
        raise BaselineError("Malformed baseline envelope.")
    if type(payload["version"]) is not int or payload["version"] != 1:
        raise BaselineError("Unsupported baseline version.")
    if payload["sha256"] != digest({k: v for k, v in payload.items() if k != "sha256"}):
        raise BaselineError("Baseline digest mismatch.")
    paths = payload["paths"]
    dirty = payload["dirty"]
    if not isinstance(paths, dict) or not isinstance(dirty, list) or any(not isinstance(p, str) for p in dirty):
        raise BaselineError("Malformed baseline paths.")
    if len(set(dirty)) != len(dirty) or not set(dirty) <= set(paths):
        raise BaselineError("Malformed baseline dirty paths.")
    for path, state in paths.items():
        safe_path(path)
        if not isinstance(state, dict) or set(state) != {"index", "worktree"}:
            raise BaselineError("Malformed path state.")
        for key, hash_key, pattern in (
            ("index", "oid", r"(?:[0-9a-f]{40}|[0-9a-f]{64})"),
            ("worktree", "sha256", r"[0-9a-f]{64}"),
        ):
            value = state[key]
            if value is not None and (
                not isinstance(value, dict) or set(value) != {"mode", hash_key}
                or value["mode"] not in ("100644", "100755", "120000")
                or not isinstance(value[hash_key], str) or not re.fullmatch(pattern, value[hash_key])
            ):
                raise BaselineError("Malformed path fingerprint.")
    return payload


def unique_object(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise BaselineError("Duplicate baseline JSON key.")
        result[key] = value
    return result


def compare(
    root: Path, base: str, scope_path: Path, source: Path, expected_scope: str,
) -> tuple[list[tuple[str, str]], dict]:
    context = resolve_context(root, base, scope_path)
    if context["scope_sha256"] != expected_scope:
        raise BaselineError("Scope changed after parsing; comparison refused.")
    source = outside_workspace(source, context)
    raw = source.read_bytes()
    payload = validate_baseline(json.loads(raw, object_pairs_hook=unique_object))
    if context != payload["context"]:
        raise BaselineError("Baseline worktree, HEAD or frozen scope does not match.")
    before = payload["paths"]
    current_context, current = stable_snapshot(root, base, scope_path, set(before))
    if current_context != context or source.read_bytes() != raw:
        raise BaselineError("Baseline or worktree context changed during comparison.")
    after = current["paths"]
    dirty = set(payload["dirty"])
    changes = []
    comparisons = {"preexisting_unchanged": [], "modified_preexisting": [], "new_changes": []}
    empty = {"index": None, "worktree": None}
    for path in sorted(set(before) | set(after)):
        if path == context["scope_path"]:
            continue
        old, new = before.get(path, empty), after.get(path, empty)
        if old == new:
            if path in dirty:
                comparisons["preexisting_unchanged"].append(path)
            continue
        comparisons["modified_preexisting" if path in dirty else "new_changes"].append(path)
        # A disappearance in either layer is conservatively a deletion.
        # Staging a pre-existing untracked file is a modification.
        deleted = any(old[k] is not None and new[k] is None for k in empty)
        added = all(old[k] is None for k in empty)
        changes.append(("D" if deleted else "A" if added else "M", path))
    return changes, comparisons
