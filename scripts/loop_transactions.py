#!/usr/bin/env python3
"""Optional durable loop reservations; no repair commands are executed."""

from __future__ import annotations

import argparse
import json
import os
from contextlib import contextmanager
from pathlib import Path
import stat
import sys
import tempfile
import uuid

sys.dont_write_bytecode = True
from loop_gate import OUTCOMES, evaluate, reservation_digest, reservation_error

EXIT = {"PASS": 0, "FAIL": 1, "REVIEW_REQUIRED": 2}
PENDING_EVIDENCE = "Reserved before execution; outcome not yet reconciled."


class ReviewRequired(ValueError):
    """Cannot safely update the ledger."""


def unique_object(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ReviewRequired(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def read_record(path: Path) -> tuple[bytes, dict]:
    raw = path.read_bytes()
    record = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    if not isinstance(record, dict):
        raise ReviewRequired("Loop record must be an object.")
    return raw, record


def target_path(path: Path) -> Path:
    if path.is_symlink():
        raise ReviewRequired("Ledger must not be a symlink.")
    path = path.resolve(strict=True)
    if not path.is_file() or path.stat().st_nlink != 1:
        raise ReviewRequired("Ledger must be a regular, non-hardlinked file.")
    return path


def lock_path(path: Path) -> Path:
    return path.with_name(f".{path.name}.aes-loop.lock")


@contextmanager
def writer_lock(path: Path):
    """Serialize cooperating writers; an orphan lock is never stolen."""
    lock = lock_path(path)
    try:
        fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise ReviewRequired("Ledger writer lock exists; reconcile before retrying.") from exc
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(f"pid={os.getpid()}\n")
        yield
    finally:
        lock.unlink()


def replace_record(path: Path, original: bytes, record: dict) -> None:
    mode = stat.S_IMODE(path.stat().st_mode)
    text = json.dumps(record, indent=2, ensure_ascii=True, allow_nan=False) + "\n"
    fd, name = tempfile.mkstemp(prefix=".aes-loop-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(name, mode)
        if path.is_symlink() or path.read_bytes() != original:
            raise ReviewRequired("Ledger changed during update; no write performed.")
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def pending(record: dict) -> dict | None:
    attempts = record.get("attempts")
    if not isinstance(attempts, list) or not attempts or not isinstance(attempts[-1], dict):
        return None
    last = attempts[-1]
    metadata = last.get("aes_reservation")
    if last.get("outcome") == "interrupted" and isinstance(metadata, dict) and metadata.get("finished") is False:
        return {"number": last.get("number"), "token": metadata.get("token"),
                "started_state": metadata.get("started_state")}
    return None


def report_state(record: dict) -> dict:
    report = evaluate(record)
    attempts = record.get("attempts")
    limit = record.get("max_attempts")
    report["remaining_attempts"] = (
        max(0, limit - len(attempts))
        if type(limit) is int and limit > 0 and isinstance(attempts, list) else None
    )
    report["pending_attempt"] = pending(record)
    return report


def check_identity(record: dict, args: argparse.Namespace) -> None:
    for key in ("loop_id", "input_id", "evaluator_id"):
        if getattr(args, key) != record.get(key):
            raise ReviewRequired(f"Supplied {key} does not match the ledger.")


def nonempty(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("value must not be empty")
    return value


def begin(record: dict, args: argparse.Namespace) -> dict:
    gate = evaluate(record)
    if gate["decision"] != "CONTINUE":
        return {**report_state(record), "operation": "begin", "written": False}
    check_identity(record, args)
    attempt = {
        "number": len(record["attempts"]) + 1,
        "hypothesis": args.hypothesis,
        "artifact_state": args.artifact_state,
        "input_id": args.input_id,
        "evaluator_id": args.evaluator_id,
        "evidence": PENDING_EVIDENCE,
        "outcome": "interrupted",
        "aes_reservation": {
            "token": uuid.uuid4().hex,
            "started_state": args.artifact_state,
            "finished": False,
        },
    }
    attempt["aes_reservation"]["prefix_sha256"] = reservation_digest(
        record, len(record["attempts"]), attempt
    )
    record["attempts"].append(attempt)
    # A persisted reservation is intentionally STOP to every read-only gate.
    return {**report_state(record), "operation": "begin", "written": True}


def finish(record: dict, args: argparse.Namespace) -> dict:
    check_identity(record, args)
    reservation = pending(record)
    if reservation is None or reservation["token"] != args.token:
        raise ReviewRequired("No matching pending reservation; inspect status.")
    attempt = record["attempts"][-1]
    # Check the whole prefix and reservation, allowing an operator to set
    # review_required during an attempt without preventing reconciliation.
    error = reservation_error(record, len(record["attempts"]) - 1, attempt)
    if error:
        raise ReviewRequired(error)
    prefix = {**record, "attempts": record["attempts"][:-1], "review_required": False}
    if type(record.get("review_required")) is not bool or evaluate(prefix)["decision"] != "CONTINUE":
        raise ReviewRequired("Reservation does not follow a valid retry boundary.")
    if (
        attempt.get("number") != len(record["attempts"])
        or type(attempt["number"]) is not int
        or attempt.get("input_id") != record["input_id"]
        or attempt.get("evaluator_id") != record["evaluator_id"]
        or attempt.get("evidence") != PENDING_EVIDENCE
    ):
        raise ReviewRequired("Pending attempt has changed or is incomplete.")
    attempt.update(outcome=args.outcome, artifact_state=args.artifact_state, evidence=args.evidence)
    attempt["aes_reservation"]["finished"] = True
    return {**report_state(record), "operation": "finish", "written": True}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    for name in ("begin", "finish", "status"):
        operation = sub.add_parser(name)
        operation.add_argument("record", type=Path)
        if name != "status":
            for flag in ("loop-id", "input-id", "evaluator-id", "artifact-state"):
                operation.add_argument("--" + flag, required=True, type=nonempty)
        if name == "begin":
            operation.add_argument("--hypothesis", required=True, type=nonempty)
        if name == "finish":
            operation.add_argument("--token", required=True, type=nonempty)
            operation.add_argument("--outcome", required=True, choices=sorted(OUTCOMES - {"interrupted"}))
            operation.add_argument("--evidence", required=True, type=nonempty)
    args = parser.parse_args(argv)
    committed = False
    try:
        path = target_path(args.record)
        if args.operation == "status":
            if os.path.lexists(lock_path(path)):
                raise ReviewRequired("Ledger writer lock exists; inspect before retrying.")
            _, record = read_record(path)
            report = {**report_state(record), "operation": "status", "written": False}
        else:
            with writer_lock(path):
                original, record = read_record(path)
                report = (begin if args.operation == "begin" else finish)(record, args)
                if report["written"]:
                    replace_record(path, original, record)
                    committed = True
        # A completed begin reports the persisted STOP state but exits zero
        # to acknowledge reservation. It is not a gate PASS or retry permit.
        if args.operation == "begin":
            code = 0 if report["written"] else (EXIT[report["status"]] or 1)
        else:
            code = EXIT[report["status"]]
    except (OSError, ValueError, UnicodeError, RecursionError, KeyError, TypeError) as exc:
        report = {"status": "REVIEW_REQUIRED", "decision": "STOP", "reason": str(exc),
                  "operation": args.operation, "written": committed}
        code = 2
    print(json.dumps(report, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
