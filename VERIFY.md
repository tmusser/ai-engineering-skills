# Verify prove-universe

## Verify gate

Status: REVIEW_REQUIRED

The repository gate flags the new test file. Both normal and strict results appear below.
The reviewed diff uses upstream base `62deaed5c54a8dbfc83c8caf1d31843c48d5eafe`.
Two pre-existing bytecode files were present during verification and excluded from commits.

## Build note

- `SPEC.md` preserves the supplied contract with explicit compatibility seams and invalid-if constraints.
- `skills/prove-universe/SKILL.md` and `templates/UNIVERSE_PROOF.md` define the incremental probe workflow.
- `scripts/data_model_gate.py` checks ledger math and SQL. `tests/test_data_model_gate.py` exercises the CLI.
- `docs/recipes.md` and `docs/skill-map.md` route SQL builds to the skill.
- The requested [README callout](README.md#prove-the-population-as-you-build-sql) shows how
  200 duplicated customers can hide 200 missing customers. It explains adoption, the standalone
  command, and the separate post-build Data Trust Pass.
- Existing assertions, gate logic, installer behavior, and audit schemas are unchanged.
- SQL scanning separates parenthesized queries and assumes simple unquoted aliases.
  No production data was queried.

## Additional regression checks

All six cases reproduced before the fix. Seven assertions failed because the status
case covers both failure and review. The optional probe-output test also failed
before implementation.

- A row-preserving left join must keep the parent's distinct count. The parent can have repeated keys.
- An expanding one-to-many left join needs a step explanation. A one-word drop note fails.
- Recorded failures and reviews propagate to the gate.
- An unguarded subquery alias in WHERE and an explicit lack of a reference trigger review.
- `--require-probe-output` checks pasted aggregate counts for every step. This checks
  transcription only. A two-word minimum cannot establish the quality of a reason,
  and absence of a reference is recognized by common phrases.

## Test review

All eight contract scenarios use CLI subprocesses and check status and exit codes.
Four independent strict-review cases each waive one finding and assert the other remains.
The anchor test rejects an unrelated waiver, accepts S0 for null keys, and still rejects
a duplication ratio above one. The original orphan and combined waiver assertions remain.

CI uses standard-library discovery without installing pytest. The original pytest
import broke discovery. The tests now use `unittest.TestCase`, temporary directories,
and subtests for rejection, waiver, status, and probe cases. Both
runners execute the same assertions. No workflow or dependency changes were needed.

## Environment

The original base passed 308 tests and 69 subtests. After updating to upstream,
10 data freeze tests failed because the macOS temporary directory traversed the `/var` symlink, which the data freeze
tests reject. Resolving the same directory to its physical path preserves those checks.
No test was skipped. Run the commands below in one shell.

```bash
export PYTHONDONTWRITEBYTECODE=1
export TMPDIR="$(cd "$TMPDIR" && pwd -P)"
export PROOFS="$(mktemp -d)"
python - <<'PY'
import os, runpy
from pathlib import Path
fixtures = runpy.run_path("tests/test_data_model_gate.py")
for name in ("VALID", "REVIEW"):
    (Path(os.environ["PROOFS"]) / name).write_text(fixtures[name])
PY
```

## Command evidence

The empty template and strict data review must exit 1. Their evidence records
describe the observed rejection. All other acceptance commands must exit 0.

### Focused tests

```text
$ python -m pytest -q tests/test_data_model_gate.py
...............                                    [100%]
15 passed, 22 subtests passed in 4.02s
Exit 0
```

### Empty template

```text
$ python scripts/data_model_gate.py --ledger templates/UNIVERSE_PROOF.md
DATA MODEL GATE: FAIL
Universe: FAIL - 1 findings
Changed files: none
Failures:
- INVALID [-] Empty value or placeholder in proof
Exit 1
```

### Branching ledger

```text
$ python scripts/data_model_gate.py --ledger "$PROOFS/VALID"
DATA MODEL GATE: PASS
Universe: PASS - 0 findings
Changed files: none
Exit 0
```

### Review default

```text
$ python scripts/data_model_gate.py --ledger "$PROOFS/REVIEW"
DATA MODEL GATE: REVIEW_REQUIRED
Universe: REVIEW_REQUIRED - 2 findings
Changed files: none
Review required:
- ZERO_DROP [S1] Filter removed no rows
- LOW_MATCH [S2] Match rate 2.0% below 5.0%
Exit 0
```

### Strict review

```text
$ python scripts/data_model_gate.py --ledger "$PROOFS/REVIEW" --strict-review
DATA MODEL GATE: REVIEW_REQUIRED
Universe: REVIEW_REQUIRED - 2 findings
Changed files: none
Review required:
- ZERO_DROP [S1] Filter removed no rows
- LOW_MATCH [S2] Match rate 2.0% below 5.0%
Exit 1
```

### Compile validator

```text
$ PYTHONPYCACHEPREFIX="$PROOFS" python -m py_compile scripts/validate_repo.py
Exit 0
```

### Compile installer

```text
$ PYTHONPYCACHEPREFIX="$PROOFS" python -m py_compile scripts/install_claude_code.py
Exit 0
```

### Repository validation

```text
$ python scripts/validate_repo.py
Validation passed.
Checked 55 required files.
Checked 18 required docs.
Checked 13 required scripts.
Checked 20 required skills.
Exit 0
```

### Markdown lint

```text
$ npx --offline markdownlint-cli2 --no-globs README.md SPEC.md VERIFY.md docs/recipes.md docs/skill-map.md skills/prove-universe/SKILL.md templates/UNIVERSE_PROOF.md
markdownlint-cli2 v0.23.0 (markdownlint v0.41.0)
Finding: README.md SPEC.md VERIFY.md docs/recipes.md docs/skill-map.md skills/prove-universe/SKILL.md templates/UNIVERSE_PROOF.md !node_modules/** !.git/**
Linting: 7 file(s)
Summary: 0 error(s)
Exit 0
```

### Whitespace

```text
$ git diff --check 62deaed
Exit 0
```

### Standard-library discovery

```text
$ python -S -m unittest discover tests -p test_data_model_gate.py
Ran 15 tests in 3.582s

OK
Exit 0
$ python -m unittest discover tests
Ran 489 tests in 114.007s

OK
Exit 0
```

### Earlier CI discovery without pytest

Local Python 3.12.4, with the environment settings above. The Step Summary
diagnostic also appears during a successful run of the launch-failure test.

```text
$ python -m venv --without-pip "$PROOFS/clean"
$ source "$PROOFS/clean/bin/activate"
$ python -c 'import importlib.util; assert importlib.util.find_spec("pytest") is None'
$ python -m unittest discover tests
Ran 481 tests in 98.579s

OK
Exit 0
$ deactivate
```

### Full suite summary

```text
$ python -m pytest -q --tb=short
491 passed, 248 subtests passed in 115.41s (0:01:55)
Exit 0
```

## Structured verification evidence

```json
{
  "schema_version": 1,
  "checks": [
    {
      "check": "Focused tests",
      "command": "python -m pytest -q tests/test_data_model_gate.py",
      "exit_code": 0,
      "evidence_source": "command",
      "status": "PASS",
      "evidence": "15 passed, 22 subtests passed in 4.02s",
      "recorded_at": "2026-12-28T18:48:56.824943+00:00"
    },
    {
      "check": "Empty template",
      "command": "python scripts/data_model_gate.py --ledger templates/UNIVERSE_PROOF.md",
      "exit_code": 1,
      "evidence_source": "artifact",
      "status": "PASS",
      "evidence": "Expected rejection. - INVALID [-] Empty value or placeholder in proof",
      "recorded_at": "2026-12-28T18:23:03.264509+00:00"
    },
    {
      "check": "Branching ledger",
      "command": "python scripts/data_model_gate.py --ledger \"$PROOFS/VALID\"",
      "exit_code": 0,
      "evidence_source": "command",
      "status": "PASS",
      "evidence": "Changed files: none",
      "recorded_at": "2026-12-28T18:23:03.334591+00:00"
    },
    {
      "check": "Review default",
      "command": "python scripts/data_model_gate.py --ledger \"$PROOFS/REVIEW\"",
      "exit_code": 0,
      "evidence_source": "command",
      "status": "PASS",
      "evidence": "- LOW_MATCH [S2] Match rate 2.0% below 5.0%",
      "recorded_at": "2026-12-28T18:23:03.411916+00:00"
    },
    {
      "check": "Strict review",
      "command": "python scripts/data_model_gate.py --ledger \"$PROOFS/REVIEW\" --strict-review",
      "exit_code": 1,
      "evidence_source": "artifact",
      "status": "PASS",
      "evidence": "Expected rejection. - LOW_MATCH [S2] Match rate 2.0% below 5.0%",
      "recorded_at": "2026-12-28T18:23:03.482389+00:00"
    },
    {
      "check": "Compile validator",
      "command": "PYTHONPYCACHEPREFIX=\"$PROOFS\" python -m py_compile scripts/validate_repo.py",
      "exit_code": 0,
      "evidence_source": "command",
      "status": "PASS",
      "evidence": "No diagnostics",
      "recorded_at": "2026-12-28T18:23:03.783096+00:00"
    },
    {
      "check": "Compile installer",
      "command": "PYTHONPYCACHEPREFIX=\"$PROOFS\" python -m py_compile scripts/install_claude_code.py",
      "exit_code": 0,
      "evidence_source": "command",
      "status": "PASS",
      "evidence": "No diagnostics",
      "recorded_at": "2026-12-28T18:23:03.917524+00:00"
    },
    {
      "check": "Repository validation",
      "command": "python scripts/validate_repo.py",
      "exit_code": 0,
      "evidence_source": "command",
      "status": "PASS",
      "evidence": "Checked 20 required skills.",
      "recorded_at": "2026-12-28T18:23:04.114458+00:00"
    },
    {
      "check": "Markdown lint",
      "command": "npx --offline markdownlint-cli2 --no-globs README.md SPEC.md VERIFY.md docs/recipes.md docs/skill-map.md skills/prove-universe/SKILL.md templates/UNIVERSE_PROOF.md",
      "exit_code": 0,
      "evidence_source": "command",
      "status": "PASS",
      "evidence": "Summary: 0 error(s)",
      "recorded_at": "2026-12-28T18:23:08.611927+00:00"
    },
    {
      "check": "Whitespace",
      "command": "git diff --check 62deaed",
      "exit_code": 0,
      "evidence_source": "command",
      "status": "PASS",
      "evidence": "No diagnostics",
      "recorded_at": "2026-12-28T18:23:08.668133+00:00"
    },
    {
      "check": "Full suite",
      "command": "python -m pytest -q --tb=short",
      "exit_code": 0,
      "evidence_source": "command",
      "status": "PASS",
      "evidence": "491 passed, 248 subtests passed in 115.41s (0:01:55)",
      "recorded_at": "2026-12-28T18:48:56.824943+00:00"
    },
    {
      "check": "CI discovery without pytest",
      "command": "python -m unittest discover tests",
      "exit_code": 0,
      "evidence_source": "command",
      "status": "PASS",
      "evidence": "Ran 481 tests in 98.579s OK",
      "recorded_at": "2026-12-28T18:30:35.155424+00:00"
    },
    {
      "check": "Standard-library focused tests",
      "command": "python -S -m unittest discover tests -p test_data_model_gate.py",
      "exit_code": 0,
      "evidence_source": "command",
      "status": "PASS",
      "evidence": "Ran 15 tests in 3.582s OK",
      "recorded_at": "2026-12-28T18:48:56.824943+00:00"
    },
    {
      "check": "Standard-library discovery",
      "command": "python -m unittest discover tests",
      "exit_code": 0,
      "evidence_source": "command",
      "status": "PASS",
      "evidence": "Ran 489 tests in 114.007s OK",
      "recorded_at": "2026-12-28T18:48:56.824943+00:00"
    }
  ]
}
```

## Repository gate

```text
$ python scripts/verify_gate.py --base 62deaed5c54a8dbfc83c8caf1d31843c48d5eafe
VERIFY GATE: REVIEW_REQUIRED
Spec: PASS - compatibility seams and invalid-if constraints detected.
Verify: REVIEW_REQUIRED - verify gate status REVIEW_REQUIRED.
Structured-evidence: PASS - 14 structured verification check(s) validated.
Diff: REVIEW_REQUIRED - test file(s) touched: tests/test_data_model_gate.py
Changed files:
- M README.md
- A SPEC.md
- A VERIFY.md
- M docs/recipes.md
- M docs/skill-map.md
- A scripts/data_model_gate.py
- A skills/prove-universe/SKILL.md
- A templates/UNIVERSE_PROOF.md
- A tests/test_data_model_gate.py
- A scripts/__pycache__/build_context_index.cpython-312.pyc
- A scripts/__pycache__/install_common.cpython-312.pyc
Review required:
- VERIFY.md requests REVIEW_REQUIRED
- tests changed: tests/test_data_model_gate.py
Review reason codes:
- [VERIFY_REVIEW_REQUESTED] evidence: VERIFY.md requests REVIEW_REQUIRED
- [TESTS_CHANGED] change_control: tests changed: tests/test_data_model_gate.py
Exit 0
```

```text
$ python scripts/verify_gate.py --base 62deaed5c54a8dbfc83c8caf1d31843c48d5eafe --strict-review
VERIFY GATE: REVIEW_REQUIRED
Spec: PASS - compatibility seams and invalid-if constraints detected.
Verify: REVIEW_REQUIRED - verify gate status REVIEW_REQUIRED.
Structured-evidence: PASS - 14 structured verification check(s) validated.
Diff: REVIEW_REQUIRED - test file(s) touched: tests/test_data_model_gate.py
Changed files:
- M README.md
- A SPEC.md
- A VERIFY.md
- M docs/recipes.md
- M docs/skill-map.md
- A scripts/data_model_gate.py
- A skills/prove-universe/SKILL.md
- A templates/UNIVERSE_PROOF.md
- A tests/test_data_model_gate.py
- A scripts/__pycache__/build_context_index.cpython-312.pyc
- A scripts/__pycache__/install_common.cpython-312.pyc
Review required:
- VERIFY.md requests REVIEW_REQUIRED
- tests changed: tests/test_data_model_gate.py
Review reason codes:
- [VERIFY_REVIEW_REQUESTED] evidence: VERIFY.md requests REVIEW_REQUIRED
- [TESTS_CHANGED] change_control: tests changed: tests/test_data_model_gate.py
Exit 1
```
