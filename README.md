# AI Engineering Skills

[![CI](https://github.com/tmusser/ai-engineering-skills/actions/workflows/ci.yml/badge.svg)](https://github.com/tmusser/ai-engineering-skills/actions/workflows/ci.yml)
[![MIT License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/tmusser/ai-engineering-skills)](https://github.com/tmusser/ai-engineering-skills/releases)
[![Benchmark](https://img.shields.io/badge/benchmark-agent--workflow--bench-7c3aed)](https://github.com/tmusser/agent-workflow-bench)

<!-- markdownlint-disable MD013 -->

ai-engineering-skills is the control layer for coding agents.
It keeps Claude Code, Codex CLI, and similar agents bounded, verified, and
resumable through lightweight workflow gates.

One human sets direction and boundaries; one agent executes inside them.

[Quickstart](#try-it-in-60-seconds) · [Documentation](docs/README.md) ·
[SQL proof](#prove-the-population-as-you-build-sql) · [Examples](#workflow-recipes) · [Evidence](#evidence) ·
[Contributing](CONTRIBUTING.md)

## Start here

Use this repo when a coding task benefits from bounded scope and explicit proof,
but is too small for a full PRD. Add durable handoff state only when another
session or agent must continue the work.

The default durable loop is:

```text
mini-spec -> scope-freeze -> build-one -> verify-contract -> handoff
```

That loop helps agents stop wandering, prove what changed, and leave enough state
for the next session to continue safely.

## Prove the population as you build SQL

> [!IMPORTANT]
> **Each SQL step needs evidence before the agent writes the next one.**
> For multi-step queries, dbt models, cohorts, and feature sets, run
> [`prove-universe`](skills/prove-universe/SKILL.md) inside `build-one`.
> Waiting until `verify-contract` can hide the first step that went wrong.

Suppose a report needs one row per eligible customer. A final count of 10,000
looks right. But two errors can cancel out.

| Step | Rows | Distinct customers | What happened |
| --- | ---: | ---: | --- |
| Eligible customers | 10,000 | 10,000 | One row per customer |
| Left join to addresses | 10,200 | 10,000 | 200 customers each have a second address |
| Filter on address country | 10,000 | 9,800 | 200 other customers without an address disappear |

The report now counts 200 customers twice and leaves 200 out. With stepwise
proof, the agent stops at the join and resolves which address belongs to each
customer before adding the filter.

1. Define what one row represents (the **grain**) and who belongs in the
   population (the **universe**). Bound the scan and check the starting keys
   for duplicates and nulls.
2. Run one read-only probe per filter or join. Record actual counts, unmatched
   keys, and any totals that must stay constant in the
   [universe ledger](templates/UNIVERSE_PROOF.md) before writing the next CTE.
   If the agent cannot run a probe, it stops and reports what's missing.
3. Reconcile the starting population with a trusted report or document that
   none exists. After the build, use the [Data Trust Pass](docs/recipes.md#data-trust-pass)
   to check whether the metrics support the claims.

Add `prove-universe` to the quickstart's `--only` list for SQL work. From the
repo root, check the completed ledger and SQL with the standalone gate.

```bash
python scripts/data_model_gate.py --ledger UNIVERSE_PROOF.md --sql model.sql
```

The gate checks recorded counts and flags suspicious SQL. It cannot query your
warehouse or confirm that the counts came from production. Run it separately
from `aes verify`.

## Try it in 60 seconds

Clone the repo:

```bash
git clone https://github.com/tmusser/ai-engineering-skills.git
cd ai-engineering-skills
```

Then choose one install target.

Claude Code:

```bash
./install.sh --claude-user --only mini-spec,scope-freeze,build-one,verify-contract,handoff
```

Codex CLI:

```bash
./install.sh --codex-user --only mini-spec,scope-freeze,build-one,verify-contract,handoff
```

Windows PowerShell (Claude Code, from the clone; use `python` on Windows):

```powershell
python scripts/install_claude_code.py --target user --only "mini-spec,scope-freeze,build-one,verify-contract,handoff"
```

Prompt to give an agent for a durable slice:

```text
Use mini-spec, scope-freeze, build-one, and verify-contract for this bug fix.
Add handoff only if another session must continue.
```

A durable route can leave a `SPEC.md` or equivalent contract, a verification
record, and a `HANDOFF.md` when continuation state is actually needed.

## Use in GitHub Actions

Publish workflow state and PR evidence without copying the AES reporting scripts
into the consuming repository. Use the version below after v0.9.0 is published;
until then, use the existing immutable commit
`0d955d169c4c311a7b25d08977fa15e433beceae` instead:

```yaml
- name: Check out repository
  uses: actions/checkout@v4
  with:
    fetch-depth: 0

- name: Publish AI Engineering Skills evidence
  if: always()
  # Pin the release tag or its full commit SHA.
  uses: tmusser/ai-engineering-skills@v0.9.0
  with:
    base: ${{ github.event.pull_request.base.sha }}
```

The reusable Action is reporting-only by default. To block CI, opt into
`enforce: both` (or `scope` or `verify`) with an explicit Git base.
Selected gates block `FAIL` and `REVIEW_REQUIRED` by default, and their
results remain visible in the Step Summary. Enforcement requires a version
that supports these inputs; the older reporting-only commit above does not.
See [Reusable GitHub Action](docs/github-action.md).

## Starter set

| Skill | Job |
| ----- | --- |
| [mini-spec](skills/mini-spec/SKILL.md) | Define the bounded task and acceptance criteria. |
| [scope-freeze](skills/scope-freeze/SKILL.md) | Freeze the allowed write surface. |
| [build-one](skills/build-one/SKILL.md) | Implement one vertical slice. |
| [verify-contract](skills/verify-contract/SKILL.md) | Record proof against the contract. |
| [handoff](skills/handoff/SKILL.md) | Preserve state for a fresh session. |

The starter set controls which skills are available. It does not require invoking
all five for every task.

For project-scoped installs, templates, and the raw Python installers, see
[Claude Code installation](docs/claude-code-installation.md) and
[Codex installation](docs/codex-installation.md).

Those docs cover `scripts/install_claude_code.py`, `scripts/install_codex.py`,
`AI_ENGINEERING_SKILLS_VERSION.json`, `--dry-run`, `--backup`, `--force`, `--only`,
`--uninstall`, and `--include-templates`.

## Optional layers

`thin-plan` is recommended when a slice needs more shape, but it is intentionally
not part of the absolute starter path.

`ceremony-budget` is also intentionally outside the absolute starter path. It is
an optional router that helps choose whether the starter set is even warranted.

`operator-profile` is setup-only and intentionally outside workflow bundles. Use
it for recurring defaults around ceremony, autonomy, verification depth,
communication density, and ambiguity handling. These preferences cannot weaken
task contracts, repository rules, permissions, or required proof. See
[Operator Profile](docs/operator-profile.md).

If you want the agent to choose a route, install the optional router first
(from this clone, using your chosen target):

```bash
./install.sh --claude-user --only ceremony-budget
# For Codex CLI, use --codex-user instead of --claude-user.
```

Then ask:

```text
Use ceremony-budget first, then run only the smallest safe route.
```

Use `test-mini` as an optional add-on when the slice needs focused deterministic tests.

### Optional file-purpose ledger

For large repos or repeated fresh-session resumes, use the [file-purpose ledger](docs/file-ledger.md) to find which code, tests, and task artifacts govern the next task. The reviewed index returns a handful of **file paths and reasons to read them**, not their contents; current source files and the handoff trust gate remain authoritative. This complements the existing Markdown section index and is never a required workflow stage.

## Agent support

| Agent | Support level | Notes |
| ----- | ------------- | ----- |
| Claude Code | First-class / primary target | Dedicated install docs and workflow examples. |
| Codex CLI | First-class / supported docs | Dedicated install docs and workflow examples. |
| Other markdown-capable coding agents | Experimental / manual | Skills are plain Markdown folders, but validation may be partial. |
| IDE assistants | Manual artifact workflow | Use the same files and prompts by hand; no agent-specific install path is assumed. |

Skills are portable because they are plain Markdown, but validation is strongest where
this repo has explicit install and docs coverage.

## Complements sandboxing and observability

Runtime tools can help isolate where an agent runs and observe what it does. This repo
sits one layer above that: it defines the task contract, scope boundary, verification
evidence, and handoff state. Sandbox and observability tools can fit into that runtime
layer, but they are not required for this workflow.

ai-engineering-skills is not a replacement for sandboxing, secret scanning,
permissions, or runtime isolation. It is a workflow layer that helps agents stay
bounded and resumable while those controls handle execution safety.

![Durable working memory workflow for AI coding agents](assets/durable_working_memory.png)

## Durable artifacts

| Artifact     | What it means                              |
| ------------ | ------------------------------------------ |
| `SPEC.md`    | Current contract                           |
| `PLAN.md`    | Optional slice plan                        |
| `VERIFY.md`  | Proof ledger / verify gate                 |
| `HANDOFF.md` | Fresh-session packet when continuation exists |

## What you can do

Use the smallest route that fits.

| Need | Skill route |
| ---- | ----------- |
| Turn a messy feature request into a safe coding task | `grill-with-docs-lite` -> `mini-spec` |
| Prevent unrelated edits | `scope-freeze` |
| Find plausible wrong implementations the spec would accept | [`falsify-spec`](skills/falsify-spec/SKILL.md) (optional, before coding) |
| Implement one vertical slice | `build-one` |
| Verify before calling done | `test-mini` -> `verify-contract` |
| Resume in a fresh session | `handoff` |
| Diagnose repeated agent loops | `diagnose-loop` |
| Capture bugs cleanly | `bug-capture` |
| Set recurring operator defaults | `operator-profile` |

## Why this exists

AI coding agents are powerful, but sessions still fail for predictable reasons:

* vague requests become plausible but wrong plans
* scope expands quietly
* weak verification gets accepted as completion
* long contexts hide the important constraint
* handoff state disappears between sessions

`ai-engineering-skills` gives the human and agent shared boundaries, checks, and
durable artifacts. It reduces risk, but it does not replace judgment.

This is not just a prompt pack. Skills make behavior repeatable across sessions,
templates preserve state, and verification records make claims auditable. See
[Why skills, not prompts](docs/why-skills-not-prompts.md).

## Evidence

**Reproduce a failure in under two minutes:** the [Failure-to-Proof showcase](examples/failure-to-proof/README.md) runs a CSV exporter whose normal test passes despite a broken empty-result contract. The acceptance-to-evidence gate flags missing `AC-2` proof; a repaired version adds a regression test and passes both. Run `python3 examples/failure-to-proof/run_demo.py` locally with no API keys or model calls. This is a deterministic fixture, **not** an agent success-rate benchmark.

**Proof artifact:** this repo is evaluated by
[`agent-workflow-bench`](https://github.com/tmusser/agent-workflow-bench), a small
standalone benchmark for agent skills, verification artifacts, and fresh-session
resumability.

The benchmark asks a narrower question: when an agent completes messy technical
work, does it leave enough verified context for another fresh session to trust,
audit, and continue it?

| Task                                     | What it shows                                                                                               |
| ---------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| Task 4 — Impossible Churn Regression     | Skill-routed runs can leave durable context for audit/resume.                                               |
| Task 5 — Fake Data Campaign Lift Trust   | Clearer audit trails help inspection, but do not guarantee correctness.                                     |
| Task 7 — Dashboard Export Scope Pressure | Stronger settings saturated on behavior; weaker settings exposed compatibility and test-integrity failures. |

Supported claims:

* auditability
* verification discipline
* resumability

Not supported:

* broad pass-rate superiority
* guaranteed correctness
* universal behavior improvement

The Task 7 follow-up suggested the highest-leverage improvement was not heavier
skills, but sharper invalidation: compatibility probes, diff guards, and
`REVIEW_REQUIRED` states.

See [docs/benchmark-findings.md](docs/benchmark-findings.md) for the fuller pilot
notes.

## Skill map

See [docs/skill-map.md](docs/skill-map.md) for the routing diagram, context-pressure
layer, failure-mode diagram, and workflow recipes.

## The failure mode this avoids

```mermaid
flowchart TD
  A["Vague request"] --> B["Many edits"]
  B --> C["Weak verification"]
  C --> D["Long context"]
  D --> E["Lost saliency"]
  E --> F["Buggy / bloated output"]

  G["Clarified request"] --> H["mini-spec"]
  H --> I["One vertical slice"]
  I --> J["scope-freeze"]
  J --> K["build-one"]
  K --> L["verify-contract"]
  L --> M["handoff"]
  M --> N["fresh context"]
```

This is the shape the repo is trying to prevent. For the full routing map, see
[docs/skill-map.md](docs/skill-map.md).

## How this is different

* Raw prompting gives instructions. This repo leaves durable artifacts.
* Plan Mode approves a plan. This repo adds earlier and later gates.
* Chat scrollback disappears. Files survive the session.

## Common objections

### Isn't this just better prompting?

Better prompts help, but the artifact trail is the leverage: specs, scope boundaries,
verification records, and handoff notes.

### Is this process theater?

It can be if you use too much of it. Use `ceremony-budget` when the route is
unclear, use the durable starter for bounded work that needs artifacts, and skip
the workflow for tiny reversible edits.

### Will agents ignore the skills?

Sometimes. Skills do not make agents obey. They make expected behavior explicit,
inspectable, and easier to correct when the agent drifts. See
[Limitations](LIMITATIONS.md) for the honest failure modes.

## Context-pressure control layer

Four skills form the backbone for resilient agent sessions:

* `scope-freeze` — limits blast radius before work
* `verify-contract` — records evidence after work
* `context-check` — detects drift during work
* `handoff` — preserves durable state between sessions

Together they support bounded execution and verifiable progress.

`lean-mode` is optional. It changes communication density, not the project workflow.
Use it when token budget matters, then switch back to full reasoning when ambiguity,
safety, or trade-offs require more explanation.

`context-check` is an optional passive guardrail. It watches for drift, compaction
pressure, and active-mode loss, then recommends the smallest corrective action.

For cost-sensitive work on capable small models, opt into
[eco-mode](skills/eco-mode/SKILL.md): budget selected context without reducing
verification. See the [eco guide](docs/eco-mode.md) for usage and limitations.

For scheduled or delegated tool-using runs, see
[Agent-worker safety](docs/agent-worker-safety.md) before giving a workflow write
access.

## Workflow recipes

See [docs/recipes.md](docs/recipes.md) for the small-project, debug, ML/dashboard,
analytical, and cross-functional recipes.

For the routing logic behind those recipes, see
[docs/ceremony-budget.md](docs/ceremony-budget.md).

For an isolated git worktree task, see
[docs/worktree-agent-run.md](docs/worktree-agent-run.md).

## Ceremony ladder

Use the smallest workflow that still feels safe.

`ceremony-budget` is the optional entry move before this ladder. It replaces a
larger route and should usually output no block when the route is already explicit.

### Level 0 — Patch

Tiny reversible edit. Run one sanity check. Record the result.

### Level 1 — Micro

One bounded slice. `inline boundary -> build-one -> targeted verify -> stop`.

### Level 2 — Mini

Small vertical slice. `compact mini-spec -> build-one -> targeted test ->
verify-contract -> stop`.

Analytical deliverables such as sizing memos or scenario tables often fit Level 2.

### Level 3 — Full

Higher-risk or multi-slice work may need more explicit planning, scope, and
verification. Select stages using the [routing guide](docs/ceremony-budget.md);
this level is not a requirement to invoke every installed skill.

Use `analyze-mini` only when a current trigger warrants deeper analysis, and
`ship-mini` only before a material activation boundary such as shared-state
writes, scheduled execution, or expanded permissions. Add `handoff` when another
session or agent must continue.

### Below Level 0 — Prompt primitives

Some tasks do not need a skill, artifact, or workflow gate. For quick steering moves
like “Find the lie,” “Smallest safe diff,” or “Test the tests,” use prompt primitives
instead. See [docs/recipes.md#prompt-primitives](docs/recipes.md#prompt-primitives).

## Optional bundles

Use the smallest bundle that fits. Installing a bundle does not require invoking
every included skill. See [docs/bundles.md](docs/bundles.md) for copy-paste install
sets for starter, bugfix, ML/data science, dashboard, agent-worker, and full
governance workflows.

## Demo

![ai-engineering-skills terminal demo](assets/demo.gif)

This sanitized terminal demo shows a bounded cycle using fake data and simulated
agent output. It is generated from `demo/demo.tape` using VHS, so it is reproducible
without private code, private data, or API calls.

Render it locally with:

```bash
scripts/render_demo.sh
```

## Command-line tools

The clone also includes deterministic checks and evidence tools, accessible
through one dispatcher:

```bash
python3 scripts/aes.py --help
python3 scripts/aes.py doctor --help
python3 scripts/aes.py verify --help
```

See the [CLI reference](docs/unified-cli.md) for commands, exit-code contracts,
and working-directory behavior. For a standalone CLI, install it separately
with Python 3.11+ and [pipx](https://pipx.pypa.io/):

```bash
pipx install git+https://github.com/tmusser/ai-engineering-skills.git
aes doctor
aes verify --base origin/main
```

Run the commands from your own project. Installing the CLI does not install
agent skills; the existing skill installer remains a separate, explicit step.

## Further reading

* Slash-style usage: [Claude Code](docs/claude-code-installation.md) and
  [Codex CLI](docs/codex-installation.md); each skill lists its anti-patterns.
* [Loop governance](docs/loop-governance.md): diagnose repeated failed attempts.
* [Cross-functional infrastructure coordination](examples/cross-functional-infrastructure-coordination.md): a worked example.
* [Documentation index](docs/README.md): installation, routing, checks, and examples.
* [Limitations](LIMITATIONS.md): known failure modes and claim boundaries.
* [Contributing](CONTRIBUTING.md): local checks and change expectations.
* [Changelog](CHANGELOG.md) and [release notes](docs/releases/README.md).

## Status

This is a practical workflow pack, not a guarantee that agents will behave. The
best results still come from a human who can set boundaries, inspect evidence, and
decide when to escalate ceremony.

The benchmark evidence supports auditability, verification discipline, and
resumability. It does not show broad pass-rate superiority, and `ceremony-budget`
should not be read as "always do more process." The point is to know when not to
use the heavier parts of this repo.
