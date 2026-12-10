# Deterministic Scope Gate

`scope-freeze` defines the write boundary. `scripts/scope_gate.py` compares that
persisted boundary with the live Git diff so an agent cannot treat the scope block
as a completion-time suggestion.

## Run it

Persist the canonical scope block as `SCOPE.md`, then run:

```bash
python scripts/scope_gate.py --base origin/main
```

Machine-readable output is available for CI and composed tooling:

```bash
python scripts/scope_gate.py \
  --base origin/main \
  --format json
```

Use `--strict-review` when `REVIEW_REQUIRED` should return exit code 2.

## Status semantics

- `PASS` — every governed changed path is allowed and no declared review trigger fired.
- `FAIL` — a changed path escaped allowed writes, touched a read-only or forbidden
  path, exceeded a declared file budget, or violated a declared rename/deletion rule.
- `REVIEW_REQUIRED` — the contract or Git state could not be established, or an
  observable declared review trigger fired.

Default exit codes are 0 for `PASS`, 1 for `FAIL`, and 0 for `REVIEW_REQUIRED`.
With `--strict-review`, `REVIEW_REQUIRED` returns 2.

## Enforceable contract

The gate reads the canonical fields emitted by `scope-freeze`:

```text
SCOPE FREEZE
Task: add bounded parser behavior
Allowed writes:
- src/parser.py
- tests/test_parser.py
Read-only:
- docs/**
Forbidden:
- .env
- migrations/**

Review required if:
- tests changed
- dependencies changed
- .github/workflows/**

Max files changed: 3
Renames allowed: no
Deletions allowed: no

Stop when: parser behavior and focused tests are complete
Invalid if: any write escapes the declared paths
```

Path entries support exact paths, directory prefixes, and shell-style glob patterns.
Repo-wide catch-all patterns (`*`, `**`, `**/*`) are syntactically valid globs to
the gate, but `scope-freeze` prohibits them in `Allowed writes` because they erase
the blast-radius boundary. Enumerate the narrowest relevant prefixes instead and
use `Max files changed` when a task legitimately spans several areas.

The scope artifact itself is excluded from its own write boundary so creating or
updating `SCOPE.md` does not self-fail the gate.

`Max files changed` here is a hard scope rule: exceeding it is `FAIL`. For a
softer expected-patch-size tripwire that also covers added lines, use the optional
[SPEC implementation diff budget](diff-budget.md). Its overruns become
`REVIEW_REQUIRED` in `verify_gate.py` rather than scope failure.

Recognized review triggers include:

- `tests changed`
- `fixture/data changed`
- `fixtures changed`
- `dependencies changed`
- `workflow files changed`
- `schemas changed`
- `migrations changed`

A review-trigger entry may also be an explicit path or glob.

## Agent contract

When a route invokes `scope-freeze` and files will be modified:

1. Write `SCOPE.md` before the first implementation write.
2. Keep `Allowed writes` meaningfully narrower than the repository root; do not
   use repo-wide catch-all globs as a shortcut.
3. Do not widen the file patterns after an out-of-scope edit merely to make the
   gate pass.
4. Run the gate before declaring the slice complete.
5. On `FAIL`, stop, revert the violating write, or renegotiate scope.
6. On `REVIEW_REQUIRED`, surface the trigger and obtain the required review before
   claiming completion.

## Claim boundary

The gate enforces observable file-scope facts. It does not prove that behavior
inside an allowed file stayed under the spec ceiling, that an architectural rule
was respected, or that a forbidden semantic operation did not occur.

Non-path forbidden operations remain visible as advisory notes. Use
`verify-contract`, tests, compatibility probes, and human review for semantic
boundaries.

The gate also does not currently reject an overly broad but syntactically valid
`Allowed writes` glob. That boundary is part of the `scope-freeze` contract and
must be reviewed as such. The contract is not tamper-proof against an actor
authorized to rewrite `SCOPE.md`; its purpose is deterministic consistency and
fail-closed agent behavior, not cryptographic policy enforcement.

## Optional dirty-worktree baseline

When a task starts in an already dirty worktree, the ordinary Git-base check
cannot distinguish existing edits from changes during the task. Use this
opt-in mode **after writing the reviewed SCOPE.md and before implementation**.
Keep the baseline at a new path outside the worktree and Git metadata.

```bash
python scripts/aes.py scope --base HEAD --capture-baseline /tmp/task-scope.json
# Perform the bounded implementation.
python scripts/aes.py scope --base HEAD --baseline /tmp/task-scope.json --format json
```

Capture exclusively creates a local schema-v1 JSON file with a SHA-256 digest,
starting HEAD, worktree identity, frozen scope bytes' digest, and per-path index
entries and worktree fingerprints. It stores no file bodies. It scans the
tracked and visible untracked files twice to detect persistent concurrent drift;
use a quiescent workspace. Large worktrees can be expensive to scan. Protect
the baseline because paths and hashes can still contain sensitive information.
Capture PASS means only that the snapshot was recorded, not that the task or
scope check passed.

Comparison separates:

- `preexisting_unchanged`: dirty paths whose recorded index and worktree states
  still match. These do not count against the session write boundary or budget.
- `modified_preexisting`: previously dirty paths with further observable changes,
  including restoring their original HEAD bytes or changing only staging.
  They are checked against all scope rules and require ownership review even
  when allowed.
- `new_changes`: other paths with a changed index or worktree fingerprint,
  including new files and deletions. They are checked against the scope contract.

Existing allowed, forbidden, read-only, file-budget and path-review rules
apply to the delta, with FAIL taking precedence over REVIEW_REQUIRED. A missing
index entry or file that was present at capture is conservatively a deletion.
A rename is represented by its source and destination path changes (both count
against the file budget). When renames are prohibited, a deletion paired with
other changes is conservatively REVIEW_REQUIRED for possible rename; snapshot
comparison cannot distinguish every rename from an independent delete/add.

The frozen scope itself is excluded from the delta, but its bytes must match.
Both capture and comparison require the explicit base to resolve to the same
starting HEAD. Do not commit, rebase, switch worktrees, widen the scope or
recapture after implementation to make a failing check pass. Use the ordinary
Git-base gate for committed branch changes. Baseline mode always exits 2 on
REVIEW_REQUIRED, even without `--strict-review`. Invalid, missing, stale or
mismatched baselines never fall back to the ordinary check.

This is temporal comparison, not identity attribution: another human or
process may have made a new change. It does not observe writes that are undone
before inspection, newly ignored files, external side effects, or non-Git file
metadata. Known baseline paths are still checked if subsequently ignored.
Sparse/assume-unchanged indexes, unmerged entries, submodules and ambiguous path
spellings require review instead of being silently exempted. The digest detects
accidental baseline modification, not a deliberate rewrite or fabricated
starting state. Preserve the original baseline for review; do not use snapshots
as permission to undo someone else's edits. The normal scope gate and its
existing exit semantics remain unchanged when no baseline is supplied.
