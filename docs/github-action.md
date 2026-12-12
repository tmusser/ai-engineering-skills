# Reusable GitHub Action

The root `action.yml` exposes the existing AI Engineering Skills evidence stack as
a reusable composite GitHub Action.

The Action delegates to `scripts/render_github_step_summary.py`, which composes
the workflow doctor and PR evidence renderer. Reporting is the default; consumers
can explicitly opt into the existing deterministic scope and verification gates.
No new workflow artifact or gate semantics are introduced.

## Quick start

The consuming workflow must check out its repository before invoking the Action.
Use full history when `base` should drive deterministic diff-aware checks.
The examples below apply once v0.9.0 is published. For reporting only before
that release, substitute `0d955d169c4c311a7b25d08977fa15e433beceae` for
the version tag. That older commit does not support enforcement; to preview
enforcement, pin a reviewed commit that includes the new inputs.

```yaml
permissions:
  contents: read

steps:
  - name: Check out repository
    uses: actions/checkout@v4
    with:
      fetch-depth: 0

  # Run normal implementation and verification checks here.

  - name: Publish AI Engineering Skills evidence
    if: always()
    uses: tmusser/ai-engineering-skills@v0.9.0
    with:
      base: ${{ github.event.pull_request.base.sha }}
```

Pin to the published release tag or its full commit SHA, according to your
repository's dependency policy. A full commit SHA is immutable.

The Action requires a runner with Bash, Git, and Python 3.11 or newer available. It uses
`GITHUB_WORKSPACE` as the repository being inspected and GitHub's
`GITHUB_STEP_SUMMARY` file as the reporting target.

## Inputs

| Input | Required | Default | Purpose |
| --- | --- | --- | --- |
| `base` | no | empty | Git base forwarded to diff-aware doctor and evidence checks. |
| `no-handoff` | no | `false` | Set to `true` to omit handoff continuation details from PR evidence. |
| `enforce` | no | `none` | Select `none`, `scope`, `verify`, or `both`. |
| `strict-review` | no | `true` | Block `REVIEW_REQUIRED` in addition to `FAIL` for selected gates. Ignored for `none`. |

Example without continuation details:

```yaml
- name: Publish AI Engineering Skills evidence
  if: always()
  uses: tmusser/ai-engineering-skills@v0.9.0
  with:
    base: ${{ github.event.pull_request.base.sha }}
    no-handoff: "true"
```

`no-handoff` accepts only `true` or `false`. Invalid values fail as Action
configuration errors instead of being silently interpreted. The same validation
applies to `strict-review` and the enumerated `enforce` input.

## What the Action publishes

The Step Summary contains the same reporting surfaces as the existing script:

- workflow-doctor state and the safest next move;
- PR evidence derived from `SPEC.md`, `VERIFY.md`, and optional `HANDOFF.md`;
- deterministic diff-aware evidence when `base` is supplied;
- adapter diagnostics when child tooling cannot be launched cleanly.

The Action does not create or modify `SPEC.md`, `SCOPE.md`, `VERIFY.md`, or
`HANDOFF.md`.

## Opt-in enforcement

With enforcement disabled, the Action preserves the same reporting boundary as
`scripts/render_github_step_summary.py`: successful publication returns success
even when the underlying evidence is `FAIL` or `REVIEW_REQUIRED`.

That makes the default safe to use with `if: always()` across workflows of
different ceremony levels. To explicitly block CI on the selected gates:

```yaml
- name: Enforce AES contracts and publish evidence
  if: always()
  uses: tmusser/ai-engineering-skills@v0.9.0
  with:
    base: ${{ github.event.pull_request.base.sha }}
    enforce: both
    strict-review: "true"
```

| Enforcement selection | PASS | REVIEW_REQUIRED | FAIL |
| --- | --- | --- | --- |
| `none` (default) | Allow | Allow | Allow |
| Selected gate(s), `strict-review: "false"` | Allow | Allow (still reported) | Block |
| Selected gate(s), `strict-review: "true"` | Allow | Block | Block |

The policy applies only to the selected deterministic gate(s), not to the
aggregate workflow-doctor or PR evidence status. When `both` is selected,
both gates execute even when one blocks, and their original output and exit
codes appear in the Step Summary. The Action fails after publishing evidence
if any selected gate returns nonzero.

Enforcement requires an explicit, locally resolvable Git base commit; missing
or invalid bases fail regardless of review policy. The base is resolved once
and passed to all tools. Use `fetch-depth: 0` on checkout for PR base SHAs.
For other events, supply an appropriate explicit comparison commit.

Only enable enforcement where the expected artifacts form part of the workflow
contract: `SCOPE.md` for scope enforcement, `SPEC.md` and `VERIFY.md` for
verification. Relaxed review policy permits the gate's existing incomplete
evidence states, so it is not a substitute for strict mode.

Standalone gate commands remain supported. The Action does not execute recorded
verification commands, run your test suite, require a fresh handoff, or
configure branch protection. To make this a required merge check, configure
the corresponding workflow job as a required check in the consuming repository.

## Consumer repository boundary

The Action code comes from `tmusser/ai-engineering-skills`, but the repository
being inspected is the caller's `GITHUB_WORKSPACE`.

The wrapper resolves bundled AES scripts from the Action checkout and passes the
consumer workspace explicitly to the Step Summary renderer. This avoids requiring
the consumer repository to copy `scripts/render_github_step_summary.py` or its
child tools into its own tree.

The consumer still owns its workflow artifacts and checkout state. If `base` is
supplied, make sure that commit is available locally; `fetch-depth: 0` is the
straightforward pull-request setup.

## Failure behavior

The Action returns a non-zero infrastructure/configuration result when it cannot
perform the reporting operation, including:

- missing `GITHUB_WORKSPACE`;
- missing Python;
- invalid `no-handoff` input;
- missing or unsafe Step Summary target;
- failure to launch the underlying reporting tools.

With enforcement disabled, non-green workflow evidence is not itself an Action
failure. With enforcement enabled, a selected gate's nonzero exit blocks the
step even when the summary was successfully written. Invalid inputs or bases
return exit 2; a selected gate's blocking exit returns exit 1 after publication
(except launch error 127, which is treated as infrastructure failure).

## Raw script usage remains supported

Repositories that already vendor or otherwise have the AES scripts available can
continue calling the renderer directly:

```bash
python scripts/render_github_step_summary.py --base origin/main
```

See [GitHub Step Summary integration](github-step-summary.md) for the underlying
reporting contract and local-preview behavior, including opt-in CLI enforcement.
