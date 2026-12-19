"""같은 역할·작업에 열린 내장 Agent 검증 요청이 둘 이상일 때 herdr-verify가 받는 답(verify-agent.py pending)을 고정한다."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest


HOOK = Path(__file__).resolve().parents[1] / "core/hooks/verify-agent.py"


class PendingWithSeveralOpenRequestsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.folder = self.root / "handoff/demo/agent-verify"
        self.folder.mkdir(parents=True)
        (self.root / "handoff/demo/verify").mkdir()
        self.made = 0

    def request(self, rid, status, patch, stored_id=...):
        """요청 파일을 만든다. 뒤에 만든 요청일수록 파일 시각이 늦다(pending은 만든 순서로 본다)."""
        self.made += 1
        path = self.folder / (rid + ".json")
        path.write_text(json.dumps({
            "id": rid if stored_id is ... else stored_id, "role": "worker-1", "task": "T-1", "base": "base", "sha": "sha-" + patch, "patch": patch, "round": 1,
            "model": "fable", "effort": "medium", "status": status, "created": time.time(), "max_age": 600,
            "started": time.time(), "session_id": "session-1", "tool_use_id": "call-" + rid, "spec_sha256": "spec",
            "wt": str(self.root / ("wt-" + rid)), "common": str(self.root / "absent.git"),
            "record": str(self.root / "handoff/demo/verify" / (rid + ".md"))}))
        os.utime(path, (1000 + self.made, 1000 + self.made))

    def pending(self, patch):
        env = dict(os.environ, HOME=str(self.root), PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run([sys.executable, "-B", str(HOOK), "pending", str(self.folder), "worker-1", "T-1", patch, "spec"],
                              env=env, text=True, capture_output=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def status(self, rid):
        return json.loads((self.folder / (rid + ".json")).read_text())["status"]

    def test_first_made_request_of_the_patch_is_reopened_and_a_later_unstarted_one_is_superseded(self):
        self.request("first", "pending", "patch-a")
        self.request("second", "pending", "patch-a")
        self.assertEqual(self.pending("patch-a"), "OPEN first\n")
        self.assertEqual((self.status("first"), self.status("second")), ("pending", "superseded"))

    def test_later_running_request_of_the_same_patch_is_left_running_while_the_first_is_reopened(self):
        self.request("first", "pending", "patch-a")
        self.request("second", "running", "patch-a")
        self.assertEqual(self.pending("patch-a"), "OPEN first\n")
        self.assertEqual((self.status("first"), self.status("second")), ("pending", "running"))

    def test_request_of_the_patch_is_reopened_whether_a_running_request_of_another_patch_was_made_before_or_after_it(self):
        for order in (("other", "mine"), ("mine", "other")):
            with self.subTest(order=order):
                for rid in order:
                    self.request(rid, "running" if rid == "other" else "pending", "patch-b" if rid == "other" else "patch-a")
                self.assertEqual(self.pending("patch-a"), "OPEN mine\n")
                self.assertEqual((self.status("mine"), self.status("other")), ("pending", "running"))

    def test_last_made_running_request_of_another_patch_is_the_one_reported_busy(self):
        self.request("older", "running", "patch-b")
        self.request("newer", "running", "patch-c")
        self.assertEqual(self.pending("patch-a"), "BUSY newer\n")
        self.assertEqual((self.status("older"), self.status("newer")), ("running", "running"))

    def test_request_whose_id_was_lost_still_counts_as_open(self):
        self.request("broken", "pending", "patch-a", stored_id=None)
        self.request("other", "running", "patch-b")
        self.assertEqual(self.pending("patch-a"), "OPEN None\n")
        self.assertEqual(self.status("other"), "running")

    def test_running_request_whose_id_was_lost_is_still_reported_busy(self):
        self.request("broken", "running", "patch-b", stored_id=None)
        self.assertEqual(self.pending("patch-a"), "BUSY None\n")

    def test_no_verdict_row_is_left_when_open_requests_are_only_reopened_or_superseded(self):
        self.request("first", "pending", "patch-a")
        self.request("second", "pending", "patch-b")
        self.assertEqual(self.pending("patch-a"), "OPEN first\n")
        self.assertEqual(self.status("second"), "superseded")
        self.assertFalse((self.root / "handoff/demo/verdicts.tsv").exists())


if __name__ == "__main__":
    unittest.main()
