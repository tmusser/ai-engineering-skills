# Documentation

[Back to the project](../README.md)

Start with the [quickstart](../README.md#try-it-in-60-seconds), then open the
guide that matches your task. Installing a skill makes it available; it does not
make it a required workflow stage.

## Install and choose a route

| Need | Guide |
| ---- | ----- |
| Install, update, or remove skills | [Claude Code](claude-code-installation.md) · [Codex CLI](codex-installation.md) |
| Choose a copy-paste install set | [Bundles](bundles.md) |
| Decide how much process a task needs | [Ceremony budget](ceremony-budget.md) |
| Set recurring operator defaults | [Operator profile](operator-profile.md) |
| Find a skill by purpose | [Skill map](skill-map.md) |
| Follow a workflow for a concrete task | [Recipes](recipes.md) |

## Inspect and verify work

| Need | Guide |
| ---- | ----- |
| Find deterministic tool commands | [Unified CLI](unified-cli.md) |
| Inspect current workflow state | [Workflow doctor](workflow-doctor.md) |
| Check a specification or frozen write scope | [Spec gate](spec-gate.md) · [Scope gate](scope-gate.md) |
| Challenge a spec's acceptance criteria before coding | [Spec falsifier example](../examples/spec-falsifier/README.md) |
| Enforce an expected patch-size tripwire | [Diff budget](diff-budget.md) |
| Check artifact identity or installed-skill drift | [Contract lineage](contract-lineage.md) · [Install drift](skill-install-drift.md) |
| Check durable artifacts for contradictions | [Artifact consistency](artifact-consistency.md) |
| Preserve analysis inputs and calculation provenance | [Optional data freeze](data-freeze.md) |
| Keep consequential decisions traceable across sessions | [Decision ledger](decision-ledger.md) |
| Prove an intended behavior changed from a recorded baseline | [Baseline → Change → Proof](change-proof.md) |
| Prove a targeted test can detect its protected behavior | [Test sensitivity](test-sensitivity.md) |
| Capture evidence directly from command execution | [Command evidence capture](command-evidence-capture.md) |
| Prepare evidence for review | [PR evidence summary](pr-evidence-summary.md) |
| Understand why a gate requires review | [REVIEW_REQUIRED taxonomy](review-required-taxonomy.md) |
| Publish existing evidence in CI | [GitHub Action](github-action.md) · [Step Summary](github-step-summary.md) |

## Keep context and autonomy bounded

| Need | Guide |
| ---- | ----- |
| Load only the relevant workflow guidance | [Context isolation](context-isolation.md) · [Route steering](context-route-steering.md) |
| Build a context packet | [Context hydration](context-hydration.md) |
| Find which files matter before loading them | [File-purpose ledger](file-ledger.md) |
| Budget context for inexpensive models | [Eco mode and sufficiency checks](eco-mode.md#context-sufficiency-optional) |
| Decide what should survive a session | [Persistence horizons](context-persistence-horizons.md) |
| Trust a handoff in a fresh session | [Fresh-session trust](fresh-session-trust.md) |
| Recover from repeated loops | [Loop governance](loop-governance.md) |
| Run an isolated worktree task | [Worktree agent run](worktree-agent-run.md) |
| Bound a scheduled or delegated worker | [Agent-worker safety](agent-worker-safety.md) |

## Examples and evidence

* [Failure-to-Proof showcase](../examples/failure-to-proof/README.md): one-command, no-provider demo showing a passing but incomplete suite, an unverified acceptance criterion, and the corrected regression proof.

* [Small dashboard](../examples/small-dashboard-poc.md),
  [ML model](../examples/ml-model-poc.md), and
  [agent worker](../examples/agent-worker-poc.md): concrete workflow artifacts.
* [Runnable examples](../examples/): inspect the scenario folders, or run
  `python scripts/run_runnable_examples.py` from the repository root.
* [Benchmark findings](benchmark-findings.md): what the pilot evidence supports.
* [Context-to-action case study](case-study-context-to-action-skills.md): applied
  workflow experience.
* [Limitations](../LIMITATIONS.md): where skills and evidence can still fail.

For changes to this repository, see [Contributing](../CONTRIBUTING.md).
For version history, see the [changelog](../CHANGELOG.md) and
[release notes](releases/README.md).
