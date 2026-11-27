"""Focused regression tests for the watcher's end-report relay."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "core/bin/herdr-end-report"
TELL = SCRIPT.with_name("herdr-tell")


class EndReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.handoff = self.root / ".claude/herdr/handoff/demo"
        self.handoff.mkdir(parents=True)
        stub = self.root / "hc"
        stub.write_text("""#!/usr/bin/env python3
import json, os, pathlib, sys
root = pathlib.Path(os.environ['TEST_ROOT'])
args = sys.argv[1:]
if args[0] == 'ls':
    if '--all' in args:
        print(json.dumps({'terminals': [{'address': a} for a in json.loads((root / 'terminals.json').read_text())]}))
    elif 'role=commander' in args and not os.environ.get('TEST_NO_COMMANDER'):
        print(json.dumps({'terminals': [{'address': 'commander-1'}]}))
    else:
        print('{"terminals": []}')
elif args[0] == 'get':
    print(json.dumps(json.loads((root / 'terminals.json').read_text()).get(args[1], {})))
elif args[0] == 'send':
    with (root / 'sent.log').open('a') as out:
        out.write(args[1] + ' ' + args[2] + '\\n')
""")
        stub.chmod(0o755)
        (self.root / "terminals.json").write_text("{}")
        self.env = dict(os.environ, HOME=str(self.root), TEST_ROOT=str(self.root),
                        HERDR_PROJECT="demo", HERDR_ENDREPORT_GRACE="0", HERDR_NOTIFY="0",
                        PATH=f"{self.root}:{os.environ['PATH']}")
        self.now = int(time.time())

    def run_watcher(self):
        subprocess.run([str(SCRIPT)], env=self.env, check=True)

    def sent(self):
        log = self.root / "sent.log"
        return log.read_text() if log.exists() else ""

    def test_missing_forward_once_and_forwarded_event_suppressed(self):
        (self.handoff / "reports.tsv").write_text(
            "epoch\ttime\trole\tsession_id\ttag\ttask\tsha\tresult\tmessage\n"
            f"{self.now-10}\tt\tworker-1\ts1\t병합완료\tA-1\tabc\t\t[병합완료] A-1 abc\n"
            f"{self.now-9}\tt\tworker-2\ts2\t차단\tB-1\t\t\t[차단] B-1 이유\n"
            f"{self.now-8}\tt\torchestrator\ts3\t차단\tB-1\t\t\t[차단] B-1\n"
        )
        self.run_watcher()
        self.run_watcher()
        self.assertEqual(self.sent().count("[종료 보고 누락]"), 1)
        self.assertIn("A-1", self.sent())
        self.assertNotIn("B-1", self.sent())

    def test_finished_worker_is_not_a_completed_task_and_idle_is_ignored(self):
        (self.root / "terminals.json").write_text(json.dumps({
            "worker-1": {"address": "worker-1", "state": "finished", "finished_ms": (self.now-2)*1000,
                         "reason": "killed", "labels": {"role": "worker-1"}},
            "worker-2": {"address": "worker-2", "state": "live", "status": {"state": "idle"},
                         "labels": {"role": "worker-2"}},
        }))
        self.run_watcher()
        self.assertIn("세션 종료: killed", self.sent())
        self.assertIn("세션 종료는 작업 완료가 아님", self.sent())
        self.assertNotIn("worker-2", self.sent())

    def test_linked_project_only_commander_to_commander(self):
        agents = self.root / ".agents"
        (agents / "bin").mkdir(parents=True)
        shutil.copy2(TELL, agents / "bin/herdr-tell")
        (agents / "harness.env").write_text("HERDR_LINKED_PROJECTS='books uni-auth'\n")
        command = [str(agents / "bin/herdr-tell"), "--project", "books", "--to", "commander", "요청"]
        env = dict(self.env, HERDR_ROLE="commander")
        subprocess.run(command, env=env, check=True, capture_output=True, text=True)
        self.assertIn("[연동 demo → books] 요청", self.sent())
        before = self.sent()
        self.assertNotEqual(subprocess.run(command, env=dict(env, HERDR_ROLE="worker-1"),
                                           capture_output=True).returncode, 0)
        self.assertNotEqual(subprocess.run([*command[:2], "other", *command[3:]], env=env,
                                           capture_output=True).returncode, 0)
        self.assertNotEqual(subprocess.run([str(agents / "bin/herdr-tell"), "--project", "books",
                                           "--to", "worker-1", "요청"], env=env,
                                           capture_output=True).returncode, 0)
        self.assertEqual(self.sent(), before)

    def test_missing_commander_queues_notice_once(self):
        self.env["TEST_NO_COMMANDER"] = "1"
        (self.handoff / "reports.tsv").write_text(
            "epoch\ttime\trole\tsession_id\ttag\ttask\tsha\tresult\n"
            f"{self.now-10}\tt\tworker-1\ts1\t차단\tC-1\t\t\n"
        )
        self.run_watcher()
        self.run_watcher()
        pending = (self.handoff / "pending-decisions.md").read_text()
        self.assertEqual(pending.count("[종료 보고 누락]"), 1)
        self.assertIn("C-1", pending)

    def test_reassignment_after_completion_is_not_final_completion(self):
        (self.handoff / "reports.tsv").write_text(
            "epoch\ttime\trole\tsession_id\ttag\ttask\tsha\tresult\n"
            f"{self.now-20}\tt\tworker-1\ts1\t완료\tD-1\tabc\t\n"
        )
        (self.handoff / "received.tsv").write_text(
            "epoch\ttime\trole\tsession_id\ttag\ttask\tgrade\tverify\n"
            f"{self.now-10}\tt\tworker-2\ts2\t배정\tD-1\t일반\t\n"
        )
        self.run_watcher()
        self.assertIn("이전 완료는 최종 작업 완료가 아님", self.sent())
        self.assertIn("D-1", self.sent())


if __name__ == "__main__":
    unittest.main()
