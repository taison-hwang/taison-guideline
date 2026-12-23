"""설치된 worker-turn hook이 [배정] 원문을 남기고, 보고 없이 끝나는 워커의 턴만 막는지 확인한다.

실행: python3 -B tests/test_turn_report.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다).
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import time
import unittest

import installed_project as installed
from installed_project import next_second, read

setUpModule = installed.setUpModule


class TurnCase(installed.CheckCase):
    """보고 누락 방지. 작업 하나를 배정받고 보완까지 받은 워커의, 턴 기록이 없는 상태에서 시작한다"""

    def setUp(self):
        super().setUp()
        for text in "원래 수용 기준", "보완 기준":
            self.assertIsNone(self.turn("start", "[배정] P4-01 " + text))
        (self.handoff / ".worker-1.turn-start").unlink()

    def stop_again(self):
        """한 번 막힌 뒤의 턴 종료"""
        self.assertEqual(self.hook("worker-turn.sh", {"stop_hook_active": True}, "stop"), (0, "", ""))

    def assert_blocked(self):
        said = self.turn("stop")
        self.assertIsNotNone(said, "턴 종료를 막지 않았다")
        self.assertEqual(said["decision"], "block")
        self.assertIn("보고 없이 턴을 끝낼 수 없다", said["reason"])

    def assert_allowed(self):
        self.assertIsNone(self.turn("stop"))


class TurnTest(TurnCase):
    """턴의 시작과 끝"""

    def unreported(self):
        """막힌 뒤에도 보고하지 않아 미보고를 대신 전한 턴"""
        self.turn("start")
        self.assert_blocked()
        self.stop_again()

    def test_supplement(self):
        """보완 배정은 검증 원문을 보존"""
        self.assertRegex(read(self.handoff / "assign/worker-1/P4-01.txt"),
                         r"\A\[배정\] P4-01 원래 수용 기준\n\n\n--- 보완 배정 \(\d{4}-\d\d-\d\dT[^)\n]*\) ---\n\[배정\] P4-01 보완 기준\n\Z")

    def test_no_turn_record(self):
        """턴 기록 없으면 막지 않음"""
        self.assert_allowed()

    def test_no_report(self):
        """보고 없으면 턴 종료를 막음"""
        self.turn("start")
        self.assert_blocked()

    def test_unreported_turn(self):
        """한 번 막힌 뒤에는 Orchestrator에 미보고 전달"""
        self.unreported()
        (message,) = self.sent("t9")
        self.assertRegex(message, r"^\[미보고\] worker-1 .*: 보고 없이 턴을 끝냈다")

    def test_after_unreported(self):
        """미보고 전달 뒤에는 더 막지 않음"""
        self.unreported()
        self.assert_allowed()

    def test_next_turn(self):
        """다음 턴에는 다시 막음"""
        self.unreported()
        next_second()
        self.turn("start")
        self.assert_blocked()

    def test_reported(self):
        """보고하면 막지 않음"""
        self.unreported()
        next_second()
        self.turn("start")
        (self.handoff / ".worker-1.ctx").write_text("123456\n")  # 맥락 크기를 붙이는 보고도 이 턴의 보고다
        code, _, err = self.report("[진행] x")
        self.assertEqual(code, 0, err)
        self.assert_allowed()

    def test_other_roles(self):
        """Orchestrator·Commander는 막지 않음"""
        for role in "orchestrator", "commander":
            self.assertIsNone(self.turn("start", HERDR_ROLE=role))
            self.assertIsNone(self.turn("stop", HERDR_ROLE=role), role)


class LateNoticeTest(TurnCase):
    """[병합완료] 뒤 늦게 온 하네스 알림(root-kms-ingest R-05 2026-12-06: 병합 뒤 온 알림마다 새 내용 없는 [진행]을 되풀이).
    앞 턴은 미보고를 대신 전하고 끝났고, 그 뒤 M5-01을 병합했다고 보고했다"""
    VERDICT = "[판정] M5-01 PASS abc1234 /x.md"

    def setUp(self):
        super().setUp()
        self.turn("start")
        self.stop_again()
        (self.handoff / "reports.tsv").write_text(
            "epoch\ttime\trole\tsession_id\ttag\ttask\tsha\tresult\tmessage\n"
            "%d\tx\tworker-1\ts\t병합완료\tM5-01\tabc1234\t\t[병합완료] M5-01 abc1234\n" % time.time(), encoding="utf-8")

    def given(self, prompt):
        """앞 턴과 다른 초에 그 글을 받아 턴을 시작한다"""
        next_second()
        self.assertIsNone(self.turn("start", prompt))

    def after_notice(self, *prompts):
        """보고를 요구하지 않는 알림 턴이 한 번 지나간 뒤 그 글들을 차례로 받는다"""
        self.given(self.VERDICT)
        self.assert_allowed()
        for prompt in prompts:
            self.given(prompt)

    def test_verdict(self):
        """[병합완료] 뒤 그 작업의 [판정] 알림 턴은 보고를 요구하지 않음"""
        self.given(self.VERDICT + " — herdr-report로 보낸다")
        self.assert_allowed()

    def test_check(self):
        """[병합완료] 뒤 그 작업의 [검사 …] 알림 턴도 보고를 요구하지 않음"""
        self.after_notice('<hc from="t5">[검사 FAIL] M5-01 커밋 abc1234 — [완료]를 보내지 않았다')
        self.assert_allowed()

    def test_other_task(self):
        """병합하지 않은 작업의 하네스 알림 턴은 그대로 막음"""
        self.after_notice("[판정] M5-02 PASS abc1234 /x.md")
        self.assert_blocked()

    def test_not_a_notice(self):
        """[병합완료] 뒤라도 하네스 알림이 아닌 턴은 그대로 막음"""
        self.after_notice("M5-01 병합 뒤 로그를 한 번 더 본다")
        self.assert_blocked()

    def test_with_assignment(self):
        """늦은 알림에 [배정]이 함께 붙어 온 턴은 그대로 막음"""
        self.after_notice(self.VERDICT + '\n<hc from="t1">[배정] A-02 — 새 작업\n수용 기준: 된다</hc>')
        self.assert_blocked()

    def test_two_messages(self):
        """메시지가 둘 이상(<hc 태그 둘) 붙어 온 턴은 그대로 막음"""
        self.after_notice('<hc from="t5">%s</hc><hc from="t1">M5-01 로그를 다시 봐 달라</hc>' % self.VERDICT)
        self.assert_blocked()

    def test_assigned_again(self):
        """[병합완료] 뒤 같은 작업을 다시 [배정]받았으면 그 작업의 알림 턴은 그대로 막음"""
        self.after_notice("[배정] M5-01 — 병합 뒤 다시 손본다", self.VERDICT)
        self.assert_blocked()


if __name__ == "__main__":
    unittest.main()
