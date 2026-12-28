import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/data_model_gate.py"
TEMPLATE = ROOT / "templates/UNIVERSE_PROOF.md"
VALID = """## 1. Grain Contract

- Target Grain: user_id
- Anchor Source: users
- Bounds: January 2026
- Raw Rows: 100
- Distinct Grain Keys: 100
- Null Grain Keys: 0
- Duplication Ratio: 1
- Downstream Grain Change Allowed: no

## 2. Stepwise Set-Accounting Ledger

| step_id | parent_step | cte_or_stage | op_type | declared_cardinality | rows_in | rows_out | distinct_keys_out | match_or_retain_pct | conserved_metric_pre | conserved_metric_post | status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S0 | - | users | ANCHOR | 1:1 | 100 | 100 | 100 | 100 | n/a | n/a | PASS |
| S1 | S0 | active | FILTER | SUBSET | 100 | 80 | 80 | 80 | n/a | n/a | PASS |
| S2 | S1 | enriched | LEFT_JOIN | N:1 | 80 | 80 | 80 | 75 | 42 | 42 | PASS |
| S3 | S0 | paying | INNER_JOIN | SUBSET | 100 | 50 | 50 | 50 | n/a | n/a | PASS |

## 3. Probe Queries & Orphan Notes

- [S1] Inactive users excluded
- [S2] Missing profiles
- [S3] Free accounts excluded
- [ANCHOR_CHECK] January register agrees
"""
REVIEW = VALID.replace("80 | 80 | 80 | n/a", "100 | 100 | 100 | n/a").replace(
    "80 | 80 | 80 | 75", "100 | 100 | 100 | 2"
)


def run(tmp_path, ledger=VALID, *options, sql=None, status="PASS"):
    path = tmp_path / "proof.md"
    path.write_text(ledger)
    args = [sys.executable, str(SCRIPT), "--ledger", str(path), "--format", "json", *options]
    if sql:
        model = tmp_path / "model.sql"
        model.write_text(sql)
        args.extend(["--sql", str(model)])
    proc = subprocess.run(args, capture_output=True, text=True)
    assert not proc.stderr
    result = json.loads(proc.stdout)
    assert result["status"] == status, result
    assert proc.returncode == int(
        status == "FAIL" or (status == "REVIEW_REQUIRED" and "--strict-review" in args)
    )
    return {item["code"] for item in result["findings"]}


def test_branch_and_template(tmp_path):
    assert not run(tmp_path)
    assert "INVALID" in run(tmp_path, TEMPLATE.read_text(), status="FAIL")


@pytest.mark.parametrize(
    "old,new,code",
    [
        ("N:1 | 80 | 80", "N:1 | 80 | 90", "LEFT_ROWS"),
        ("S3 | S0", "S3 | S1", "CONTINUITY"),
        ("S1 | S0", "S1 | S3", "CONTINUITY"),
        ("42 | 42", "42 | 42.001", "METRIC"),
        ("42 | 42", "42 | NaN", "INVALID"),
        ("[S2]", "[S9]", "ORPHAN"),
        ("Ratio: 1", "Ratio: 1.001", "GRAIN"),
        ("Keys: 0", "Keys: 1", "NULL_KEYS"),
        ("INNER_JOIN | SUBSET", "AGG_GRAIN_CHANGE | AGG", "GRAIN_CHANGE"),
        ("100 | 50 | 50", "100 | 0 | 0", "SUBSET"),
        ("January 2026", "<date>", "INVALID"),
        ("active | FILTER", "TODO | FILTER", "INVALID"),
        ("## 1.", "## 4.", "INVALID"),
        ("[ANCHOR_CHECK]", "[OTHER]", "ANCHOR_CHECK"),
    ],
)
def test_rejections(tmp_path, old, new, code):
    assert code in run(tmp_path, VALID.replace(old, new), status="FAIL")


def test_review_and_waivers(tmp_path):
    for flags in ([], ["--strict-review"]):
        assert run(tmp_path, REVIEW, *flags, status="REVIEW_REQUIRED") == {"ZERO_DROP", "LOW_MATCH"}
    waived = REVIEW + "- [WAIVER:S1] All active\n- [WAIVER:S2] Profiles just launched\n"
    assert not run(tmp_path, waived)
    assert "ORPHAN" in run(tmp_path, waived.replace("[S2]", "[missing]"), status="FAIL")


def test_thresholds(tmp_path):
    assert not run(tmp_path, VALID.replace("42 | 42", "42 | 42.001"), "--epsilon", "0.01")
    assert run(tmp_path, VALID, "--min-left-join-match-pct", "76", status="REVIEW_REQUIRED") == {"LOW_MATCH"}


def test_sql(tmp_path):
    safe = """-- SELECT DISTINCT
    SELECT 'it''s SELECT DISTINCT' FROM users u LEFT JOIN dim.profile AS p ON u.id=p.id
    /* WHERE p.name = 'x' */ WHERE p.name IS NULL OR p.id IS NOT NULL ORDER BY p.name"""
    assert not run(tmp_path, sql=safe)
    risky = "SELECT /* test */ DISTINCT u.id FROM users u LEFT JOIN profile p ON u.id=p.id WHERE p.name = 'x'"
    assert run(tmp_path, sql=risky, status="REVIEW_REQUIRED") == {"DISTINCT", "LEFT_WHERE"}
    waived = VALID + "- [WAIVER:DISTINCT] Unique projection\n- [WAIVER:LEFT_WHERE] Intentional exclusion\n"
    assert not run(tmp_path, waived, sql=risky)


@pytest.mark.parametrize(
    "waiver,remaining",
    [
        ("S1", "LOW_MATCH"),
        ("S2", "ZERO_DROP"),
        ("DISTINCT", "LEFT_WHERE"),
        ("LEFT_WHERE", "DISTINCT"),
    ],
)
def test_waiver_only_clears_named_finding(tmp_path, waiver, remaining):
    ledger, sql = REVIEW, None
    if waiver in {"DISTINCT", "LEFT_WHERE"}:
        ledger = VALID
        sql = "SELECT DISTINCT u.id FROM users u LEFT JOIN profile p ON u.id=p.id WHERE p.name = 'x'"
    proof = ledger + f"- [WAIVER:{waiver}] Expected for this cohort\n"
    assert run(tmp_path, proof, "--strict-review", sql=sql, status="REVIEW_REQUIRED") == {remaining}


def test_null_waiver_only_applies_to_anchor_nulls(tmp_path):
    ledger = VALID.replace("Null Grain Keys: 0", "Null Grain Keys: 1")
    assert run(tmp_path, ledger + "- [WAIVER:S1] Missing keys allowed\n", status="FAIL") == {"NULL_KEYS"}
    waived = ledger + "- [WAIVER:S0] One anonymous user\n"
    assert not run(tmp_path, waived)
    assert "GRAIN" in run(tmp_path, waived.replace("Ratio: 1", "Ratio: 1.1"), status="FAIL")
