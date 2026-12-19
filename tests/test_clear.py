"""herdr-clear의 끝 코드와 문구, hc에 치고 보내는 것, 표시 파일. 기다림·확인의 시간 가지는 smoke.sh가 본다."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


CLEAR = str(Path(__file__).resolve().parents[1] / "core/bin/herdr-clear")
HC_STUB = """#!/usr/bin/env python3
import json, os, sys, time
root, args = os.environ["STUB"], sys.argv[1:]
with open(os.path.join(root, "hc.log"), "a") as log:
    log.write(" ".join(args) + "\\n")
if args[0] in os.environ.get("STUB_FAILS", "").split():
    sys.exit(1)
born = dict(pair.split("=") for pair in os.environ.get("STUB_TERMINALS", "t1=1000").split())
if args[0] == "ls":
    print(json.dumps({"terminals": [{"address": address} for address in born]}))
elif args[0] == "get":
    print(json.dumps({"created_ms": int(born[args[1]]),
                      "status": {"app": os.environ.get("STUB_APP", "claude-code"), "state": os.environ.get("STUB_STATE", "idle")}}))
elif args[0] == "keys" and os.environ.get("STUB_CLEARS", "1") == "1":
    with open(os.path.join(os.environ["STUB_HANDOFF"], "sessions.tsv"), "a") as ledger:
        ledger.write("%d\\tx\\t%s\\tclaude\\tx\\tx\\tclear\\tx\\t%s\\n" % (time.time(), os.environ["STUB_ROLE"], args[1]))
elif args[0] == "read":
    print(os.environ.get("STUB_SCREEN", "> "))
"""
USAGE = ('  herdr-clear <역할>                       쉬기를 기다려 /clear 뒤 "재개"를 보낸다\n'
         '  herdr-clear --send "<메시지>" <역할>     /clear 뒤 그 메시지(예: [배정] …)를 보낸다\n'
         "  herdr-clear --if-idle <역할>             지금 쉬고 있을 때만 한다. 바쁘면 끝 코드 3(감시자가 쓴다)\n"
         "  herdr-clear --terminal <t> <역할>        역할의 가장 최근 세션 대신 그 터미널을 정리한다(herdr-requeue가 쓴다)\n")


class ClearTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.handoff = self.root / ".claude/herdr/handoff/demo"
        self.handoff.mkdir(parents=True)
        (self.root / "bin").mkdir()
        stub = self.root / "bin/hc"
        stub.write_text(HC_STUB)
        stub.chmod(0o755)
        self.marks = [self.handoff / name for name in (".worker-1.ctx", ".worker-1.compacts", ".orchestrator.clear-request")]
        for mark in self.marks:
            mark.write_text("x")
        self.env = dict(os.environ, HOME=str(self.root), STUB=str(self.root), STUB_HANDOFF=str(self.handoff),
                        STUB_ROLE="worker-1", HERDR_PROJECT="demo", HERDR_CLEAR_IDLE_WAIT="0", HERDR_CLEAR_CONFIRM_WAIT="2",
                        PATH="%s:%s" % (self.root / "bin", os.environ["PATH"]))

    def clear(self, *args, **env):
        done = subprocess.run([CLEAR, *args], env=dict(self.env, **env), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8")
        return done.returncode, done.stdout, done.stderr

    def hc_calls(self, *verbs):
        log = self.root / "hc.log"
        return [line for line in (log.read_text().splitlines() if log.exists() else []) if line.split()[0] in verbs]

    def left(self):
        return [mark.name for mark in self.marks if mark.exists()]

    def test_types_clear_then_sends_resume_and_removes_the_roles_marks(self):
        self.assertEqual(self.clear("worker-1"), (0, "정리함: worker-1(t1), 보냄: 재개\n", ""))
        self.assertEqual(self.hc_calls("keys", "send"), ["keys t1 / c l e a r enter", "send t1 재개"])
        self.assertEqual(self.left(), [".orchestrator.clear-request"])

    def test_orchestrator_also_loses_its_clear_request_and_the_message_is_shown_cut(self):
        for name in (".orchestrator.ctx", ".orchestrator.compacts"):
            (self.handoff / name).write_text("x")
        message = "[배정] " + "가" * 80
        self.assertEqual(self.clear("--if-idle", "--send", message, "orchestrator", STUB_ROLE="orchestrator"),
                         (0, "정리함: orchestrator(t1), 보냄: %s\n" % message[:60], ""))
        self.assertEqual(self.hc_calls("send"), ["send t1 " + message])
        self.assertEqual(sorted(p.name for p in self.handoff.glob(".*")), [".worker-1.compacts", ".worker-1.ctx"])

    def test_newest_terminal_of_the_role_is_the_one_cleared(self):
        code, out, _ = self.clear("worker-1", STUB_TERMINALS="t1=3000 t2=9000 t3=5000")
        self.assertEqual((code, out), (0, "정리함: worker-1(t2), 보냄: 재개\n"))
        self.assertEqual(self.hc_calls("keys", "send"), ["keys t2 / c l e a r enter", "send t2 재개"])

    def test_no_session_of_the_role_is_1(self):
        self.assertEqual(self.clear("worker-1", STUB_TERMINALS=""), (1, "", "demo의 worker-1 세션을 찾지 못했다\n"))
        self.assertEqual(self.hc_calls("keys", "send"), [])

    def test_busy_session_is_3_and_nothing_is_typed(self):
        for args in (("--if-idle", "worker-1"), ("worker-1",)):
            self.assertEqual(self.clear(*args, STUB_STATE="working"),
                             (3, "", "worker-1(t1)이 쉬고 있지 않아(상태 working) 정리하지 않았다\n"))
        self.assertEqual(self.clear("worker-1", STUB_STATE=""), (3, "", "worker-1(t1)이 쉬고 있지 않아(상태 모름) 정리하지 않았다\n"))
        self.assertEqual(self.hc_calls("keys", "send", "wait"), [])
        self.assertEqual(len(self.left()), 3)

    def test_failing_to_type_is_1(self):
        self.assertEqual(self.clear("worker-1", STUB_FAILS="keys"), (1, "", "t1 에 /clear를 치지 못했다\n"))
        self.assertEqual(self.hc_calls("send"), [])
        self.assertEqual(len(self.left()), 3)

    def test_failing_to_send_after_the_clear_is_1_and_marks_stay(self):
        self.assertEqual(self.clear("worker-1", STUB_FAILS="send"), (1, "", "t1 에 '재개'를 보내지 못했다\n"))
        self.assertEqual(len(self.left()), 3)

    def test_refused_clear_is_3(self):
        self.assertEqual(self.clear("worker-1", STUB_CLEARS="0", STUB_SCREEN="/clear is disabled while working"),
                         (3, "", "worker-1(t1)이 /clear를 거부했다(작업 중). 끝나기를 기다렸다가 다시 한다\n"))
        self.assertEqual(self.hc_calls("send"), [])

    def test_claude_code_session_without_a_clear_record_is_3(self):
        self.assertEqual(self.clear("worker-1", STUB_CLEARS="0", HERDR_CLEAR_CONFIRM_WAIT="1"), (
            3, "", "worker-1(t1)에 /clear를 쳤지만 1초 안에 정리됐는지 확인하지 못했다(세션 장부에 그 안에 생긴 정리 기록이 없다). "
                   "메시지를 보내지 않았다. 세션이 쉬는지 보고 다시 실행한다\n"))
        self.assertEqual(self.hc_calls("send"), [])
        self.assertEqual(len(self.left()), 3)

    def test_session_that_leaves_no_record_is_taken_as_cleared_with_a_notice(self):
        self.assertEqual(self.clear("worker-1", STUB_CLEARS="0", STUB_APP="codex"), (
            0, "정리함: worker-1(t1), 보냄: 재개\n",
            "worker-1(t1)은 정리된 기록을 남기지 않는 세션(Codex, 또는 hc가 앱을 알려 주지 않고 세션 장부에도 이 터미널의 기록 없음)이라 "
            "정리됐는지 확인하지 못했다. 화면에 거부 문구가 없어 정리한 것으로 본다\n"))
        self.assertEqual(self.hc_calls("send"), ["send t1 재개"])

    def test_usage_and_bad_settings_are_2_before_any_hc_call(self):
        for args in ((), ("worker-1", "worker-2"), ("",), ("--send", "메시지")):
            self.assertEqual(self.clear(*args), (2, "", USAGE))
        self.assertEqual(self.clear("--no-such", "worker-1")[0], 2)
        self.assertEqual(self.clear("worker-1", HERDR_CLEAR_CONFIRM_WAIT="곧"),
                         (2, "", "HERDR_CLEAR_IDLE_WAIT·HERDR_CLEAR_CONFIRM_WAIT는 초(정수)로 준다\n"))
        self.assertEqual(self.hc_calls("ls", "get", "keys", "send"), [])


if __name__ == "__main__":
    unittest.main()
