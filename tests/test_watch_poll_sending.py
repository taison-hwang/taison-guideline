"""설치된 herdr-watch --once가 상태 주기 조회가 켜진 동안 쉬는 Commander에 [상태 조회]를 보내는 때와 그 내용을 확인한다.

실행: python3 -B tests/test_watch_poll_sending.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 장부와 설정을 쓰므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule


class SendingTest(installed.PolledCase):
    def test_just_typed(self):
        """상태 조회: 사용자 입력 뒤 무입력 시간이 안 찼으면 보내지 않음"""
        self.assert_ran(self.after("just typed"))
        self.assertEqual(self.sent("just typed"), [])

    def test_idle(self):
        """상태 조회: 무입력 시간이 차면 Commander에 [상태 조회]를 보냄(Orchestrator 아님)"""
        self.assert_ran(self.after("idle"))
        told, = self.sent("idle")
        self.assertRegex(told, r"^t7\t\[상태 조회\] 사용자 입력 없이 11분")
        for text in "첫 조회", "Orchestrator를 깨워 상태를 묻지 않는다", "poll done":
            self.assertIn(text, told)

    def test_unchanged(self):
        """상태 조회: 지난 조회 뒤 변동이 없으면 보내지 않음(빈 변화 목록에서 bash 3.2 셸 오류 없음)"""
        moment = self.after("unchanged")
        self.assert_ran(moment)
        self.assertEqual(len(self.sent("unchanged")), 1)
        self.assertIn("변동 없음 — 보내지 않음", moment.files["watch.log"])

    def test_changed(self):
        """상태 조회: 바뀐 것(보고, 세션 상태)을 적어 보냄"""
        self.assert_ran(self.after("changed"))
        sent = self.sent("changed")
        self.assertEqual(len(sent), 2)
        self.assertIn("worker-1 [완료] A-1", sent[-1])
        self.assertIn("worker-1(t9) working→done", sent[-1])

    def test_commander_busy(self):
        """상태 조회: Commander가 일하는 중이면 보내지 않고 쌓지 않음(기록도 한 번)"""
        moment = self.after("commander busy")
        self.assert_ran(moment, "", "")
        self.assertEqual(len(self.sent("commander busy")), 2)
        self.assertEqual(sum("일하는 중이라 미룸" in line for line in moment.files["watch.log"].split("\n")), 1)

    def test_commander_rests(self):
        """상태 조회: 쉬면 미룬 변화를 보냄"""
        self.assert_ran(self.after("commander rests"))
        sent = self.sent("commander rests")
        self.assertEqual(len(sent), 3)
        self.assertIn("orchestrator [차단] B-1", sent[-1])

    def test_typed_again(self):
        """상태 조회: 새 사용자 입력은 간격을 처음부터 잼"""
        self.assert_ran(self.after("typed again"))
        self.assertEqual(len(self.sent("typed again")), 3)

    def test_stalled(self):
        """상태 조회: 오래 변동이 없으면 HERDR_POLL_STALL 뒤 한 번 알림"""
        self.assert_ran(self.after("stalled"), "", "")
        sent = self.sent("stalled")
        self.assertEqual(len(sent), 5)
        self.assertIn("33분째 변동 없음", sent[-1])


if __name__ == "__main__":
    unittest.main()
