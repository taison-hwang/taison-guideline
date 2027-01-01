"""설치된 herdr-watch --once가 Commander에 닿지 않은 승인 대기를 알리고 처리되지 않은 [CLEAR 요청]을 대신 정리하는 때를 확인한다.

실행: python3 -B tests/test_watch_waiting.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 장부와 설정을 쓰므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import subprocess
import unittest

import installed_project as installed

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule


class ApprovalTest(installed.WatchedCase):
    def test_told(self):
        """Commander가 없으면 승인 대기를 [승인요청]으로 알림"""
        moment = self.after("approval")
        self.assert_ran(moment)
        self.assertIn("[승인요청] 1건 대기(Commander 없음)", moment.files["notify.log"])

    def test_told_again(self):
        """다시 알리기는 HERDR_WATCH_RENOTIFY 간격"""
        before, moment = self.after("approval"), self.after("approval again")
        self.assert_ran(moment)
        told = [sum("승인요청" in line for line in at.files["notify.log"].split("\n")) for at in (before, moment)]
        self.assertGreater(told[0], 0)
        self.assertEqual(told[1], told[0])
        # 요청이 늘면 다시 알린다. 초 단위로 견주므로 같은 초에 늘면 알림 수만으로는 드러나지 않는다
        self.assertEqual(moment.files["pending-decisions.md"], before.files["pending-decisions.md"])

    def test_commander_starts(self):
        """Commander가 시작하면 전하지 못한 보고를 먼저 전하게 함"""
        (code, out, err), = self.after("commander starts").runs
        self.assertEqual((code, err), (0, ""), out)
        # Claude Code처럼 JSON으로 읽되, 받아들이는 글이 옛 검사와 같게 jq로 읽는다
        read = subprocess.run(["jq", "-r", ".hookSpecificOutput.additionalContext"], input=out, stdout=subprocess.PIPE, encoding="utf-8", check=True)
        self.assertIn("전하지 못한 보고", read.stdout)
        self.assertIn("pending-decisions.md", read.stdout)


class ClearRequestTest(installed.WatchedCase):
    def test_timed_out(self):
        """처리되지 않은 [CLEAR 요청]은 감시자가 쉬는 Orchestrator를 대신 정리"""
        moment = self.after("clear request")
        self.assert_ran(moment)
        self.assertIn("keys t61 / c l e a r enter", moment.hc.split("\n"))
        self.assertIn("send t61 재개", moment.hc.split("\n"))
        self.assertNotIn(".orchestrator.clear-request", moment.files)

    def test_already_cleared(self):
        """이미 정리된 [CLEAR 요청]으로 Orchestrator를 두 번 정리하지 않고 표시를 지움"""
        moment = self.after("already cleared")
        self.assert_ran(moment)
        self.assertNotRegex(moment.hc, "(?m)^(keys|send)")
        self.assertNotIn(".orchestrator.clear-request", moment.files)
        self.assertIn("이미 정리돼 지움", moment.files["watch.log"])

    def test_commander_in_time(self):
        """Commander가 있고 시한 전이면 감시자는 정리하지 않음"""
        moment = self.after("commander in time")
        self.assert_ran(moment)
        self.assertRegex(moment.hc, "(?m)^ls .*role=commander")
        self.assertNotRegex(moment.hc, "(?m)^keys")
        self.assertIn(".orchestrator.clear-request", moment.files)


if __name__ == "__main__":
    unittest.main()
