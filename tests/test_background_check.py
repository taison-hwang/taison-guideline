"""설치된 herdr-report --bg가 보고한 커밋을 뒤에서 검사해 결과대로 알리는지, 그 자동 보고가 턴의 보고로 세지지 않는지 확인한다.

실행: python3 -B tests/test_background_check.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import re
import subprocess
import sys
import time
import unittest

import installed_project as installed
from installed_project import ROOT, read, wait_until

setUpModule = installed.setUpModule

# 잠금을 쥐고 held를 만든 뒤, release가 생기거나 부모가 끝날 때까지 쥔다: <core/bin> <잠금 경로> <held> <release>
HOLD_LOCK = """
import os, sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
import herdr_lib as h
_, _, path, held, release = sys.argv
parent = os.getppid()
h.lock(path)
open(held, "w").close()
while not os.path.exists(release) and os.getppid() == parent:
    time.sleep(0.05)
h.unlock(path)
"""


class BackgroundCheckTest(installed.CheckCase):
    """뒤에서 도는 검사와 쌓기. 검사는 fail.flag가 있는 커밋에서 실패한다"""
    ROLE, TERMINAL = "worker-9", "t77"

    def setUp(self):
        super().setUp()
        self.env.update(HERDR_HEAVY_DIR=str(self.tmp / "heavy"), HERDR_HEAVY_POLL="0.1")
        self.settings(HERDR_CHECK_CMD='"sleep 1; test ! -e fail.flag"')
        self.work = self.worktree("stack")
        self.release = self.tmp / "release"

    def background_report(self, message):
        """성공해야 하는 herdr-report --bg의 표준 출력"""
        code, out, err = self.report("--bg", message, cwd=self.work)
        self.assertEqual(code, 0, err)
        return out

    def wait_sent(self, text):
        wait_until("t9에 보냄: " + text, lambda: self.sent("t9", text))

    def first_pass(self):
        """검사용 worktree와 지난 검사 기록이 있는 상태로 만든다"""
        self.commit(self.work, {"s0.txt": "s0\n"})
        self.background_report("[완료] S-00 x")
        self.wait_sent("S-00 x · 검사 PASS")
        self.background_done()

    def hold_check_folder(self):
        """뒤 검사가 쓰는 검사 폴더의 잠금을 다른 프로세스가 쥐어, release를 만들 때까지 검사가 시작하지 못하게 한다"""
        held, folder = self.tmp / "held", self.tmp / "cache/herdr/check/demo/worker-9"
        folder.parent.mkdir(parents=True, exist_ok=True)
        holder = subprocess.Popen([sys.executable, "-c", HOLD_LOCK, str(ROOT / "core/bin"), str(folder), str(held), str(self.release)])
        self.addCleanup(holder.wait)
        self.addCleanup(self.release.touch)
        wait_until("검사 폴더의 잠금을 쥠", held.exists)

    def report_and_stack(self):
        """S-01을 보고하고, 그 검사가 시작하기 전에 검사가 실패할 커밋을 위에 쌓는다. (보고한 SHA, 보고 명령의 출력)을 낸다"""
        self.first_pass()
        head = self.commit(self.work, {"s1.txt": "s1\n"})
        self.hold_check_folder()
        out = self.background_report("[완료] S-01 x")
        self.assertEqual(self.sent("t9", "[완료] S-01"), [])
        self.commit(self.work, {"fail.flag": ""})
        return head, out

    def test_progress(self):
        """--bg는 곧바로 [진행]과 예상 시간을 보냄"""
        head, out = self.report_and_stack()
        (progress,) = self.sent("t9", "S-01")
        self.assertRegex(progress, r"^\[진행\] S-01 커밋 %s 검사 중\(뒤에서\) 예상 최대 .*대기열" % head[:12])
        self.assertIn("뒤에서 돌린다", out)

    def test_stacked_commit(self):
        """위에 쌓아도 뒤 검사는 보고한 SHA를 검사해 [완료]를 보냄"""
        head, _ = self.report_and_stack()
        self.release.touch()
        self.wait_sent("S-01 x · 검사 PASS")
        self.background_done()
        self.assert_sent("t9", "[완료] S-01 x · 검사 PASS " + head)

    def fail(self):
        """검사가 실패하는 커밋을 보고하고 뒤 실행이 끝나기를 기다려 그 SHA를 낸다"""
        head = self.commit(self.work, {"fail.flag": ""})
        self.background_report("[완료] S-02 x")
        self.wait_sent("S-02 커밋 %s 검사 FAIL" % head[:12])
        self.background_done()
        return head

    def test_failure(self):
        """뒤 검사가 실패하면 이 세션에 알리고 [완료]는 보내지 않음"""
        head = self.fail()
        self.assertEqual(len(self.sent("t77", "[검사 FAIL] S-02 커밋 " + head[:12])), 1)
        self.assertEqual(len(self.sent("t9", "[진행] S-02 커밋 %s 검사 FAIL" % head[:12])), 1)
        self.assertEqual(self.sent("t9", "[완료] S-02"), [])

    def test_failure_log(self):
        """실패 로그는 SHA별로 남김"""
        self.assertTrue((self.handoff / (".worker-9.check-%s.log" % self.fail()[:12])).exists())

    def test_only_for_done(self):
        """--bg는 [완료]에만"""
        code, _, err = self.report("--bg", "[진행] S-03 x", cwd=self.work)
        self.assertEqual(code, 2)
        self.assertIn("--bg는 워커의 [완료]에만 쓴다", err)
        self.assertEqual(self.sent("t9"), [])

    def test_passed_commit(self):
        """이미 통과한 SHA면 --bg도 바로 [완료]"""
        head = self.commit(self.work, {"s3.txt": "s3\n"})
        self.assertEqual(self.check(cwd=self.work)[0], 0)
        self.background_report("[완료] S-03 x")
        self.assert_sent("t9", "[완료] S-03 x · 검사 PASS " + head)
        self.assertEqual(self.sent("t9", "[진행] S-03"), [])

    def test_automatic_report_is_not_of_the_turn(self):
        """뒤 검사의 자동 보고는 그사이 시작한 턴의 보고로 세지 않음"""
        self.first_pass()
        self.commit(self.work, {"s4.txt": "s4\n"})
        self.hold_check_folder()
        self.background_report("[완료] S-04 x")
        reported = int(read(self.handoff / ".worker-9.reported"))
        wait_until("보고한 초가 지남", lambda: time.time() >= reported + 1)
        self.assertIsNone(self.turn("start"))
        self.release.touch()
        self.wait_sent("S-04 x · 검사 PASS")
        self.background_done()
        self.assertEqual(self.turn("stop")["decision"], "block")

    def test_turn_end_guide(self):
        """턴 종료 hook은 승인 대기와 실제 차단을 구분해 안내"""
        self.turn("start")
        self.assertTrue(re.search("병합완료.*답변.*승인요청.*차단", self.turn("stop")["reason"]))


if __name__ == "__main__":
    unittest.main()
