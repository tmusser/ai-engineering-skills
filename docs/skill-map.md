# Skill Map

Use this repo as a small operating loop for bounded AI-assisted technical work.

## Routing map

```mermaid
flowchart TD
  A["Clarify<br/>grill-with-docs-lite"] --> B["Specify<br/>mini-spec<br/>checklist-mini"]
  B --> C["Plan<br/>thin-plan"]
  C --> D["Constrain<br/>scope-freeze"]
  D --> E["Build<br/>build-one"]
  E -. "SQL grain and set checks during build" .-> U["prove-universe"]
  U --> F
  E --> F["Verify<br/>test-mini<br/>verify-contract"]
  F --> H["Handoff<br/>handoff"]
  F -. "human ownership transfer" .-> T["Learn conditionally<br/>teach-back"]
  T --> H
  F -. "material activation risk" .-> G["Activate conditionally<br/>ship-mini"]
  G --> H
  I["Diagnose<br/>diagnose-loop<br/>bug-capture"] --> D
  I --> F
  J["Optional route check<br/>ceremony-budget"] -. "Level 0" .-> P["Direct patch<br/>one sanity check"]
  J -. "Level 1<br/>inline boundary" .-> E
  J -. "Level 2<br/>compact spec" .-> B
  J -. "Level 3<br/>guarded route" .-> A
  K["Govern delegated authority<br/>constitution-lite"] -. "stable cross-task limits" .-> D
  K -. "human activation gates" .-> G
  L["Risk-triggered consistency<br/>analyze-mini"] -. "only when analysis is REQUIRED / STALE" .-> E
  D -. "artifact or assumption trigger" .-> L
  H -. "resume checkpoint" .-> L
  M["Decision reactivation<br/>workspace-checkpoint"] -. "consequential next action" .-> E
  H -. "first consequential edit after resume" .-> M
  I -. "repeated failure risks drift" .-> M
  O["Optional setup<br/>operator-profile"] -. "ceremony default" .-> J
  O -. "verification depth" .-> F
  O -. "autonomy ceiling" .-> G
```

`operator-profile` is optional setup, not another workflow stage. It captures
recurring operator defaults for ceremony, autonomy, verification depth,
communication density, and ambiguity handling. Those preferences may choose
between already-safe options or make behavior stricter; they cannot expand
permissions, scope, side effects, or weaken required proof. See
[Operator Profile](operator-profile.md).

`ceremony-budget` is an optional pre-flight router. It can bypass most of the map
for a tiny patch, enter at build for a low-ambiguity micro change, enter at specify
for a compact mini slice, or select the fuller guarded route.

`grill-with-docs-lite` is a bounded pre-spec evidence-grooming gate. It reads the smallest
relevant authority-bearing source set, separates facts from decisions, assumptions, and
unknowns, builds an authority map, and surfaces both contradictions and evidence-backed
decision tensions. When two or more independent evidence seams justify it, the parent may
fan out up to three read-only research scouts; scouts gather source-located evidence while
the parent retains synthesis, tradeoff judgment, and user-question ownership. The skill
emits a compact `PRE-SPEC ASSEMBLY` packet for `mini-spec` with objective candidates,
acceptance signals, boundaries, compatibility constraints, a tension map, verification
anchors, and the likely primary failure mode. Its readiness state is `READY`,
`READY_WITH_ASSUMPTIONS`, or `BLOCKED`. It must not silently promote assumptions, scout
summaries, source silence, implementation details, unresolved conflicts, tensions, or
unknowns into contract language. If the work needs glossary-building, ADRs, or an open-ended
decision tree, route to a fuller clarification workflow instead of expanding the lite pass.

`constitution-lite` is not a second `CLAUDE.md` or `AGENTS.md`. Native project instructions
own architecture, commands, conventions, and ordinary team preferences. The constitution
owns only stable cross-task authority limits for delegated work: non-negotiable `MUST` /
`MUST NOT` rules, protected boundaries, and decisions that require a human gate. Task-local
requirements still belong in `SPEC.md`, `scope-freeze`, or `SHIP.md`.

`analyze-mini` is not a normal planning stage. `build-one` and `handoff` perform a cheap
eligibility check using artifacts they already need to read. Full analysis runs only when
task-defining inputs changed, an unresolved choice can alter implementation, the
criterion-to-task-to-proof chain no longer holds, strategy changed after failure, or resume
reconciliation changed live state. Missing prior analysis alone is not a trigger. Staleness
is caused by relevant state change, not elapsed time.

`workspace-checkpoint` is not another analysis or context-summary stage. Use it only at a
specific consequential decision boundary when several live constraints or pieces of evidence
could plausibly change the next action. It reactivates a tiny source-backed working set, then
expires after the action or evidence changes. It does not create a durable checkpoint ledger
or ask the model to expose hidden reasoning. See [Workspace Checkpoint](workspace-checkpoint.md).

`teach-back` is not another verification or handoff stage. Use it only after trustworthy
verification when the human wants to understand, debug, maintain, or extend the implementation.
It asks for a small human attempt before repairing material gaps with source-grounded evidence.
The result stays conversational unless durable learning state is genuinely needed. See
[Teach Back](teach-back.md).

`ship-mini` is not a second verification gate. `verify-contract` owns correctness and proof.
After a trustworthy verification pass, ordinary work can proceed directly to handoff.
Use `ship-mini` only when activation adds a material operational boundary: production or
shared-state writes, scheduled/autonomous execution, external side effects, expanded
permissions, sensitive-data access, or a meaningful approval/rollback/audit requirement.
It references existing verification instead of replaying tests, builds, or lint.

The five-skill starter is a durable default loop, not the minimum process for every
task. Installing a bundle does not require invoking every installed skill.

- Add `test-mini` when focused deterministic tests add value.
- Use `verify-contract` when the proof itself should be explicit and durable.
- Use `teach-back` only when the human wants ownership transfer from a verified implementation.
- Use `workspace-checkpoint` only when a consequential next action needs a small reactivation of governing constraints.
- Use `ship-mini` only for material activation risk after verification.
- Use `handoff` for continuation risk, not as a completion ritual.

## Context-pressure control layer

- `scope-freeze` limits blast radius before work.
- `verify-contract` records evidence after work.
- `context-check` detects drift during work.
- `tool-noise-guard` compacts repeated tool envelopes and suppresses unjustified re-fetches.
- `workspace-checkpoint` reloads a tiny governing set immediately before a consequential action.
- `analyze-mini` blocks known stale reasoning from crossing into build without requiring a routine analysis pass.
- `handoff` preserves durable state between sessions.

`tool-noise-guard` is optional and passive. It protects the carry-forward representation
of tool state; it does not retroactively remove raw tool output already injected by the
runtime. See [Tool Noise Guard](tool-noise-guard.md).

`workspace-checkpoint` is optional and ephemeral. It owns last-mile decision reactivation,
not drift detection, tool compaction, verification, or durable continuation state. See
[Workspace Checkpoint](workspace-checkpoint.md).

Together these controls support bounded execution, dense working context, and verifiable
progress.

## Failure mode diagram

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

## Workflow recipes

See [docs/recipes.md](recipes.md) for small-project, debug, ML/dashboard, analytical,
and cross-functional recipes.

For scheduled or delegated tool-using runs, see
[docs/agent-worker-safety.md](agent-worker-safety.md) before giving a workflow write
access.
