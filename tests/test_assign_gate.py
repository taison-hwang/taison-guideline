"""워커가 받은 [배정]이 이 세션이 하던 작업과 무관하면 정리(/clear) 뒤에 시작하게 하는 관문(worker-turn.sh start, herdr-requeue)."""

import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time
import unittest


CORE = Path(__file__).resolve().parents[1] / "core"
HC_STUB = """#!/usr/bin/env python3
import json, os, sys
root, args = os.environ["STUB"], sys.argv[1:]
with open(os.path.join(root, "hc.log"), "a") as log:
    log.write(json.dumps(args, ensure_ascii=False) + "\\n")
if args[0] == "ls" and os.environ.get("STUB_ALONE"):
    print('{"terminals": []}')
elif args[0] == "ls":
    role = [a[5:] for a in args if a.startswith("role=")]
    print(json.dumps({"terminals": [{"address": {"orchestrator": "t1"}.get(role[0] if role else "", "t2")}]}))
elif args[0] == "get":
    print(json.dumps({"created_ms": 1000, "status": {"app": os.environ.get("STUB_APP", "claude-code"), "state": "done"}}))
"""
CLEAR_STUB = """#!/usr/bin/env python3
import json, os, sys
with open(os.path.join(os.environ["STUB"], "clear.log"), "a") as log:
    log.write(json.dumps(sys.argv[1:], ensure_ascii=False) + "\\n")
sys.exit(int(os.environ.get("STUB_CLEAR_RC", "0")))
"""


class GateCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.addCleanup(self.finish_requeue)
        self.handoff = self.root / ".claude/herdr/handoff/demo"
        self.handoff.mkdir(parents=True)
        agents = self.root / "demo/.agents"
        (agents / "bin").mkdir(parents=True)
        (agents / "hooks").mkdir()
        for f in (CORE / "bin").iterdir():
            if f.is_file() and f.name != "herdr-clear":
                os.symlink(f, agents / "bin" / f.name)
        (agents / "hooks/worker-turn.sh").write_bytes((CORE / "hooks/worker-turn.sh").read_bytes())
        (agents / "hooks/worker-turn.sh").chmod(0o755)
        self.agents = agents
        self.stub(agents / "bin/herdr-clear", CLEAR_STUB)
        (self.root / "stub").mkdir()
        self.stub(self.root / "stub/hc", HC_STUB)
        self.env = dict(os.environ, HOME=str(self.root), STUB=str(self.root), HERDR_ROLE="worker-1", HERDR_PROJECT="demo",
                        HC_TERMINAL_ID="t2", HERDR_REQUEUE_SETTLE="0", HERDR_REQUEUE_DELIVERY="0.2", PATH="%s:%s" % (self.root / "stub", os.environ["PATH"]))

    def stub(self, path, text):
        path.write_text(text)
        path.chmod(0o755)

    def received(self):
        f = self.handoff / "received.tsv"
        return [line.split("\t")[5] for line in f.read_text().splitlines()[1:]] if f.exists() else []

    def calls(self, name):
        f = self.root / (name + ".log")
        return [json.loads(line) for line in f.read_text().splitlines()] if f.exists() else []

    def wait_for(self, read):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if read():
                return read()
            time.sleep(0.02)
        self.fail("기다린 일이 일어나지 않았다")

    def running(self):
        """이 시험의 임시 폴더를 부르는, 살아 있는 프로세스"""
        listed = subprocess.run(["ps", "-axww", "-o", "pid=,args="], stdout=subprocess.PIPE, encoding="utf-8", errors="replace", check=True)
        return [int(line.split(None, 1)[0]) for line in listed.stdout.splitlines() if str(self.root) in line]

    def finish_requeue(self):
        """떼어 놓은 herdr-requeue가 끝난 뒤에 임시 폴더를 지운다. 먼저 지우면 가짜 hc가 사라져 진짜 hc를 부르거나, 잠글 자리가 없어 끝없이 기다린다"""
        try:
            self.wait_for(lambda: not self.running())
        except AssertionError:
            for pid in self.running():
                os.kill(pid, signal.SIGKILL)
            raise

    def sent(self, target="t1"):
        return [c[2] for c in self.calls("hc") if c[0] == "send" and c[1] == target]


class AssignGateTest(GateCase):
    def prompt(self, text, session="s1", **env):
        (self.handoff / ".worker-1.session").write_text(session + "\n")
        p = subprocess.run([str(self.agents / "hooks/worker-turn.sh"), "start"], env=dict(self.env, **env), encoding="utf-8",
                           input=json.dumps({"prompt": text, "session_id": session}), stdout=subprocess.PIPE)
        self.assertEqual(p.returncode, 0)
        return json.loads(p.stdout) if p.stdout.strip() else None

    def finish(self, task, tag="병합완료"):
        with open(self.handoff / "reports.tsv", "a") as f:
            f.write("\t".join(["%d" % time.time(), "x", "worker-1", "s1", tag, task, "", "", ""]) + "\n")

    def assertPasses(self, text, **kw):
        before = len(self.received())
        self.assertIsNone(self.prompt(text, **kw))
        self.assertEqual(len(self.received()), before + 1)

    def assertBlocks(self, text, **kw):
        before = self.received()
        out = self.prompt(text, **kw)
        self.assertEqual((out or {}).get("decision"), "block")
        self.assertEqual(self.received(), before)  # 받은 것으로 적으면 정리 뒤 다시 온 배정이 재배정으로 보인다
        return out["reason"]

    def test_first_assignment_and_reassignment_of_the_same_task_pass(self):
        self.assertPasses("[배정] A-1 시작한다")
        self.assertPasses("[배정] A-1 보완한다")

    def test_merge_order_passes(self):
        self.assertPasses("[배정] A-1 시작한다")
        self.assertPasses("[병합] B-2 판정 SHA abc")

    def test_other_task_is_cleared_and_resent_unwrapped_when_the_earlier_one_is_merged(self):
        self.assertPasses("[배정] A-1 시작한다")
        self.finish("A-1")
        self.assertBlocks('\n\n<pasted_content id="e6a5">\n<hc from="t1">[배정] B-2 첫 줄\n둘째 줄</hc>\n</pasted_content id="e6a5">')
        self.assertEqual(self.wait_for(lambda: self.calls("clear")), [["--if-idle", "--terminal", "t2", "--send", "[배정] B-2 첫 줄\n둘째 줄", "worker-1"]])

    def test_the_resent_assignment_passes_because_clear_gave_a_new_session(self):
        self.assertPasses("[배정] A-1 시작한다")
        self.assertPasses("[배정] B-2 시작한다", session="s2")

    def test_declared_continuation_passes_only_for_a_task_this_session_received(self):
        self.assertPasses("[배정] A-1 시작한다")
        self.finish("A-1")
        self.assertPasses("[배정] B-2 시작한다\n이어서: A-1")
        self.assertBlocks("[배정] C-3 시작한다\n이어서: Z-9")

    def test_unfinished_earlier_task_is_not_cleared_but_returned_to_the_orchestrator(self):
        for tag in (None, "진행", "완료"):
            with self.subTest(tag=tag):
                task = "A-%s" % tag
                self.assertPasses("[배정] %s 시작한다" % task, session=task)
                if tag:
                    self.finish(task, tag)
                self.assertBlocks("[배정] B-2 시작한다", session=task)
                note = self.wait_for(lambda: [m for m in self.sent() if task in m])[0]
                self.assertIn("[반려]", note)
                self.assertIn("B-2", note)
                self.assertEqual(self.calls("clear"), [])

    def test_reassigned_after_merge_counts_as_unfinished(self):
        self.assertPasses("[배정] A-1 시작한다")
        self.finish("A-1")
        time.sleep(1.1)  # 장부의 시각은 초 단위다
        self.assertPasses("[배정] A-1 다시 고친다")
        self.assertBlocks("[배정] B-2 시작한다")
        self.wait_for(self.sent)
        self.assertEqual(self.calls("clear"), [])

    def test_answer_after_the_merge_does_not_reopen_the_task(self):
        self.assertPasses("[배정] A-1 시작한다")
        self.finish("A-1")
        self.finish("A-1", "답변")
        self.assertBlocks("[배정] B-2 시작한다")
        self.wait_for(lambda: self.calls("clear"))

    def test_messages_bundled_with_an_unrelated_assignment_are_sent_again(self):
        for i, other in enumerate(("[병합] A-1 판정 SHA abc", "[판정] A-1 ISSUES 기록 x.md")):
            for j, order in enumerate(((other, "[배정] B-2 한다"), ("[배정] B-2 한다", other))):
                with self.subTest(order=order):
                    self.assertPasses("[배정] A-1 시작한다", session="s%d%d" % (i, j))
                    self.assertBlocks("\n".join('<hc from="t1">%s</hc>' % m for m in order), session="s%d%d" % (i, j))
                    n = 2 * i + j
                    self.assertEqual(self.wait_for(lambda: self.sent("t2")[n:]), [other])
                    self.assertIn("[반려] worker-1 B-2", self.wait_for(lambda: self.sent()[n:])[0])
        self.assertEqual(self.calls("clear"), [])

    def test_line_of_the_body_that_looks_like_an_order_is_not_an_order(self):
        self.assertPasses("[배정] A-1 시작한다")
        self.assertPasses("[배정] A-1 보완한다\n[배정] C-3 은 다른 워커가 한다")
        self.finish("A-1")
        time.sleep(1.1)
        self.finish("A-1")
        self.assertBlocks("[배정] B-2 한다\n[병합] 지시는 판정 뒤에 온다")
        self.wait_for(lambda: self.calls("clear"))

    def test_message_glued_to_the_blocked_text_is_cut_off_and_sent_again(self):
        self.assertPasses("[배정] A-1 시작한다")
        blocked = '<pasted_content id="%s">\n<hc from="t1">[배정] B-2 한다\n둘째  줄.</hc>\n</pasted_content id="%s">'
        self.assertBlocks(blocked % ("a1", "a1"), HERDR_REQUEUE_SETTLE="1")
        self.assertBlocks("\n\n" + blocked % ("b2", "b2") + '<hc from="t1">[배정] A-1 보완한다</hc>', HERDR_REQUEUE_SETTLE="1")
        self.assertEqual(self.wait_for(lambda: self.sent("t2")), ["[배정] A-1 보완한다"])
        self.wait_for(self.sent)
        time.sleep(0.3)
        self.assertEqual(len(self.sent()), 1)
        self.assertIn("[반려] worker-1 B-2", self.sent()[0])

    def test_clear_or_a_copy_after_the_blocked_text_is_not_sent_as_a_message(self):
        self.assertPasses("[배정] A-1 시작한다")
        self.assertBlocks("[배정] B-2 한다", HERDR_REQUEUE_SETTLE="1")
        self.assertBlocks("[배정] B-2 한다[배정] B-2 한다", HERDR_REQUEUE_SETTLE="1")
        self.assertBlocks("[배정] B-2 한다/clear", HERDR_REQUEUE_SETTLE="1")
        self.wait_for(self.sent)
        time.sleep(0.3)
        self.assertEqual((self.sent("t2"), len(self.sent())), ([], 1))

    def test_same_assignment_with_an_added_line_is_not_cut_once_the_input_is_empty(self):
        self.assertPasses("[배정] A-1 시작한다")
        self.assertBlocks("[배정] B-2 한다")
        self.wait_for(self.sent)
        self.assertPasses("[배정] B-2 한다\n이어서: A-1")

    def test_turned_off_by_setting(self):
        (self.agents / "harness.env").write_text("HERDR_ASSIGN_GATE=0\n")
        self.assertPasses("[배정] A-1 시작한다")
        self.assertPasses("[배정] B-2 시작한다")


class RequeueTest(GateCase):
    def requeue(self, *options, text="[배정] B-2 한다", **env):
        return subprocess.run([str(self.agents / "bin/herdr-requeue"), *options, "B-2", text], env=dict(self.env, **env),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8")

    def start_turn(self):
        (self.handoff / ".worker-1.turn-start").write_text("%d\n" % time.time())

    def keys(self):
        return [c[1:] for c in self.calls("hc") if c[0] == "keys"]

    def test_empties_the_input_claude_code_gave_back_before_clearing(self):
        self.assertEqual(self.requeue().returncode, 0)
        self.assertEqual({k for call in self.keys() for k in call[1:]}, {"ctrl+u"})  # ctrl+c는 그사이 시작한 턴을 끊는다
        self.assertEqual(len(self.calls("clear")), 1)

    def test_turn_started_after_the_block_is_not_cleared(self):
        self.start_turn()
        self.requeue("--turn", "0")
        self.assertEqual(self.calls("clear"), [])
        self.assertIn("[반려]", self.sent()[0])

    def test_copy_of_an_assignment_that_already_started_is_dropped_silently(self):
        self.start_turn()
        (self.handoff / "assign/worker-1").mkdir(parents=True)
        (self.handoff / "assign/worker-1/B-2.txt").write_text('<hc from="t2">[배정] B-2 한다</hc>\n')
        (self.handoff / "received.tsv").write_text("head\n%d\tx\tworker-1\ts2\t배정\tB-2\t일반\t\n" % (time.time() + 5))
        self.assertEqual(self.requeue("--turn", "0").returncode, 0)
        self.assertEqual(self.sent(), [])
        self.requeue("--turn", "0", text="[배정] B-2 다른 내용")
        self.assertIn("[반려]", self.sent()[0])

    def test_result_reaches_the_user_when_no_session_can_take_it(self):
        (self.agents / "bin/herdr-notify").unlink()
        self.stub(self.agents / "bin/herdr-notify", CLEAR_STUB.replace("clear.log", "notify.log"))
        self.requeue(STUB_CLEAR_RC="3", STUB_ALONE="1")
        self.assertIn("B-2", " ".join(self.calls("notify")[0]))

    def test_does_not_press_ctrl_c_in_codex_where_it_would_quit(self):
        self.requeue(STUB_APP="codex")
        self.assertEqual(self.keys(), [])
        self.assertEqual(len(self.calls("clear")), 1)

    def test_overlapping_run_waits_for_the_first_and_then_empties_its_own_text(self):
        lock = self.handoff / ".worker-1.requeue.lockd"
        lock.mkdir()
        (lock / "pid").write_text("%d\n" % os.getpid())
        second = subprocess.Popen([str(self.agents / "bin/herdr-requeue"), "--turn", "0", "B-2", "[배정] B-2 한다"], env=self.env,
                                  stdout=subprocess.DEVNULL)
        self.addCleanup(second.wait)
        time.sleep(0.5)
        self.assertEqual(self.keys(), [])
        self.start_turn()
        (lock / "pid").unlink()
        lock.rmdir()
        second.wait(20)
        self.assertTrue(self.keys())
        self.assertEqual(self.calls("clear"), [])
        self.assertIn("[반려]", self.sent()[0])

    def test_tells_the_orchestrator_the_result(self):
        self.requeue()
        self.assertIn("[정리] worker-1", self.sent()[0])

    def test_failed_clear_returns_the_assignment(self):
        self.requeue(STUB_CLEAR_RC="3")
        self.assertIn("[반려]", self.sent()[0])
        self.assertIn("B-2", self.sent()[0])


if __name__ == "__main__":
    unittest.main()
