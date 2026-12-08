from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from loop_transactions import replace_record, writer_lock


class LoopReservationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "loop.json"
        self.original = json.loads((ROOT / "examples/bounded-loop.json").read_text())
        self.write(self.original)
        self.identity = ("--loop-id", self.original["loop_id"],
                         "--input-id", self.original["input_id"],
                         "--evaluator-id", self.original["evaluator_id"])

    def write(self, data):
        self.path.write_text(json.dumps(data), encoding="utf-8")

    def read(self):
        return json.loads(self.path.read_text())

    def command(self, *args):
        return [sys.executable, str(ROOT / "scripts/aes.py"), "loop", *map(str, args)]

    def run_loop(self, *args):
        result = subprocess.run(self.command(*args), capture_output=True, text=True, timeout=20)
        return result.returncode, json.loads(result.stdout)

    def begin_args(self):
        return ("begin", self.path, *self.identity, "--artifact-state", "before-2",
                "--hypothesis", "Header skipped on empty result")

    def begin(self):
        code, report = self.run_loop(*self.begin_args())
        self.assertEqual(code, 0, report)
        self.assertTrue(report["written"])
        self.assertEqual(report["decision"], "STOP")
        return report["pending_attempt"]["token"]

    def finish_args(self, token, outcome="improved"):
        return ("finish", self.path, *self.identity, "--token", token, "--outcome", outcome,
                "--artifact-state", "after-2", "--evidence", "Observed regression result")

    def assert_refused(self, *args):
        before = self.path.read_bytes()
        code, report = self.run_loop(*args)
        self.assertNotEqual(code, 0, report)
        self.assertFalse(report["written"])
        self.assertEqual(self.path.read_bytes(), before)
        return report

    def test_reserve_and_reconcile_preserves_prior_history(self):
        token = self.begin()
        current = self.read()
        self.assertEqual(current["attempts"][0], self.original["attempts"][0])
        self.assertEqual(current["attempts"][-1]["outcome"], "interrupted")
        code, report = self.run_loop(self.path)
        self.assertEqual((code, report["decision"], report["attempted"]), (2, "STOP", 2))
        code, report = self.run_loop("status", self.path)
        self.assertEqual(code, 2)
        self.assertEqual(report["remaining_attempts"], 1)
        self.assertEqual(report["pending_attempt"]["token"], token)
        self.assert_refused(*self.begin_args())
        self.assert_refused(*self.finish_args("wrong"))
        code, report = self.run_loop(*self.finish_args(token))
        self.assertEqual((code, report["decision"], report["written"]), (0, "CONTINUE", True))
        last = self.read()["attempts"][-1]
        self.assertEqual(last["number"], 2)
        self.assertEqual(last["hypothesis"], current["attempts"][-1]["hypothesis"])
        self.assertEqual(last["aes_reservation"]["started_state"], "before-2")
        self.assertTrue(last["aes_reservation"]["finished"])
        self.assertEqual(last["artifact_state"], "after-2")
        self.assert_refused(*self.finish_args(token))
        next_token = self.begin()
        self.assertNotEqual(next_token, token)
        self.assert_refused(*self.finish_args(token))
        code, report = self.run_loop(*self.finish_args(next_token, "accepted"))
        self.assertEqual((code, report["decision"], report["written"]), (0, "VERIFY", True))
        self.assertEqual(self.run_loop(self.path)[1]["decision"], "VERIFY")

    def test_worker_killed_after_begin_remains_spent(self):
        # A worker reserves, reports success, then stalls until killed.
        worker = subprocess.Popen(
            [sys.executable, "-c",
             "import subprocess,sys,time; r=subprocess.run(sys.argv[1:],capture_output=True); "
             "print(r.returncode, flush=True); time.sleep(60)", *self.command(*self.begin_args())],
            stdout=subprocess.PIPE, text=True,
        )
        try:
            self.assertEqual(worker.stdout.readline().strip(), "0")
            worker.kill()
            worker.wait(timeout=5)
        finally:
            if worker.poll() is None:
                worker.kill()
                worker.wait(timeout=5)
            worker.stdout.close()
        code, report = self.run_loop("status", self.path)
        self.assertEqual((code, report["attempted"], report["remaining_attempts"]), (2, 2, 1))
        token = report["pending_attempt"]["token"]
        self.assert_refused(*self.begin_args())
        self.assertEqual(self.run_loop(*self.finish_args(token, "error"))[0], 0)
        self.assertEqual(len(self.read()["attempts"]), 2)

    def test_concurrent_begin_only_one_writes(self):
        processes = [subprocess.Popen(self.command(*self.begin_args()), stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True) for _ in range(2)]
        results = []
        for proc in processes:
            stdout, stderr = proc.communicate(timeout=20)
            results.append((proc.returncode, json.loads(stdout)))
        self.assertEqual(sum(report["written"] for _, report in results), 1)
        self.assertEqual(sum(code == 0 for code, _ in results), 1)
        self.assertEqual(len(self.read()["attempts"]), 2)

    def test_contract_and_history_changes_reject_finish_and_read_gate(self):
        token = self.begin()
        reserved = self.read()
        for change in ("budget", "history", "hypothesis", "initial_state", "input", "evaluator"):
            data = json.loads(json.dumps(reserved))
            if change == "budget":
                data["max_attempts"] += 1
            elif change == "history":
                data["attempts"][0]["evidence"] = "rewritten"
            elif change == "hypothesis":
                data["attempts"][-1]["hypothesis"] = "rewritten"
            elif change == "initial_state":
                data["attempts"][-1]["aes_reservation"]["started_state"] = "changed"
            elif change == "input":
                data["input_id"] = "changed"
            else:
                data["evaluator_id"] = "changed"
            self.write(data)
            with self.subTest(change=change):
                self.assert_refused(*self.finish_args(token))
                self.assertEqual(self.run_loop(self.path)[0], 2)

    def test_unresolved_human_review_is_not_cleared(self):
        token = self.begin()
        data = self.read()
        data["review_required"] = True
        self.write(data)
        code, report = self.run_loop(*self.finish_args(token, "accepted"))
        self.assertEqual((code, report["decision"], report["written"]), (2, "STOP", True))
        self.assertTrue(self.read()["review_required"])
        self.assert_refused(*self.begin_args())

    def test_final_attempt_and_acceptance_never_grant_another_retry(self):
        for outcome, expected_code, expected_decision in (("improved", 1, "STOP"), ("accepted", 0, "VERIFY")):
            data = json.loads(json.dumps(self.original))
            data["max_attempts"] = 2
            self.write(data)
            token = self.begin()
            code, report = self.run_loop(*self.finish_args(token, outcome))
            self.assertEqual((code, report["decision"], report["written"]),
                             (expected_code, expected_decision, True))
            self.assert_refused(*self.begin_args())

    def test_stall_budget_remains_across_reservations(self):
        data = self.original.copy()
        data["attempts"] = [dict(data["attempts"][0], outcome="unchanged")]
        self.write(data)
        token = self.begin()
        code, report = self.run_loop(*self.finish_args(token, "regressed"))
        self.assertEqual((code, report["decision"], report["written"]), (1, "STOP", True))
        self.assertIn("no-progress", report["reason"])
        self.assert_refused(*self.begin_args())

    def test_lock_refusal_and_atomic_replace_failure(self):
        before = self.path.read_bytes()
        with writer_lock(self.path):
            self.assert_refused(*self.begin_args())
            self.assert_refused("status", self.path)
        with mock.patch("loop_transactions.os.replace", side_effect=OSError("simulated")):
            with self.assertRaises(OSError):
                replace_record(self.path, before, {"changed": True})
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_status_read_only_invalid_record_and_legacy_interruption(self):
        before = self.path.read_bytes()
        self.assertEqual(self.run_loop("status", self.path)[0], 0)
        self.assertEqual(self.path.read_bytes(), before)
        data = self.original.copy()
        data["attempts"] = [dict(data["attempts"][0], outcome="interrupted")]
        self.write(data)
        self.assert_refused(*self.begin_args())
        self.assert_refused(*self.finish_args("manual"))
        self.path.write_text('{"version":1,"version":1}')
        self.assert_refused(*self.begin_args())

    def test_stale_caller_id_refused_and_symlink_not_written(self):
        args = list(self.begin_args())
        args[args.index("--input-id") + 1] = "stale"
        self.assert_refused(*args)
        if os.name != "nt":
            link = self.path.with_name("alias.json")
            link.symlink_to(self.path)
            self.assert_refused("begin", link, *self.begin_args()[2:])


if __name__ == "__main__":
    unittest.main()
