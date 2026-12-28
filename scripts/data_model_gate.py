"""Check recorded SQL universe probes without connecting to a database."""

import argparse
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import re
import sys

SECTIONS = ("1. Grain Contract", "2. Stepwise Set-Accounting Ledger", "3. Probe Queries & Orphan Notes")
FIELDS = (
    "Target Grain",
    "Anchor Source",
    "Bounds",
    "Raw Rows",
    "Distinct Grain Keys",
    "Null Grain Keys",
    "Duplication Ratio",
    "Downstream Grain Change Allowed",
)
COLUMNS = (
    "step_id parent_step cte_or_stage op_type declared_cardinality rows_in rows_out "
    "distinct_keys_out match_or_retain_pct conserved_metric_pre conserved_metric_post status"
).split()
OPS = {"ANCHOR", "FILTER", "LEFT_JOIN", "INNER_JOIN", "PRE_AGG_JOIN", "AGG_GRAIN_CHANGE", "UNION_ALL"}
CARDS = {"1:1", "N:1", "1:N_EXPECTED", "SUBSET", "AGG", "APPEND"}
JOINS = {"LEFT_JOIN", "PRE_AGG_JOIN"}
PLACEHOLDER = re.compile(r"(?<![a-z0-9])(?:TBD|TODO|FIXME)(?![a-z0-9])|\.\.\.|~|<[^>]*>", re.I)
POLICY = "0 on PASS and REVIEW_REQUIRED; nonzero on FAIL; --strict-review makes REVIEW_REQUIRED nonzero"


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    step_id: str | None
    message: str


def sections(text):
    parts = {}
    active = fence = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith(("```", "~~~")):
            if not fence or line.startswith(fence):
                fence = None if fence else line[:3]
        elif fence:
            continue
        elif heading := re.fullmatch(r"#{1,6}\s+(.+)", line):
            active = heading[1]
            if active in SECTIONS:
                if active in parts:
                    raise ValueError(f"Duplicate section {active}")
                parts[active] = []
        elif active in parts and line:
            parts[active].append(line)
    for name in SECTIONS:
        if not parts.get(name):
            raise ValueError(f"Missing or empty section {name}")
    return (parts[name] for name in SECTIONS)


def require_values(values):
    if any(not value or PLACEHOLDER.search(value) for value in values):
        raise ValueError("Empty value or placeholder in proof")


def parse_table(lines):
    rows = [
        [cell.strip() for cell in re.split(r"(?<!\\)\|", line.removeprefix("|").removesuffix("|"))]
        for line in lines
        if "|" in line
    ]
    if len(rows) < 3 or rows[0] != COLUMNS:
        raise ValueError("Expected ledger header, separator and at least one step")
    if len(rows[1]) != len(COLUMNS) or not all(re.fullmatch(":?-{3,}:?", c) for c in rows[1]):
        raise ValueError("Invalid ledger separator")
    for row in rows[2:]:
        if len(row) != len(COLUMNS):
            raise ValueError("Wrong ledger column count")
        require_values(row)
        yield dict(zip(COLUMNS, row))


def number(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"Expected finite number, got {value}")
    return result


def count(value):
    if not re.fullmatch("[0-9]+", value):
        raise ValueError(f"Expected nonnegative count, got {value}")
    return int(value)


def grain_contract(lines, notes, findings):
    fields = {}
    for line in lines:
        if match := re.fullmatch(r"[-*] +([^:]+):\s*(.*)", line):
            key, value = match.groups()
            if key in fields:
                raise ValueError(f"Duplicate field {key}")
            fields[key] = value
    require_values(fields.get(key) for key in FIELDS)
    raw, distinct, nulls = (
        count(fields[key]) for key in ("Raw Rows", "Distinct Grain Keys", "Null Grain Keys")
    )
    ratio = number(fields["Duplication Ratio"])
    if raw != distinct or ratio > 1 or ratio < 0:
        findings.append(Finding("GRAIN", "FAIL", "S0", "Expected unique anchor keys and ratio at most one"))
    if nulls and "WAIVER:S0" not in notes:
        findings.append(Finding("NULL_KEYS", "FAIL", "S0", "Explain null keys with [WAIVER:S0]"))
    policy = fields["Downstream Grain Change Allowed"]
    if policy not in {"no", "explicit_agg_only"}:
        raise ValueError("Invalid downstream grain change policy")
    return raw, policy


def check_step(row, outputs, grain, notes, minimum, epsilon):
    sid, parent = row["step_id"], row["parent_step"]
    op, card = row["op_type"], row["declared_cardinality"]
    if sid in outputs or sid == "-" or op not in OPS or card not in CARDS:
        raise ValueError(f"Invalid or duplicate step, operation or cardinality at {sid}")
    before, after, keys = (count(row[key]) for key in ("rows_in", "rows_out", "distinct_keys_out"))
    raw, policy = grain
    if parent != "-" and outputs.get(parent) != before:
        yield Finding("CONTINUITY", "FAIL", sid, f"Expected earlier parent {parent} with {before} rows")
    outputs[sid] = after
    if keys > after or (op == "ANCHOR" and card == "1:1" and (raw != after or after != keys)):
        yield Finding("KEYS", "FAIL", sid, "Distinct key count inconsistent with output or anchor")
    if op == "LEFT_JOIN" and card in {"1:1", "N:1"} and before != after:
        yield Finding("LEFT_ROWS", "FAIL", sid, f"Left join changed rows from {before} to {after}")
    subset = op in {"FILTER", "INNER_JOIN"} and card in {"SUBSET", "1:1", "N:1"}
    if op == "AGG_GRAIN_CHANGE" and policy == "no":
        yield Finding("GRAIN_CHANGE", "FAIL", sid, "Aggregation forbidden by grain contract")
    if (subset or op == "AGG_GRAIN_CHANGE") and not 0 < after <= before:
        yield Finding("SUBSET", "FAIL", sid, f"Expected 1 to {before} rows, got {after}")
    pre, post = (row[key].lower() for key in ("conserved_metric_pre", "conserved_metric_post"))
    if (pre, post) != ("n/a", "n/a") and abs(number(pre) - number(post)) > epsilon:
        yield Finding("METRIC", "FAIL", sid, f"Metric changed from {pre} to {post}")

    rate = row["match_or_retain_pct"].removesuffix("%")
    if rate.lower() == "n/a" and op not in JOINS | {"FILTER", "INNER_JOIN"}:
        return
    pct = number(rate)
    if not 0 <= pct <= 100:
        raise ValueError("Expected percentage between 0 and 100")
    if pct < 100 and op in JOINS | {"FILTER", "INNER_JOIN"} and sid not in notes:
        yield Finding("ORPHAN", "FAIL", sid, f"Explain unmatched or dropped rows in [{sid}]")
    if f"WAIVER:{sid}" not in notes:
        if op in JOINS and pct < minimum:
            yield Finding("LOW_MATCH", "REVIEW_REQUIRED", sid, f"Match rate {pct}% below {minimum}%")
        if op == "FILTER" and before == after:
            yield Finding("ZERO_DROP", "REVIEW_REQUIRED", sid, "Filter removed no rows")


def scan_sql(sql, notes):
    """Scan simple SELECT blocks with unquoted table aliases, without resolving SQL scopes."""
    clean = re.sub(r"--[^\n]*|/\*.*?\*/|'(?:''|[^'])*'", " ", sql, flags=re.S).lower()
    if "WAIVER:DISTINCT" not in notes and re.search(r"\bselect\s+distinct\b", clean):
        yield Finding("DISTINCT", "REVIEW_REQUIRED", None, "Check SELECT DISTINCT for masked fan-out")
    if "WAIVER:LEFT_WHERE" in notes:
        return
    join = r"\bleft\s+(?:outer\s+)?join\s+[\w.]+\s+(?:as\s+)?(\w+)\b"
    for query in re.split(r";|\bselect\b", clean):
        parts = re.split(r"\bwhere\b", query, maxsplit=1)
        if len(parts) != 2:
            continue
        clause = re.split(r"\b(?:group\s+by|order\s+by|having|limit|qualify|union)\b", parts[1])[0]
        for alias in re.findall(join, parts[0]):
            ref = rf"\b{re.escape(alias)}\s*\.\s*\w+\b(?!\s+is\s+(?:not\s+)?null\b)"
            if re.search(ref, clause):
                yield Finding(
                    "LEFT_WHERE", "REVIEW_REQUIRED", None, f"Check WHERE on left join alias {alias}"
                )


def validate(text, sql="", minimum=5.0, epsilon=1e-6):
    findings = []
    sid = None
    try:
        contract, ledger, bullets = sections(text)
        notes = {
            m[1]
            for line in bullets
            if (m := re.fullmatch(r"- +\[([^\]]+)\] +(.+)", line)) and not PLACEHOLDER.search(m[2])
        }
        grain = grain_contract(contract, notes, findings)
        if "ANCHOR_CHECK" not in notes:
            findings.append(Finding("ANCHOR_CHECK", "FAIL", None, "Missing canonical anchor note"))
        outputs = {}
        anchored = False
        for row in parse_table(ledger):
            sid = row["step_id"]
            anchored |= row["op_type"] == "ANCHOR"
            findings.extend(check_step(row, outputs, grain, notes, minimum, epsilon))
        if not anchored:
            raise ValueError("Missing ANCHOR step")
        findings.extend(scan_sql(sql, notes))
    except ValueError as error:
        findings.append(Finding("INVALID", "FAIL", sid, str(error)))
    return findings


def report(findings):
    failures = []
    reviews = []
    for item in findings:
        reasons = failures if item.severity == "FAIL" else reviews
        reasons.append(f"{item.code} [{item.step_id or '-'}] {item.message}")
    status = "FAIL" if failures else "REVIEW_REQUIRED" if reviews else "PASS"
    checks = [dict(name="universe", status=status, details=f"{len(findings)} findings")]
    return dict(
        status=status,
        checks=checks,
        failures=failures,
        review_required=reviews,
        changed_files=[],
        changed_file_statuses=[],
        exit_code_policy=POLICY,
        findings=[asdict(item) for item in findings],
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--sql", type=Path)
    parser.add_argument("--min-left-join-match-pct", type=number, default=5.0)
    parser.add_argument("--epsilon", type=number, default=1e-6)
    parser.add_argument("--strict-review", action="store_true")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    if args.epsilon < 0 or not 0 <= args.min_left_join_match_pct <= 100:
        parser.error("Expected nonnegative epsilon and minimum match percentage in [0, 100]")
    try:
        ledger = args.ledger.read_text(encoding="utf-8")
        sql = args.sql.read_text(encoding="utf-8") if args.sql else ""
        findings = validate(ledger, sql, args.min_left_join_match_pct, args.epsilon)
    except (OSError, UnicodeError) as error:
        findings = [Finding("INPUT", "FAIL", None, str(error))]
    result = report(findings)
    if args.format == "json":
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(f"DATA MODEL GATE: {result['status']}")
        print(f"Universe: {result['status']} - {result['checks'][0]['details']}")
        print("Changed files: none")
        for key, heading in (("failures", "Failures"), ("review_required", "Review required")):
            if result[key]:
                print(f"{heading}:")
                for reason in result[key]:
                    print(f"- {reason}")
    return int(result["status"] == "FAIL" or (args.strict_review and result["status"] == "REVIEW_REQUIRED"))


if __name__ == "__main__":
    sys.exit(main())
