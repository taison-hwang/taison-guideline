"""설치된 herdr-report가 같은 작업·SHA의 보고를 뒤에서 한 번만 돌리고, 판정과 [완료]를 한 번씩만 알리는지 확인한다(H-07).

실행: python3 -B tests/test_verify_same_report.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import hashlib
import os
import subprocess
import sys
import time
import unittest

import installed_project as installed
from installed_project import fake, lines, read

setUpModule = installed.setUpModule

RUNNING = "검사·독립 검증 중(뒤에서)"
ALREADY = "이미 뒤에서 돌고 있어"

# herdr-report의 tell_author_once만 꺼내, 첫 표 읽기에서만 sent가 없는 것으로 보이게 하고 부른다: <herdr-report> <표가 있는 폴더>
TELL_ONCE = """
import ast, builtins, hashlib, io, os, subprocess, sys, time
sys.dont_write_bytecode = True
source, folder = sys.argv[1:]
with open(source, encoding="utf-8") as f:
    body = ast.parse(f.read()).body
(tell,) = [node for node in body if isinstance(node, ast.FunctionDef) and node.name == "tell_author_once"]
sys.path.insert(0, os.path.dirname(source))
import herdr_lib as h
hidden = []
def late_open(path, mode="r", *args, **options):
    if ".sent-" in str(path) and "r" in mode and not hidden:
        hidden.append(path)
        return io.BytesIO(b"")
    return builtins.open(path, mode, *args, **options)
def send(terminal, message):
    return subprocess.run(["hc", "send", terminal, message], stdout=subprocess.DEVNULL).returncode == 0
names = dict(HC="t13", ROLE="worker-13", task="V-48", bg_sha="abc", dir_=folder, h=h, hashlib=hashlib, os=os, time=time, open=late_open, hc_send=send)
exec(compile(ast.Module(body=[tell], type_ignores=[]), source, "exec"), names)
print(names["tell_author_once"]("ISSUES x r", "[판정] V-48 ISSUES x r"), len(hidden))
"""


class SameReportCase(installed.VerifyCase):
    def setUp(self):
        super().setUp()
        self.earlier_work()

    def all_sent(self, text):
        """그 글이 든, hc를 부른 줄의 수(가짜 hc가 실패시킨 것도 센다)"""
        return sum(text in line for line in lines(self.hc_log))

    def progress(self, task, head):
        """그 커밋의 뒤 실행을 새로 띄웠다고, 누구에게든 알린 횟수"""
        return self.all_sent("[진행] %s 커밋 %s %s" % (task, head[:12], RUNNING))

    def assert_told(self, task, head, times):
        """뒤 실행을 그만큼 새로 띄웠고, 이미 돌고 있다고 알린 적은 없다"""
        self.assertEqual((self.progress(task, head), self.all_sent(ALREADY)), (times, 0), read(self.hc_log))

    def assert_done_once(self, message, head):
        """그 보고의 [완료]가 그 커밋의 검사와 판정을 붙여 한 번만 갔다"""
        task = message.split()[0]
        (done,) = self.sent("t9", "[완료] %s " % task)
        self.assertRegex(done, r"^\[완료\] %s · 검사 PASS %s · 독립 검증 PASS %s " % (message.replace("+", r"\+"), head, head[:12]))

    def ended_in(self, seconds):
        """[완료]나 [판정]을 보낸 뒤 실행에 끝날 시간을 준다"""
        self.give(seconds, lambda: not self.background())

    def not_running(self, out):
        """다시 보낸 보고가, 결과를 보낸 앞 실행을 아직 도는 것으로 보지 않았다"""
        self.by_then(ALREADY not in out, "결과를 보낸 앞 실행이 끝남")

    def failed_check(self, task, head):
        """검사 FAIL을 Orchestrator까지 알리기를 기다린다"""
        self.within_sent("t9", "%s 커밋 %s 검사 FAIL, 작성 세션" % (task, head[:12]))


class RepeatTest(SameReportCase):
    """도는 동안이나 끝난 뒤에 다시 보낸 보고"""

    def asked_again(self):
        """검증이 도는 V-30을 다시 보낸 (커밋, 그 보고의 출력)"""
        head = self.assigned("V-30", {"e.txt": "e\n"})
        self.close_gate("ISSUES")
        self.reported("--bg", "[완료] V-30 첫 보고")
        self.within_started(0)
        self.give_check(head)
        return head, self.reported("[완료] V-30 상태 확인")

    def sent_together(self):
        """V-31의 같은 보고 둘을 동시에 보낸 커밋. 검증은 아직 돈다"""
        head = self.assigned("V-31", {"f.txt": "f\n"})
        self.close_gate("PASS")
        both = [self.start("bin/herdr-report", "--bg", "[완료] V-31 a", cwd=self.work) for _ in range(2)]
        for run in both:
            self.assertEqual(run.finish(), 0, run.out + run.err)
        self.within_started(0)
        return head

    def together_done(self):
        head = self.sent_together()
        self.open_gate()
        self.within_sent("t9", "[완료] V-31 a")
        return head

    def three_reports(self):
        """V-32가 도는 동안 같은 커밋의 V-33과 V-32의 새 커밋을 보낸 (앞 커밋, 새 커밋)"""
        first = self.assigned("V-32", {"g.txt": "g\n"})
        self.assign("V-33", self.work)
        self.close_gate("PASS")
        self.reported("--bg", "[완료] V-32 첫")
        self.within_started(0)
        self.give_check(first)
        self.reported("--bg", "[완료] V-33 같은 SHA")
        second = self.commit(self.work, {"g.txt": "g\ng2\n"})
        self.reported("--bg", "[완료] V-32 고침")
        return first, second

    def test_state_of_running(self):
        """[H-07] 검증이 도는 동안 같은 작업·SHA를 다시 보내면 새로 띄우지 않고 앞 실행의 상태(독립 검증 실행 중)를 알림"""
        head, out = self.asked_again()
        self.assertEqual(self.progress("V-30", head), 1)
        self.assertEqual(self.all_sent(ALREADY), 1)
        (told,) = self.sent("t9", "[진행] V-30 커밋 %s 같은 보고가 %s" % (head[:12], ALREADY))
        self.assertIn("독립 검증 실행 중", told)
        self.assertIn("독립 검증 실행 중", out)

    def test_not_done_yet(self):
        """[H-07] 대기 중 재요청은 [완료]를 보내지 않음"""
        self.asked_again()
        self.assertEqual(len(self.sent("t9", "V-30")), 2)
        self.assert_not_sent("[완료] V-30")

    def test_two_estimates(self):
        """[H-07] 검사·독립 검증 [진행]은 검사 예상과 독립 검증 예상을 따로 적음"""
        self.other_work("V-21", {"l.txt": "l\n"})
        head, _ = self.asked_again()
        (told,) = self.sent("t9", "[진행] V-30 커밋 %s %s" % (head[:12], RUNNING))
        self.assertIn("%s 검사 예상 최대 2m(지난 PASS 1회 중) · 독립 검증 예상 최대 3m(지난 판정 3회 중) · 대기열 0건" % RUNNING, told)

    def test_one_verdict(self):
        """[H-07] 판정 하나는 작성 세션 [판정] 한 번, Orchestrator [진행] 한 번만(검증도 한 번)"""
        head, _ = self.asked_again()
        self.open_gate()
        self.within_sent("t9", "V-30 커밋 %s 독립 검증 ISSUES" % head[:12])
        self.told_in(3, "[판정] V-30 ISSUES")
        self.background_done()
        self.assertEqual(len(self.sent("t13", "[판정] V-30 ISSUES")), 1)
        self.assertEqual(len(self.sent("t9", "[진행] V-30 커밋 %s 독립 검증 ISSUES" % head[:12])), 1)
        self.assertEqual(self.verifications(), 1)

    def test_sent_together(self):
        """[H-07] 동시에 보낸 같은 보고는 하나만 뒤에서 돌림"""
        head = self.sent_together()
        self.assertEqual((self.progress("V-31", head), self.all_sent(ALREADY)), (1, 1))
        self.assertEqual(len(self.sent("t9", "[진행] V-31 커밋 %s 같은 보고가 %s" % (head[:12], ALREADY))), 1)

    def test_together_done_once(self):
        """[H-07] 동시 요청의 [완료]는 한 번만 감"""
        head = self.together_done()
        self.background_done()
        self.assert_done_once("V-31 a", head)
        self.assertEqual(self.verifications(), 1)

    def test_after_done(self):
        """[H-07] 끝난 뒤 다시 보내면 지금처럼 판정을 붙여 곧바로 보냄"""
        head = self.together_done()
        self.ended_in(3)
        self.hc_log.write_text("")
        self.not_running(self.reported("[완료] V-31 다시"))
        self.assert_sent("t9", "[완료] V-31 다시 · 독립 검증 PASS %s %s · 검사 PASS %s" % (head[:12], self.record("V-31", head), head))

    def test_other_reports(self):
        """[H-07] 다른 작업(같은 SHA)과 새 SHA는 앞 실행이 돌아도 새로 띄움"""
        first, second = self.three_reports()
        self.assert_told("V-33", first, 1)
        self.assert_told("V-32", second, 1)

    def test_each_done_once(self):
        """[H-07] 세 보고가 각각 제 SHA의 검사·판정으로 한 번씩 감(중복 제거로 빠진 결과 없음)"""
        first, second = self.three_reports()
        self.open_gate()
        for message in "V-32 고침", "V-33 같은 SHA", "V-32 첫":
            self.within_sent("t9", "[완료] " + message)
        self.background_done()
        self.assertEqual(len(self.sent("t9", "[완료]")), 3)
        for message, head in ("V-32 첫", first), ("V-33 같은 SHA", first), ("V-32 고침", second):
            (done,) = self.sent("t9", "[완료] %s · " % message)
            self.assertRegex(done, r"^\[완료\] %s · 검사 PASS %s · 독립 검증 PASS %s %s/verify/%s-%s-\d\.md" % (
                message, head, head[:12], self.handoff, message.split()[0], head[:12]))

    def test_after_failed_check(self):
        """[H-07] 검사 FAIL을 알린 뒤 같은 SHA 재시도는 새로 돎"""
        self.other_work("V-04", {"broken.txt": ""})  # 다른 작업이 같은 패치로 받은 PASS는 이 작업의 판정이 아니다
        head = self.assigned("V-34", {"broken.txt": ""})
        self.close_gate("PASS")
        self.reported("--bg", "[완료] V-34 x")
        self.within_sent("t9", "V-34 커밋 %s 검사 FAIL" % head[:12])
        self.reported("--bg", "[완료] V-34 재시도")
        self.assert_told("V-34", head, 2)

    def test_after_no_verdict(self):
        """[H-07] 판정 없이 끝난 뒤 같은 SHA를 다시 보내면 새로 돌아 [완료]"""
        head = self.assigned("V-35", {"h.txt": "h\n"})
        self.answer("SILENT")
        self.reported("--bg", "[완료] V-35 x")
        self.within_sent("t9", "V-35 커밋 %s 독립 검증 실패(판정 없음)" % head[:12])
        self.ended_in(1)
        self.answer("PASS")
        self.not_running(self.reported("--bg", "[완료] V-35 x"))
        self.within_sent("t9", "[완료] V-35 x")
        self.background_done()
        self.assert_told("V-35", head, 2)
        self.assert_done_once("V-35 x", head)


class DeliveryTest(SameReportCase):
    """전송이 늦거나 실패하는 사이에 온 같은 보고"""

    def failed_and_retried(self):
        """검사 FAIL을 작성 세션이 받자마자(Orchestrator에 보내는 중) 같은 커밋을 다시 보낸 V-41. 검증은 아직 돈다"""
        self.other_work("V-04", {"broken.txt": ""})
        head = self.assigned("V-41", {"broken.txt": ""})
        self.close_gate("PASS")
        self.hold_hc("[진행] V-41 커밋 %s 검사 FAIL" % head[:12], 3, 0)
        self.reported("--bg", "[완료] V-41 x")
        self.within_sent("t13", "[검사 FAIL] V-41")
        self.reported("--bg", "[완료] V-41 재시도")
        return head

    def first_claimed(self, message, head):
        """그 보고가 뒤 실행 표지를 쥐고 0.5초가 지났거나 [진행] 전송이 붙잡힌 때의 (보고, 표지)"""
        first = self.start("bin/herdr-report", "--bg", "[완료] " + message, cwd=self.work)
        marks = lambda: list(self.handoff.glob(".worker-13.bg-c-%s-*-%s.run" % (message.split()[0], head[:12])))
        (mark,) = self.within(30, "첫 보고가 표지를 쥠", marks)
        self.give(0.5, self.hc_held)
        return first, mark

    def test_first_progress_failed(self):
        """[H-07] 먼저 쥔 요청의 [진행] 전송이 실패하면 기다리던 같은 요청이 띄워 [완료]가 한 번 감"""
        head = self.assigned("V-40", {"i.txt": "i\n"})
        self.hold_hc("[진행] V-40 커밋 %s 검사·독립 검증 중" % head[:12], 2, 1)
        first, _ = self.first_claimed("V-40 첫", head)
        self.reported("--bg", "[완료] V-40 둘째")
        self.assertEqual(first.finish(), 1, first.out + first.err)
        self.within_sent("t9", "[완료] V-40 둘째")
        self.background_done()
        self.assertEqual(self.all_sent("FAILED send t9 [진행] V-40"), 1)
        self.assert_told("V-40", head, 2)  # 실패한 첫 전송까지
        self.assert_done_once("V-40 둘째", head)
        self.assertEqual(self.verifications(), 1)

    def test_retry_while_telling(self):
        """[H-07] 검사 FAIL 알림 직후의 같은 SHA 재시도는 새로 돎"""
        self.assert_told("V-41", self.failed_and_retried(), 2)

    def test_retry_told_once(self):
        """[H-07] 재시도한 패치의 판정은 작성 세션에 한 번만 감(검증도 한 번)"""
        self.failed_and_retried()
        self.within_sent("t13", "[검사 FAIL] V-41", 2)
        self.open_gate()
        self.within_sent("t13", "[판정] V-41")
        self.background_done()
        self.assertEqual(len(self.sent("t13", "[판정] V-41")), 1)
        self.assertEqual(self.verifications(), 1)

    def similar_names(self):
        """검증이 도는 V+42와 같은 커밋의 V_42를 보낸다"""
        head = self.assigned("V+42", {"j.txt": "j\n"})
        self.assign("V_42", self.work)
        self.close_gate("PASS")
        self.reported("--bg", "[완료] V+42 x")
        self.within_started(0)
        self.give_check(head)
        self.reported("--bg", "[완료] V_42 x")
        return head

    def test_similar_name(self):
        """[H-07] 이름이 겹쳐 보이는 다른 작업도 새로 띄움"""
        self.assert_told("V_42", self.similar_names(), 1)

    def test_similar_names_done(self):
        """[H-07] 두 작업의 [완료]가 각각 한 번"""
        head = self.similar_names()
        self.open_gate()
        self.within_sent("t9", "[완료] V+42 x")
        self.within_sent("t9", "[완료] V_42 x")
        self.background_done()
        self.assert_done_once("V+42 x", head)
        self.assert_done_once("V_42 x", head)

    def test_slow_progress(self):
        """[H-07] 먼저 쥔 요청이 [진행]을 오래 보내도 같은 요청은 띄우지 않고 [완료]는 한 번"""
        self.other_work("V-21", {"l.txt": "l\n"})
        head = self.assigned("V-44", {"l.txt": "l\n"})
        self.hold_hc("[진행] V-44 커밋 %s 검사·독립 검증 중" % head[:12], 3, 0)
        first, mark = self.first_claimed("V-44 첫", head)
        old = time.time() - 300
        os.utime(str(mark), (old, old))
        out = self.reported("--bg", "[완료] V-44 둘째")
        self.assertEqual(first.finish(), 0, first.out + first.err)
        self.assertIn(ALREADY, out)
        self.within_sent("t9", "[완료] V-44")
        self.background_done()
        self.assert_done_once("V-44 첫", head)
        self.assertEqual(self.verifications(), 1)


class HeldCheckTest(SameReportCase):
    """check.hold가 있는 동안 끝나지 않고, check.fail이 있으면 실패하는 검사"""

    def setUp(self):
        super().setUp()
        self.check_hold, self.check_fail = self.tmp / "check.hold", self.tmp / "check.fail"
        self.settings(HERDR_CHECK_CMD='"while [ -e %s ]; do sleep 0.2; done; test ! -e %s"' % (self.check_hold, self.check_fail))
        self.addCleanup(lambda: self.check_hold.exists() and self.check_hold.unlink())

    def verified_only(self):
        """검증은 PASS로 끝나고 검사가 아직 도는 V-43을 다시 보낸 (커밋, 그 보고의 출력)"""
        self.other_work("V-20", {"k.txt": "k\n"})
        head = self.assigned("V-43", {"k.txt": "k\n"})
        self.check_hold.touch()
        self.reported("--bg", "[완료] V-43 x")
        self.within(30, "판정이 남음", lambda: self.verdicts("V-43"))
        self.give(1, lambda: not self.verifying())
        return head, self.asked_state("V-43")

    def asked_state(self, task):
        """검증이 끝나고 검사만 남았을 때 다시 보낸 보고의 출력"""
        out = self.reported("[완료] %s 상태" % task)
        self.by_then("독립 검증 끝" in out, "판정을 남긴 herdr-verify가 끝남")
        return out

    def rechecked(self, task, files, verdict):
        """검사가 실패한 커밋을 다시 보내 두 뒤 실행이 같은 검증을 기다리게 한다"""
        head = self.assigned(task, files)
        self.close_gate(verdict)
        self.check_fail.touch()
        self.reported("--bg", "[완료] %s x" % task)
        self.failed_check(task, head)
        self.check_fail.unlink()
        return head

    def retry_passed(self, task, head):
        """다시 보낸 보고의 검사가 통과하기를 기다린다. 검증은 아직 돈다"""
        self.within_sent("t9", "[진행] %s 커밋 %s %s" % (task, head[:12], RUNNING), 2)
        self.within(10, "다시 돈 검사가 통과함", lambda: "PASS " + head in read(self.handoff / ".worker-13.check"))

    def test_waiting_for_check(self):
        """[H-07] 검증이 끝나고 검사가 남았으면 '검사 기다림'으로 알리고 [완료]는 아직 보내지 않음"""
        _, out = self.verified_only()
        self.assertIn("독립 검증 끝(PASS), 검사 기다림", out)
        self.assertNotIn("결과를 보내는 중", out)
        self.assert_not_sent("[완료] V-43")

    def test_check_finished(self):
        """[H-07] 검사가 끝나면 [완료]가 한 번"""
        head, _ = self.verified_only()
        self.check_hold.unlink()
        self.within_sent("t9", "[완료] V-43 x")
        self.background_done()
        self.assert_done_once("V-43 x", head)

    def test_first_verdict_failed(self):
        """[H-07] 첫 [판정] 전송이 실패해도 작성 세션은 판정을 한 번 받음"""
        head = self.rechecked("V-45", {"m45.txt": "m45\n"}, "ISSUES")
        self.reported("--bg", "[완료] V-45 재시도")
        self.retry_passed("V-45", head)
        self.hold_hc("[판정] V-45 ISSUES", 0, 1)
        self.open_gate()
        self.within_sent("t9", "V-45 커밋 %s 독립 검증 ISSUES" % head[:12])
        self.told_in(4, "[판정] V-45 ISSUES")
        self.background_done()
        self.assertEqual(self.all_sent("FAILED send t13 [판정] V-45"), 1)
        self.assertEqual(len(self.sent("t13", "[판정] V-45 ISSUES")), 1)

    def test_no_verdict_of_each_commit(self):
        """[H-07] 다른 SHA의 판정 없음 알림은 각각 감"""
        first = self.assigned("H7-46", {"n.txt": "n\n"})
        self.answer("SILENT")
        self.check_fail.touch()
        self.reported("--bg", "[완료] H7-46 x")
        self.within_sent("t13", "[판정] H7-46")
        self.ended_in(1)
        second = self.commit(self.work, {"n.txt": "n\nn2\n"})
        self.reported("--bg", "[완료] H7-46 y")
        self.within_sent("t13", "[판정] H7-46", 2)
        self.background_done()
        told = self.sent("t13", "[판정] H7-46 NONE")
        self.assertEqual(len(told), 2)
        for text, head in zip(told, (first, second)):
            self.assertRegex(text, r"출력: \S*-%s\.verify\.out" % head[:12])

    def test_checked_again(self):
        """[H-07] 실패 뒤 같은 SHA를 다시 검사하는 중이면 '검사 끝나지 않음 · … 검사 기다림'"""
        self.rechecked("V-47", {"o.txt": "o\n"}, "PASS")
        self.check_hold.touch()
        self.reported("--bg", "[완료] V-47 재시도")
        told = lambda text: any(text in read(out) for out in self.handoff.glob(".worker-13.bg-V-47-*.verify.out"))
        self.give(1, lambda: told("끝나기를 기다린다"))  # 다시 보낸 쪽의 검증이 앞 검증의 잠금을 기다리는 사이에 연다
        self.open_gate()
        self.within_sent("t13", "[판정] V-47 PASS")
        self.within(20, "다시 보낸 쪽이 앞 판정을 봄", lambda: told("이미 판정을 받았다"))
        self.give(2, lambda: not self.verifying())
        self.assertIn("검사 끝나지 않음 · 독립 검증 끝(PASS), 검사 기다림", self.asked_state("V-47"))
        self.assert_not_sent("[완료] V-47")

    def test_already_sent(self):
        """[H-07] 쥔 쪽이 보내고 끝난 뒤에는 같은 판정을 다시 보내지 않음"""
        ended = subprocess.Popen(["true"])
        ended.wait()
        key = hashlib.sha1(b"V-48 abc ISSUES x r").hexdigest()[:12]
        self.write("told/.worker-13.sent-%s.out" % key, "%d\nsent\n" % ended.pid)
        run = self.spawn(sys.executable, "-c", TELL_ONCE, self.project / ".agents/bin/herdr-report", self.tmp / "told")
        self.assertEqual((run.finish(), run.out), (0, "True 1\n"), run.err)
        self.assert_not_sent("[판정] V-48")

    def test_two_real_runs(self):
        """[H-07] 실제 두 게이트: 쥔 쪽이 [판정]을 보내고 끝난 뒤 기다리던 쪽은 다시 보내지 않음(검증 1회·원장 1행·작성 세션 [판정] 1번)"""
        # 판정 표를 처음 읽는 프로세스 하나를, 쥔 쪽이 보내고 끝날 때까지 붙잡았다가 sent가 없는 것으로 돌려보낸다
        late = self.tmp / "late"
        fake("sitecustomize-late-sent.py", late / "py/sitecustomize.py", DIR=late)
        self.env["PYTHONPATH"] = str(late / "py")
        head = self.rechecked("V-48b", {"p.txt": "p\n"}, "ISSUES")
        self.reported("--bg", "[완료] V-48b 재시도")
        self.retry_passed("V-48b", head)
        self.hold_hc("[판정] V-48b ISSUES", 1, 0)
        self.open_gate()
        self.within(40, "기다리던 쪽을 붙잡았다 놓음", (late / "held").exists)
        self.told_in(3, "[판정] V-48b ISSUES")
        self.background_done()
        self.assertEqual(len(self.sent("t13", "[판정] V-48b ISSUES")), 1)
        self.assertEqual((self.verifications(), len(self.verdicts("V-48b"))), (1, 1))


if __name__ == "__main__":
    unittest.main()
