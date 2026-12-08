#!/usr/bin/env python3
"""Read-only retry decision over an explicit, caller-maintained loop record."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path


OUTCOMES = {"improved", "unchanged", "regressed", "error", "interrupted", "accepted"}


def reservation_digest(record: dict, index: int, attempt: dict) -> str:
    """Bind a reservation to its contract, earlier attempts and initial state."""
    metadata = attempt["aes_reservation"]
    payload = {
        "contract": {k: v for k, v in record.items() if k not in {"attempts", "review_required"}},
        "prefix": record["attempts"][:index],
        "number": attempt["number"],
        "hypothesis": attempt["hypothesis"],
        "token": metadata["token"],
        "started_state": metadata["started_state"],
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=True, allow_nan=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def reservation_error(record: dict, index: int, attempt: dict) -> str | None:
    if "aes_reservation" not in attempt:
        return None
    metadata = attempt["aes_reservation"]
    if (
        not isinstance(metadata, dict)
        or set(metadata) != {"token", "started_state", "prefix_sha256", "finished"}
        or not isinstance(metadata["token"], str)
        or not re.fullmatch(r"[0-9a-f]{32}", metadata["token"])
        or not isinstance(metadata["started_state"], str)
        or not metadata["started_state"].strip()
        or type(metadata["finished"]) is not bool
        or metadata["finished"] != (attempt["outcome"] != "interrupted")
    ):
        return "Invalid attempt reservation metadata."
    try:
        if metadata["prefix_sha256"] != reservation_digest(record, index, attempt):
            return "Reserved contract, history or starting state changed."
    except (TypeError, ValueError, RecursionError):
        return "Cannot validate attempt reservation."
    if not metadata["finished"] and attempt["artifact_state"] != metadata["started_state"]:
        return "Pending reservation starting state changed."
    return None


def evaluate(record: object) -> dict:
    """Fail closed on incomplete evidence; never execute or authorize a retry."""
    def result(status: str, decision: str, reason: str, attempted: int = 0) -> dict:
        return {"status": status, "decision": decision, "reason": reason,
                "attempted": attempted}

    def review(reason: str) -> dict:
        return result("REVIEW_REQUIRED", "STOP", reason)

    if not isinstance(record, dict):
        return review("Loop record must be an object.")
    if type(record.get("version")) is not int or record["version"] != 1:
        return review("Unsupported or missing version.")
    for key in ("loop_id", "artifact", "input_id", "evaluator_id", "feedback_signal",
                "acceptance_threshold", "revert_rule", "human_review_trigger"):
        if not isinstance(record.get(key), str) or not record[key].strip():
            return review(f"Missing non-empty {key}.")
    for key in ("max_attempts", "max_stalled"):
        if type(record.get(key)) is not int or record[key] < 1:
            return review(f"{key} must be a positive integer.")
    attempts = record.get("attempts")
    if not isinstance(attempts, list):
        return review("attempts must be the complete ordered ledger.")
    if type(record.get("review_required")) is not bool:
        return review("review_required must explicitly be true or false.")
    for number, attempt in enumerate(attempts, 1):
        if not isinstance(attempt, dict):
            return review(f"Attempt {number} must be an object.")
        if type(attempt.get("number")) is not int or attempt["number"] != number:
            return review("Attempt numbers must be contiguous, starting at 1.")
        if not isinstance(attempt.get("outcome"), str) or attempt["outcome"] not in OUTCOMES:
            return review(f"Attempt {number} has an unknown outcome.")
        for key in ("hypothesis", "evidence", "artifact_state"):
            if not isinstance(attempt.get(key), str) or not attempt[key].strip():
                return review(f"Attempt {number} is missing {key}.")
        if any(attempt.get(key) != record[key] for key in ("input_id", "evaluator_id")):
            return review(f"Attempt {number} uses stale inputs or a changed evaluator.")

    for index, attempt in enumerate(attempts):
        error = reservation_error(record, index, attempt)
        if error:
            return result("REVIEW_REQUIRED", "STOP", error, len(attempts))

    stalled = 0
    terminal = None
    for attempt in attempts:
        if terminal is not None:
            return result("FAIL", "STOP", "Ledger continues after a stop boundary.", len(attempts))
        outcome = attempt["outcome"]
        stalled = 0 if outcome in {"improved", "accepted"} else stalled + 1
        if outcome == "interrupted":
            terminal = ("REVIEW_REQUIRED", "STOP", "Reconcile the interrupted attempt before any retry.")
        elif outcome == "accepted":
            terminal = ("PASS", "VERIFY", "Acceptance reported; run the independent completion gate.")
        elif attempt["number"] >= record["max_attempts"]:
            terminal = ("FAIL", "STOP", "Attempt budget exhausted.")
        elif stalled >= record["max_stalled"]:
            terminal = ("FAIL", "STOP", "Consecutive no-progress limit reached.")
    if record["review_required"]:
        return result("REVIEW_REQUIRED", "STOP", "A human review trigger is unresolved.", len(attempts))
    if terminal:
        return result(*terminal, attempted=len(attempts))
    return result("PASS", "CONTINUE", "Recorded limits permit one more attempt; existing scope and permissions still apply.", len(attempts))


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in {"begin", "finish", "status"}:
        sys.dont_write_bytecode = True
        from loop_transactions import main as transaction_main
        return transaction_main(argv)
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Optional ledger operations: begin, finish, status (each accepts --help).",
    )
    parser.add_argument("record", type=Path, help="JSON loop contract and ordered attempt ledger")
    args = parser.parse_args(argv)
    try:
        record = json.loads(args.record.read_text(encoding="utf-8"))
        report = evaluate(record)
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        report = {"status": "REVIEW_REQUIRED", "decision": "STOP",
                  "reason": f"Cannot read loop record: {exc}", "attempted": 0}
    print(json.dumps(report, indent=2))
    return {"PASS": 0, "FAIL": 1, "REVIEW_REQUIRED": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
