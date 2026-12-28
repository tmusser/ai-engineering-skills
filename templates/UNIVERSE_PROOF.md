# Universe Proof

## 1. Grain Contract

- Target Grain: TBD
- Anchor Source: TBD
- Bounds: TBD
- Raw Rows: TBD
- Distinct Grain Keys: TBD
- Null Grain Keys: TBD
- Duplication Ratio: TBD
- Downstream Grain Change Allowed: no

## 2. Stepwise Set-Accounting Ledger

| step_id | parent_step | cte_or_stage | op_type | declared_cardinality | rows_in | rows_out | distinct_keys_out | match_or_retain_pct | conserved_metric_pre | conserved_metric_post | status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S0 | - | TBD | ANCHOR | 1:1 | TBD | TBD | TBD | 100 | n/a | n/a | TBD |
| S1 | S0 | TBD | FILTER | SUBSET | TBD | TBD | TBD | TBD | n/a | n/a | TBD |

## 3. Probe Queries & Orphan Notes

- [S0] TBD (bounded grain probe)
- [S1] TBD (filter probe and dropped rows)
- [WAIVER:S1] TBD (remove unless the zero-drop filter is intentional)
- [ANCHOR_CHECK] TBD (give the reconciliation or write "No reference exists" for review)

With `--require-probe-output`, add one bullet per step in this section using
`- [PROBE:S0] {"rows_out": 100, "distinct_keys_out": 100}` with the actual result.
