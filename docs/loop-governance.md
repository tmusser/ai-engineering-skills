# Loop governance

Loops do not remove the engineer. They move the engineer's job from prompting each
step to defining the signal, budget, rollback, ledger, and stop condition.

A loop without a gate is automated drift.

Use loops only when the feedback is objective enough to evaluate repeated attempts.

## Loop contract

Before running repeated agent iterations, define:

- Artifact being improved:
- Feedback signal:
- Acceptance threshold:
- Budget / max iterations:
- Revert rule:
- Ledger location:
- Stop condition:
- Human review trigger:

If any field is missing, do one pass only and mark verification as
`REVIEW_REQUIRED`.

## Good loop signals

- tests passing/failing
- lint/typecheck output
- deterministic evaluator score
- benchmark metric
- golden-file diff
- explicit human review checklist

## Bad loop signals

- "make it better"
- vibes-only self-critique
- unbounded retries
- changing tests to make the loop pass
- hidden state only in chat

## Relationship to verify gates

Markdown defines the contract.
`verify_gate.py` checks cheap objective evidence.
Humans review ambiguous cases.

## Retry discipline

A first bounded diagnosis does not require a new ledger. Before the second repair
attempt, record the initial attempt so it counts toward the budget, fix the
contract above, and record a loop ID, input and evaluator
identities, and a consecutive no-progress limit. Choose finite limits appropriate
to the task; two no-progress attempts and three total attempts are a small debugging
example, not universal defaults. Add wall-time or cost ceilings when those matter;
the caller must enforce them before starting another attempt.

An attempt starts when a hypothesis-driven repair or evaluation starts, not only
when its command succeeds. Log tool errors and interruptions too. Each entry needs
an attempt number, active hypothesis, artifact state, evidence reference, and
outcome. Evidence should explain what changed and what the next attempt will test.

- `improved`: objective progress, but acceptance has not been established.
- `unchanged`, `regressed`, `error`: consume the consecutive no-progress budget.
- `interrupted`: stop and reconcile the actual state and any external effects.
- `accepted`: stop iterating and run the independent completion verification.

Improvement resets only the consecutive no-progress counter. Every started attempt
consumes the total budget. Stop when either limit is reached. A retry needs an
evidence-supported hypothesis; "try harder" is not one.

Keep the best known state separately from the latest attempt. Preserve failed
attempt evidence before reverting only the changes owned by that attempt. A
rollback must not discard unrelated user edits. External actions require their
own reconciliation or compensation; retry budget is not permission to repeat them.

Do not weaken tests, alter the evaluator, widen scope, or raise limits to rescue a
failing loop. A necessary change requires an explicit contract revision and fresh
verification. Keep the old ledger and the reason for revision; never rewrite the
history to appear compliant.

## Resume without resetting

The same task carries the same loop ID, consumed budget, evaluator/input identities,
and stop reason across sessions, agents, or subtasks. Use the optional loop state
in [HANDOFF.md](../templates/HANDOFF.md) to point to the ledger and best known state.
Reconcile live state before another attempt. An interrupted attempt remains spent;
record its reconciled outcome and evidence without deleting or renumbering it.
A spent budget requires an explicit revision, not a fresh chat.

## Optional deterministic retry check

For repeated work that benefits from a machine-readable record, use
[`examples/bounded-loop.json`](../examples/bounded-loop.json) as a small example:

```bash
python scripts/aes.py loop examples/bounded-loop.json
```

The example records one unsuccessful repair with diagnostic progress. The checker
returns `PASS` with `CONTINUE`: the recorded limits allow one more attempt. It does
not run that attempt. You can also invoke `python scripts/loop_gate.py <record.json>`.
Paths are relative to the caller's working directory.

The JSON record is the contract and ordered ledger in one file:

| Field | Meaning |
| ----- | ------- |
| `version` | Schema version, currently integer `1`. |
| `loop_id`, `artifact` | Stable loop identity and artifact being improved. |
| `input_id`, `evaluator_id` | Frozen task-input and evaluation-rule identities; use content hashes or immutable revisions where possible. |
| `feedback_signal`, `acceptance_threshold` | Objective observation and required result. |
| `max_attempts`, `max_stalled` | Positive integer total and consecutive no-progress limits. |
| `revert_rule`, `human_review_trigger` | Recovery boundary and conditions requiring review. |
| `review_required` | Explicit boolean; true stops regardless of apparent acceptance. |
| `attempts` | Complete ordered list; empty before the first attempt. |

Each attempt has contiguous integer `number` starting at 1, `hypothesis`,
`artifact_state`, `evidence`, matching `input_id` and `evaluator_id`, and one of the
six outcomes above. Artifact state identifies that candidate's content, including
uncommitted changes; task-input identity excludes the artifact deliberately being
improved. Evidence can reference a log, but must remain inspectable by the verifier.

| Status | Decision | Exit | Meaning |
| ------ | -------- | ---- | ------- |
| `PASS` | `CONTINUE` | 0 | Recorded limits permit one attempt; existing scope, permissions, and other ceilings still apply. |
| `PASS` | `VERIFY` | 0 | Acceptance reported; stop repair and run completion verification. |
| `FAIL` | `STOP` | 1 | Budget exhausted, progress stalled, or the ledger continued past a stop boundary. |
| `REVIEW_REQUIRED` | `STOP` | 2 | Incomplete/malformed state, stale identities, interruption, or unresolved review trigger. |

**Do not use exit 0 alone as a retry condition.** Consumers must inspect `decision`;
`VERIFY` is terminal for repair. Acceptance on the final permitted attempt is valid,
but acceptance after a prior stop boundary is not.

This read-only checker validates reported state. It does not run commands, verify
log contents, hash the workspace, authenticate a ledger, enforce wall-time/cost
ceilings, or detect deleted history and fabricated outcomes. The caller owns those
checks and must record a started attempt as `interrupted` before executing it,
then update that entry with its observed outcome. The optional commands below
can make those writes mechanically consistent. This is not a concurrent scheduler.
A loop `PASS` never substitutes for `verify_gate.py` or independent review of the original failing case and compatibility evidence.

## Optional durable attempt reservations

Start from a reviewed schema-v1 ledger (copy the example to a task-specific
location first). Keep the original read-only command for checking a ledger.
Use the explicit write commands only when the caller is authorized to update
that file and the retry contract is unchanged.

```bash
python scripts/aes.py loop status /tmp/export-loop.json
python scripts/aes.py loop begin /tmp/export-loop.json \
  --loop-id export-region-filter-1 --input-id fixture-revision-1 \
  --evaluator-id export-tests-revision-1 --artifact-state candidate-1 \
  --hypothesis "The empty-result path bypasses the CSV header"
```

Use the actual current input, evaluator and artifact identities, not guessed
or copied stale values. A successful begin writes one new numbered attempt
with outcome `interrupted` and a unique reservation token before the caller
starts work. Both the legacy gate and status then report
`REVIEW_REQUIRED / STOP` until the reservation is reconciled. The begin response
has `written: true` and exit 0 to acknowledge the reservation, **not** a gate
PASS or general execution authorization. Do not begin work if reservation
failed or its result is uncertain; inspect the persisted state first.

After the attempt completes, or after inspecting interrupted work and any
external effects, supply the observed result and evidence. Substitute the
token returned by begin or status; do not reuse a token for a different attempt.

```bash
python scripts/aes.py loop finish /tmp/export-loop.json \
  --loop-id export-region-filter-1 --input-id fixture-revision-1 \
  --evaluator-id export-tests-revision-1 --token TOKEN_FROM_STATUS \
  --artifact-state candidate-2 --outcome improved \
  --evidence "Original regression passes; compatibility check still fails"
```

Finish updates only that pending attempt; its original hypothesis, number,
input/evaluator identities and initial artifact state survive. A finished
attempt cannot be finished again. If the outcome remains uncertain, leave it
pending rather than inventing an observed result. A legacy manually recorded
interruption has no reservation token and must be reconciled manually.

| Operation | Exit | Meaning |
| --------- | ---- | ------- |
| begin | 0 | Reservation persisted; inspect `written: true` and the token. |
| begin | 1 or 2 | No reservation authorized by the recorded state; inspect the response. |
| finish | 0, 1 or 2 | Reconciliation uses the resulting gate exit; inspect `written` to distinguish a stored result from refusal. |
| status | 0, 1 or 2 | Read-only reporting with remaining total budget and pending token. |

A successful finish can return 1 (exhausted or stalled) or 2 (unresolved
review trigger); neither is a reason to retry. A status exit 0 still requires
inspecting CONTINUE versus VERIFY. A pending attempt counts against the budget,
including across process termination and fresh sessions.

Reservations add optional `aes_reservation` metadata to schema-v1 attempts
(token, initial state, prefix digest and finished flag). The digest detects
changes to the contract, earlier attempts or the reserved starting identity;
`review_required` is deliberately excluded so a human can set it during an
attempt. Finish never clears it. Legacy records without metadata are unchanged.
A revised contract needs a separate explicitly reviewed record preserving the old
history; do not edit limits to rescue a reserved attempt.

Writers use an exclusive sibling lock and atomic file replacement. Cooperating
commands cannot reserve overlapping attempts against the same ledger. A process
killed while writing may leave the lock (`.NAME.aes-loop.lock`) or a temporary
file (`.aes-loop-*`). Do not automatically delete or steal a lock. Inspect
the actual ledger and confirm no writer remains before manually removing an
orphan lock; reconcile any pending reservation. Use one canonical ledger path.
The legacy positional checker does not acquire the writer lock; use begin
rather than a read-only decision alone to reserve work.

This mechanism does not run repair commands, verify reported identities or
outcomes against live files, authorize external actions, enforce cost/time
budgets, protect against deliberate ledger rewriting or guarantee power-loss
durability. Atomic replacement and the lock coordinate only cooperating writers.
Inspect evidence and run independent completion verification as usual.
