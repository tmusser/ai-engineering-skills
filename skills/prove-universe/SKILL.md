---
name: prove-universe
description: Probe grain, filter attrition, and join conservation one SQL stage at a time during a build.
---

# Prove Universe

## Purpose

Catch losses and fan-out before they cancel out in a final count.

## When to use

Run alongside `build-one` before `verify-contract` when building or changing multi-step SQL,
dbt models, marts, cohorts, or feature universes.

## Inputs

- Target key tuple, anchor source, date or partition bounds, and permitted grain changes.
- Expected join cardinalities, conserved measures, and a canonical report if available.

## Workflow

Use read-only `SELECT` and `EXPLAIN` only. Bound large facts by date or partition before
scanning. Never run DDL or DML. Build one stage at a time. Record its probe SQL, real
counts, parent, and discrepancies before writing the next CTE.

1. Probe the bounded anchor. Count rows, keys with any null component, and distinct
   key tuples using a grouped subquery. Divide rows by distinct keys. Resolve duplicates
   at the source. Document any accepted nulls with `[WAIVER:S0]`.
2. Apply one filter block per step. Record input and retained counts, distinct keys,
   and 100 × retained / input. Group rejected rows by reason, including null predicates.
3. Isolate one join against its recorded parent. Group the right side by join key and
   inspect counts above one. Pre-aggregate to the intended key if necessary. Compare
   rows, distinct keys, and conserved sums before and after. Compute match percentage
   from input rows with a match using `EXISTS`. Probe misses with `NOT EXISTS`.
4. Reconcile the bounded anchor to a canonical table or report at the same grain.
   Record the delta and explanation. If no reference exists, write
   `[ANCHOR_CHECK] No reference exists` and flag the result for review.
5. Run `python scripts/data_model_gate.py --ledger UNIVERSE_PROOF.md --sql model.sql`
   when available. Resolve findings before verification. Give a specific reason for each waiver.

## Outputs

Fill `templates/UNIVERSE_PROOF.md` as `UNIVERSE_PROOF.md` or nest its three sections
under `## Universe & Grain Ledger` in `VERIFY.md`. Explain each rate below 100 in a
step-tagged bullet such as `- [S2] 20 users lack profiles`. Use paired `n/a` for unavailable measures.

A `1:1` or `N:1` left join must preserve its parent's row and distinct key counts.
Explain any `1:N_EXPECTED` left join expansion in the step note, including how many
extra rows the matches produced. Drop and expansion notes need at least two words.
Record `PASS`, `FAIL`, or `REVIEW_REQUIRED` per step. The gate carries failures and reviews forward.

For a second check on transcription, run with `--require-probe-output`. Paste one
aggregate JSON result per step in section 3, for example
`- [PROBE:S2] {"rows_out": 80, "distinct_keys_out": 80}`.
Use counts only. The gate compares these integers with the ledger and cannot verify their origin.

Use `ANCHOR`, `FILTER`, `LEFT_JOIN`, `INNER_JOIN`, `PRE_AGG_JOIN`, `AGG_GRAIN_CHANGE`,
or `UNION_ALL`. Declare `1:1`, `N:1`, `1:N_EXPECTED`, `SUBSET`, `AGG`, or `APPEND`.
Set downstream grain change to `no` or `explicit_agg_only`. Use `-` for a root parent.

## Stop conditions

Stop before the next stage if access, bounds, or real counts are missing, cardinality
breaks, or a discrepancy remains unexplained. Report the blocked probe.

## Anti-patterns

- Writing the entire CTE chain first and backfilling or estimating the ledger.
- Masking fan-out with blind outer `SELECT DISTINCT` or `GROUP BY`.
- Treating `LIMIT 10` or synthetic fixtures as proof of production grain.
- Filtering a `LEFT JOIN` alias unguarded in `WHERE`. Put match restrictions in `ON`.
