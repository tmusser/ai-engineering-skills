# Unified CLI

`aes` (or `python scripts/aes.py` from a checkout) provides one thin command surface for the repository's existing deterministic tools.

It is a dispatcher, not a workflow engine. It does not infer the right route, auto-chain commands, reinterpret statuses, or replace the child tools' own help and exit-code contracts.

## Usage

```bash
python scripts/aes.py <command> [args...]
```

Available commands:

| Command | Delegates to | Purpose |
| --- | --- | --- |
| `doctor` | `scripts/workflow_doctor.py` | Inspect current workflow state and print the safest next move. |
| `spec` | `scripts/spec_gate.py` | Check whether `SPEC.md` is concrete enough to serve as an auditable contract. |
| `scope` | `scripts/scope_gate.py` | Enforce `SCOPE.md` against the live Git diff or an optional frozen worktree baseline. |
| `loop` | `scripts/loop_gate.py` | Check retry limits or explicitly reserve and reconcile an attempt. |
| `lineage` | `scripts/check_contract_lineage.py` | Check optional contract identity across durable workflow artifacts. |
| `consistency` | `scripts/check_artifact_consistency.py` | Check durable workflow artifacts for cross-artifact contradictions. |
| `change-proof` | `scripts/change_proof.py` | Validate optional baseline-to-post-change proof evidence. |
| `sensitivity` | `scripts/test_sensitivity.py` | Validate optional targeted fault-injection test-sensitivity evidence. |
| `drift` | `scripts/check_skill_install.py` | Check installed Claude/Codex skills against their install snapshot and this repo. |
| `verify` | `scripts/verify_gate.py` | Run the deterministic verification gate. |
| `capture` | `scripts/capture_evidence.py` | Execute one explicit command and emit schema-v1 evidence. |
| `import-evidence` | `scripts/import_evidence.py` | Preview or append fresh captured evidence to VERIFY.md. |
| `evidence` | `scripts/render_pr_evidence.py` | Render workflow artifacts and optional AC-ID evidence coverage into PR-ready Markdown. |
| `summary` | `scripts/render_github_step_summary.py` | Publish workflow evidence, optionally enforce scope and/or verify gates. |
| `context` | `scripts/context_pack.py` | Generate an integrity-aware context packet. |
| `eco` | `scripts/eco_budget.py` | Budget selected bytes; optionally require sources, proof anchors, and full Markdown sections. |
| `manifest` | `scripts/context_manifest.py` | Propose a reviewable SPEC-backed coverage manifest. |
| `decisions` | `scripts/check_decision_ledger.py` | Check optional decision history and supersession integrity. |
| `files` | `scripts/file_ledger.py` | Propose and query a reviewed file-purpose navigation ledger. |
| `data` | `scripts/data_freeze.py` | Freeze, check and diff explicit data and calculation context. |
| `install` | `install.sh` | Install or uninstall skills through the existing wrapper. |

Arguments after the command are forwarded unchanged.

For command-specific options, use the delegated help directly through the dispatcher:

```bash
python scripts/aes.py doctor --help
python scripts/aes.py spec --help
python scripts/aes.py scope --help
python scripts/aes.py loop --help
python scripts/aes.py loop begin --help
python scripts/aes.py loop finish --help
python scripts/aes.py loop status --help
python scripts/aes.py lineage --help
python scripts/aes.py consistency --help
python scripts/aes.py change-proof --help
python scripts/aes.py sensitivity --help
python scripts/aes.py drift --help
python scripts/aes.py verify --help
python scripts/aes.py capture --help
python scripts/aes.py import-evidence --help
python scripts/aes.py evidence --help
python scripts/aes.py summary --help
python scripts/aes.py context --help
python scripts/aes.py eco --help
python scripts/aes.py manifest --help
python scripts/aes.py decisions --help
python scripts/aes.py files --help
python scripts/aes.py install --help
```

## Examples

Review an optional durable decision ledger without editing it:

```bash
python scripts/aes.py decisions --decisions DECISIONS.md --format json
```

Inspect a task before continuing:

```bash
python scripts/aes.py doctor --base origin/main
```

Check whether the active specification is auditable:

```bash
python scripts/aes.py spec --strict-review
```

Enforce frozen write scope:

```bash
python scripts/aes.py scope --base origin/main --strict-review
```

For a dirty worktree, capture an optional baseline before edits and compare the
session delta against the frozen scope (see [scope gate](scope-gate.md#optional-dirty-worktree-baseline)):

```bash
python scripts/aes.py scope --base HEAD --capture-baseline /tmp/task-scope.json
python scripts/aes.py scope --base HEAD --baseline /tmp/task-scope.json
```

Check a repeated repair before another attempt (see [loop governance](loop-governance.md)):

```bash
python scripts/aes.py loop examples/bounded-loop.json
```

Inspect remaining budget and any pending reservation without writing:

```bash
python scripts/aes.py loop status examples/bounded-loop.json
```

See [loop governance](loop-governance.md#optional-durable-attempt-reservations) for explicit begin/finish operations.

Check optional execution-contract lineage:

```bash
python scripts/aes.py lineage --format json
```

Check cross-artifact consistency:

```bash
python scripts/aes.py consistency --format json
```

Validate baseline-to-post-change proof evidence:

```bash
python scripts/aes.py change-proof --base origin/main --format json
```

Validate targeted test sensitivity evidence:

```bash
python scripts/aes.py sensitivity --format json
```

Check a Claude Code skill installation for drift:

```bash
python scripts/aes.py drift --target claude
```

Run deterministic verification:

```bash
python scripts/aes.py verify --base origin/main --format json
```

Capture command evidence (see [command evidence capture](command-evidence-capture.md)):

```bash
python scripts/aes.py capture --criterion AC-2 -- python -m unittest tests.test_export
```

Preview an evidence import (see [command evidence capture](command-evidence-capture.md)):

```bash
python scripts/aes.py import-evidence /tmp/export-check.json
```

Render a review summary:

```bash
python scripts/aes.py evidence --base origin/main --output /tmp/PR_EVIDENCE.md
```

Publish workflow evidence to GitHub Step Summary:

```bash
python scripts/aes.py summary --base origin/main
```

Generate a small context packet:

```bash
python scripts/aes.py context "fix export behavior" --budget 500
```

Install the starter workflow for Codex:

```bash
python scripts/aes.py install \
  --codex-user \
  --only mini-spec,scope-freeze,build-one,verify-contract,handoff
```

## Contract

The unified CLI intentionally has a small contract:

1. Resolve one known command.
2. Forward all remaining arguments without translation.
3. Stream the child process output directly.
4. Return the child process exit code unchanged.
5. Use the same Python interpreter for Python-backed tools.
6. Use the existing `install.sh` wrapper for install behavior rather than duplicating its target-selection logic.

The only dispatcher-owned error states are command-surface errors:

- unknown command: exit `2`
- missing target, missing `sh` for install, or process launch failure: exit `127`

## Working-directory behavior

Python-backed commands inherit the caller's working directory. This matters because `doctor`, `spec`, `scope`, `lineage`, `consistency`, `change-proof`, `sensitivity`, `drift`, `verify`, `evidence`, and `summary` inspect either the active repository or explicitly selected install target.

The `install` command runs `install.sh` from the AI Engineering Skills repository root because the existing shell wrapper resolves its installer scripts relative to that root.

## Standalone CLI

Install from Git with Python 3.11+ and pipx (or use pip in a dedicated virtual
environment). No runtime Python dependencies are required.

```bash
pipx install git+https://github.com/tmusser/ai-engineering-skills.git
cd /path/to/your/project
aes doctor
aes verify --base origin/main
```

For reproducibility, append `@<reviewed-tag-or-commit>` to the Git URL.
The package is a development build, not a published PyPI release. Git must
still be available for Git-backed gates, and the install command requires
a POSIX shell.

The `aes` entry point delegates to the same dispatcher as
`python scripts/aes.py`. Arguments and existing exit statuses are unchanged.
The checkout invocation continues to work without installing the package.

The bundled skills and templates are inert until you explicitly install them:

```bash
aes install --codex-project "$(pwd)" --only mini-spec,verify-contract --dry-run
aes install --codex-project "$(pwd)" --only mini-spec,verify-contract
```

Use absolute project paths with `aes install` because the existing wrapper
runs from the tooling root. Wheel-installed skills record an unknown source
Git commit rather than incorrectly attributing them to the consumer project;
their content hashes still identify the installed files. Generated Python
bytecode caches are not part of skill content or copied by the installer.
Older manifests that included caches may require review before reinstalling.

The context command retains its tooling-root default (bundled reference
material when installed). To scan or refresh your own project's context,
explicitly pass `aes context --root .` with the appropriate task/options.

## Boundaries

The dispatcher does **not**:

- decide which workflow level a task needs;
- invoke several commands automatically;
- turn `REVIEW_REQUIRED` into success or failure;
- rewrite child arguments;
- merge evidence from separate tools;
- create a new workflow-state format;
- install agent skills as a side effect of installing the CLI;
- make a tool safer merely because it is invoked through `aes.py`.

The existing tools remain the sources of truth for their own semantics.

## Retrieve guidance for local changes

Run `aes context --changed` from the project root for a read-only list, or
`aes context --changed "review exports"` to append it to a normal packet.
Use `--root PATH` to select another Git root. This mode requires a HEAD commit.

Add an optional field to an active entry in root-level `DECISIONS.md` or
`GOTCHAS.md`, for example `- Applies to: src/export/**, tests/test_export.py`.
Use comma-separated, case-sensitive repository paths with forward slashes.
Only a trailing `/**` matches descendants. Other paths match literally.

The lookup compares the working tree with HEAD, including deletions, both
sides of renames and non-ignored untracked files. Each match shows the first
matching path, source line and consequence or safe path. Unscoped entries,
resolved gotchas, superseded decisions and symlinked ledgers are skipped.
These advisory lines sit outside the selected-context budget and do not
validate the ledger or change packet status. Use `aes decisions` for validation.
