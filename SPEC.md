# Mini-Spec: Incremental Data-Model & Universe Gate (`prove-universe`)

## Goal

Add an incremental, during-build SQL and universe-sizing gate (`prove-universe`) paired with a durable proof artifact (`templates/UNIVERSE_PROOF.md`) and a deterministic stdlib validator (`scripts/data_model_gate.py`). Together they catch silent join fan-out, unintended filter attrition, and offsetting row-count bugs while an agent constructs CTEs, complementing post-build epistemic checks (`DATA_AUDIT.md` / `VERIFY.md`).

## Scope Freeze

### Read First (Conventions & Compatibility Check)

Before writing files, inspect:

- `AGENTS.md`, `LLM.md`, and `.markdownlint-cli2.yaml` for repo rules and Markdown formatting constraints.
- `scripts/verify_gate.py` for CLI conventions, exit-code mapping, and `PASS` / `REVIEW_REQUIRED` / `FAIL` status reporting.
- Two existing skills (`skills/verify-contract/SKILL.md` and `skills/build-one/SKILL.md`) for YAML frontmatter and section structure.
- `templates/VERIFY.md` and `docs/recipes.md` (plus `docs/skill-map.md`) for artifact style and analytical workflow routing.
- `tests/` and `scripts/install_*.py` to check whether new skills or templates are auto-discovered or validated against an explicit manifest.

### Allowed Files to Create

1. `skills/prove-universe/SKILL.md` (plus `skills/prove-universe/agents/openai.yaml` ONLY if existing sibling skills include one).
2. `templates/UNIVERSE_PROOF.md`
3. `scripts/data_model_gate.py`
4. `tests/test_data_model_gate.py`

### Allowed Files to Modify

1. `docs/recipes.md` — distinguish `prove-universe` (during-build set, join, and grain conservation) from the Data Trust Pass / `DATA_AUDIT.md` (post-build metric and claim integrity).
2. `docs/skill-map.md` — register `prove-universe` in the skill catalog.
3. Installer or repo-integrity test manifests — ONLY if existing `pytest` checks require new skills/templates to be listed explicitly.

### Explicitly Out of Scope (Non-Goals)

- Third-party Python packages (no `sqlglot`, `pandas`, `dbt`, or DB drivers); `scripts/data_model_gate.py` MUST use Python 3.11+ standard library only.
- Modifying `aes verify` default behavior or breaking existing `scripts/verify_gate.py` exit codes for non-data tasks (CLI subcommand wiring into `aes` is deferred to Slice 2).
- Altering `verify-contract` or `DATA_AUDIT.md` schemas.

---

## Deliverable Contracts

### 1. `skills/prove-universe/SKILL.md`

Must follow the exact frontmatter (`name`, `description`) and section headings used by sibling skills in `skills/`. Must specify:

- **Workflow placement:** Runs inside or alongside `build-one` before `verify-contract` whenever a task builds or modifies multi-step SQL, dbt/mart models, cohort definitions, or feature universes.
- **Execution authority boundary:** Read-only probes only (`SELECT`, `EXPLAIN`); require partition/date bounding on large fact tables before scanning; zero DDL/DML writes.
- **Stepwise construction protocol:** Forbid writing a multi-CTE query end-to-end before probing. The agent must probe one base anchor, filter block, or join at a time and record real counts in `UNIVERSE_PROOF.md` (or an embedded `## Universe & Grain Ledger` section in `VERIFY.md`) before writing the next CTE.
- **Banned anti-patterns:**
  1. Adding outer `SELECT DISTINCT` or `GROUP BY` to mask unexpected join fan-out instead of fixing non-unique join keys.
  2. Treating `LIMIT 10` non-empty previews or synthetic fixtures as proof of production grain.
  3. Backfilling or estimating ledger numbers after writing the full query.
  4. Leaving unguarded right-table columns in `WHERE` clauses after a `LEFT JOIN` (silent `INNER JOIN` conversion).

### 2. `templates/UNIVERSE_PROOF.md`

Must pass `.markdownlint-cli2.yaml` rules and fail `scripts/data_model_gate.py` when left with template placeholders (`<...>` or `TBD`). Include three machine-parseable sections:

1. `## 1. Grain Contract`
   - Bullet keys: `Target Grain`, `Anchor Source`, `Bounds`, `Raw Rows`, `Distinct Grain Keys`, `Null Grain Keys`, `Duplication Ratio`, `Downstream Grain Change Allowed` (`no` | `explicit_agg_only`).
2. `## 2. Stepwise Set-Accounting Ledger`
   - Markdown table with exact columns:
     `| step_id | parent_step | cte_or_stage | op_type | declared_cardinality | rows_in | rows_out | distinct_keys_out | match_or_retain_pct | conserved_metric_pre | conserved_metric_post | status |`
   - Allowed `op_type`: `ANCHOR`, `FILTER`, `LEFT_JOIN`, `INNER_JOIN`, `PRE_AGG_JOIN`, `AGG_GRAIN_CHANGE`, `UNION_ALL`.
   - Allowed `declared_cardinality`: `1:1`, `N:1`, `1:N_EXPECTED`, `SUBSET`, `AGG`, `APPEND`.
3. `## 3. Probe Queries & Orphan Notes`
   - Step-tagged bullets: `- [S2] <explanation for unmatched/dropped rows>` and optional explicit waivers `- [WAIVER:S1] <reason zero-drop filter or low match rate is expected>`.
   - `- [ANCHOR_CHECK] <reconciliation against canonical table/report or explicit note that none exists>`.

### 3. `scripts/data_model_gate.py`

Stdlib-only Python 3.11+ CLI:
`python scripts/data_model_gate.py --ledger <path> [--sql <path>] [--min-left-join-match-pct 5.0] [--epsilon 1e-6] [--strict-review] [--format text|json]`

Must enforce:

1. **Placeholder & completeness rejection (`FAIL`):** Reject missing sections, empty table, or placeholder tokens (`TBD`, `TODO`, `FIXME`, `...`, `~`, angle-bracket placeholders) in contract fields or table cells.
2. **Base grain lock (`FAIL`):** In `## 1. Grain Contract` and any `ANCHOR` step with `1:1` cardinality, fail if `Null Grain Keys > 0` without a `[WAIVER:S0]` note, if `Raw Rows != Distinct Grain Keys`, or if `Duplication Ratio > 1.0000`.
3. **DAG / Spine continuity (`FAIL`):** If `parent_step != "-"`, `parent_step` must reference an earlier `step_id`, and `step.rows_in` must equal `steps[parent_step].rows_out`.
4. **Cardinality & set math (`FAIL`):**
   - `op_type == "LEFT_JOIN"` and `declared_cardinality in {"1:1", "N:1"}`: require `rows_out == rows_in`.
   - `op_type in {"FILTER", "INNER_JOIN"}` and `declared_cardinality in {"SUBSET", "1:1", "N:1"}`: require `0 < rows_out <= rows_in`.
   - `op_type == "AGG_GRAIN_CHANGE"`: fail if `Downstream Grain Change Allowed == "no"`; otherwise require `0 < rows_out <= rows_in`.
   - `conserved_metric_pre` and `conserved_metric_post`: when not `n/a`, both must parse as floats and satisfy `abs(pre - post) <= epsilon`.
5. **Orphan accountability (`FAIL`):** Any `LEFT_JOIN`, `PRE_AGG_JOIN`, `FILTER`, or `INNER_JOIN` with `match_or_retain_pct < 100.0` must have a matching `[<step_id>]` bullet in `## 3. Probe Queries & Orphan Notes`.
6. **Smell escalation (`REVIEW_REQUIRED` unless `[WAIVER:<step_id>]` present):**
   - `LEFT_JOIN` or `PRE_AGG_JOIN` with `match_or_retain_pct < min_left_join_match_pct` (likely broken join key/type mismatch).
   - `FILTER` step with `rows_out == rows_in` (`100.00%` retention — filter may be matching wrong literal).
   - Optional `--sql <path>` checks (strip `--` and `/* */` comments and single-quoted string literals first):
     - Flag `SELECT DISTINCT` unless `[WAIVER:DISTINCT]` appears in Section 3.
     - Flag `LEFT JOIN <table> <alias>` where `<alias>.<col>` appears in a `WHERE` clause outside `IS NULL` / `IS NOT NULL` without `[WAIVER:LEFT_WHERE]`.
7. **Exit codes:** Mirror `scripts/verify_gate.py` status and exit-code conventions (`0` for `PASS`, `1` for `FAIL`, and match `verify_gate.py`'s exact `REVIEW_REQUIRED` exit behavior, failing non-zero when `--strict-review` is passed).

### 4. `tests/test_data_model_gate.py`

`pytest` suite covering:

1. Valid multi-CTE branching ledger (`PASS`).
2. Unfilled `templates/UNIVERSE_PROOF.md` (`FAIL` on placeholders).
3. Silent `LEFT_JOIN` fan-out (`rows_out > rows_in` on `N:1` -> `FAIL`).
4. Broken `parent_step` row continuity (`FAIL`).
5. Conserved scalar drift beyond `epsilon` (`FAIL`).
6. Sub-100% match rate missing `[Sx]` orphan explanation (`FAIL`).
7. Zero-drop `FILTER` and sub-5% `LEFT_JOIN` match rate returning `REVIEW_REQUIRED`, then resolving to `PASS` with `[WAIVER:Sx]`.
8. `--sql` check catching `SELECT DISTINCT` and unguarded `WHERE alias.col = 'x'` on a `LEFT JOIN` alias without firing on SQL comments.

## Acceptance Proof (`VERIFY.md`)

- `pytest` passes across the entire test suite (existing tests + `tests/test_data_model_gate.py`).
- `python scripts/data_model_gate.py --ledger templates/UNIVERSE_PROOF.md` exits non-zero (`FAIL`) as expected for an unfilled template.
- Markdown linting (if configured in repo) passes on all new and modified `.md` files.

## Compatibility seams

- Keep `aes verify` and `scripts/verify_gate.py` unchanged. Preserve text and JSON status reporting, exit 0 for PASS and ordinary REVIEW_REQUIRED, and exit 1 for FAIL or strict review.
- Keep the data gate standalone and Python 3.11+ standard-library only. Preserve Claude Code, Codex, and manual skill discovery.
- Preserve the `verify-contract`, `VERIFY.md`, and `DATA_AUDIT.md` schemas. The ledger supplements post-build claim review.

## Invalid if

- A probe writes data, scans an unbounded large fact table, or substitutes estimates, previews, or synthetic counts for production evidence.
- An incomplete proof passes, a required failure becomes a warning, or a waiver suppresses a hard conservation or orphan check.
- An unwaived smell passes without review, strict review exits successfully on review findings, or a compatibility seam breaks.
- Existing assertions, diff guards, or acceptance checks are relaxed to obtain a passing result.
