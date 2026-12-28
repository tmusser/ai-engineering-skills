import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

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
RISKY_SQL = "SELECT /* test */ DISTINCT u.id FROM users u LEFT JOIN profile p ON u.id=p.id WHERE p.name = 'x'"


class DataModelGateTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def gate(self, ledger=VALID, *options, sql=None, status="PASS"):
        path = self.root / "proof.md"
        path.write_text(ledger)
        args = [sys.executable, str(SCRIPT), "--ledger", str(path), "--format", "json", *options]
        if sql:
            model = self.root / "model.sql"
            model.write_text(sql)
            args.extend(["--sql", str(model)])
        proc = subprocess.run(args, capture_output=True, text=True)
        self.assertEqual(proc.stderr, "")
        result = json.loads(proc.stdout)
        self.assertEqual(result["status"], status, result)
        expected = status == "FAIL" or (status == "REVIEW_REQUIRED" and "--strict-review" in args)
        self.assertEqual(proc.returncode, int(expected))
        return {item["code"] for item in result["findings"]}

    def test_branch_and_template(self):
        self.assertFalse(self.gate())
        self.assertIn("INVALID", self.gate(TEMPLATE.read_text(), status="FAIL"))

    def test_rejections(self):
        cases = [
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
        ]
        for old, new, code in cases:
            with self.subTest(old=old, new=new):
                self.assertIn(code, self.gate(VALID.replace(old, new), status="FAIL"))

    def test_review_and_waivers(self):
        for flags in ([], ["--strict-review"]):
            self.assertEqual(self.gate(REVIEW, *flags, status="REVIEW_REQUIRED"), {"ZERO_DROP", "LOW_MATCH"})
        waived = REVIEW + "- [WAIVER:S1] All active\n- [WAIVER:S2] Profiles just launched\n"
        self.assertFalse(self.gate(waived))
        self.assertIn("ORPHAN", self.gate(waived.replace("[S2]", "[missing]"), status="FAIL"))

    def test_thresholds(self):
        self.assertFalse(self.gate(VALID.replace("42 | 42", "42 | 42.001"), "--epsilon", "0.01"))
        codes = self.gate(VALID, "--min-left-join-match-pct", "76", status="REVIEW_REQUIRED")
        self.assertEqual(codes, {"LOW_MATCH"})

    def test_sql(self):
        safe = """-- SELECT DISTINCT
        SELECT 'it''s SELECT DISTINCT' FROM users u LEFT JOIN dim.profile AS p ON u.id=p.id
        /* WHERE p.name = 'x' */ WHERE p.name IS NULL OR p.id IS NOT NULL ORDER BY p.name"""
        self.assertFalse(self.gate(sql=safe))
        codes = self.gate(sql=RISKY_SQL, status="REVIEW_REQUIRED")
        self.assertEqual(codes, {"DISTINCT", "LEFT_WHERE"})
        waived = VALID + "- [WAIVER:DISTINCT] Unique projection\n- [WAIVER:LEFT_WHERE] Intentional exclusion\n"
        self.assertFalse(self.gate(waived, sql=RISKY_SQL))

    def test_waiver_only_clears_named_finding(self):
        cases = [
            (REVIEW, None, "S1", "LOW_MATCH"),
            (REVIEW, None, "S2", "ZERO_DROP"),
            (VALID, RISKY_SQL, "DISTINCT", "LEFT_WHERE"),
            (VALID, RISKY_SQL, "LEFT_WHERE", "DISTINCT"),
        ]
        for ledger, sql, waiver, remaining in cases:
            with self.subTest(waiver=waiver):
                proof = ledger + f"- [WAIVER:{waiver}] Expected for this cohort\n"
                codes = self.gate(proof, "--strict-review", sql=sql, status="REVIEW_REQUIRED")
                self.assertEqual(codes, {remaining})

    def test_null_waiver_only_applies_to_anchor_nulls(self):
        ledger = VALID.replace("Null Grain Keys: 0", "Null Grain Keys: 1")
        codes = self.gate(ledger + "- [WAIVER:S1] Missing keys allowed\n", status="FAIL")
        self.assertEqual(codes, {"NULL_KEYS"})
        waived = ledger + "- [WAIVER:S0] One anonymous user\n"
        self.assertFalse(self.gate(waived))
        self.assertIn("GRAIN", self.gate(waived.replace("Ratio: 1", "Ratio: 1.1"), status="FAIL"))
