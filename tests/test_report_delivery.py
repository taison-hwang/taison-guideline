"""설치된 herdr-report·herdr-tell이 보고를 누구에게 어떤 꼬리표로 보내고, 받을 세션이 없을 때 무엇을 남기는지 확인한다.

실행: python3 -B tests/test_report_delivery.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import re
import time
import unittest

import installed_project as installed
from installed_project import fake_hc, read

setUpModule = installed.setUpModule


class DeliveryCase(installed.CheckCase):
    """보고 보내기. 부르는 자리는 커밋이 하나 있고 바뀐 것이 없는 메인 체크아웃이다"""

    def delivered(self, *args, **options):
        """성공해야 하는 보고의 (표준 출력, 표준 오류)"""
        code, out, err = self.report(*args, **options)
        self.assertEqual(code, 0, err)
        return out, err

    def assert_time(self, form, text, since):
        """보낸 시각이 since와 지금 사이다"""
        self.assertIn(text, {time.strftime(form, time.localtime(at)) for at in range(int(since), int(time.time()) + 1)})

    def assert_just_now(self, name):
        """그 파일에 지금의 시각(초)이 적혔다"""
        text = read(self.handoff / name)
        self.assertRegex(text, r"\A\d+\n\Z")
        self.assertLessEqual(abs(time.time() - int(text)), installed.WAIT_SECONDS)


class WorkerReportTest(DeliveryCase):
    """워커의 보고"""

    def test_nothing_to_report(self):
        """커밋 없는 메인 [완료]는 거부"""
        code, _, err = self.report("[완료] A-01 요약")
        self.assertEqual(code, 2)
        self.assertIn("메인 체크아웃의 커밋 없는 [완료]", err)
        self.assert_not_sent("A-01")

    def test_context_size(self):
        """보고에 맥락 크기 자동 첨부"""
        self.handoff.mkdir(parents=True)
        (self.handoff / ".worker-1.ctx").write_text("123456\n")
        self.delivered("[진행] x")
        (message,) = self.sent("t9")
        self.assertRegex(message, r"^\[진행\] x \(worker-1 .*· ctx 123k · compact 0 · ")

    def test_sent_time(self):
        """보고에 보낸 시각을 붙임"""
        began = time.time()
        self.delivered("[진행] 시각 확인")
        (message,) = self.sent("t9")
        stamp = re.search(r" · compact 0 · (\d\d-\d\d \d\d:\d\d)\)$", message)
        self.assertTrue(stamp, message)
        self.assert_time("%m-%d %H:%M", stamp.group(1), began)

    def test_nobody(self):
        """워커는 Orchestrator·Commander가 모두 없으면 실패"""
        fake_hc(self.tmp / "stub", self.hc_log, "hc-nobody")
        code, out, err = self.report("[진행] x")
        self.assertEqual((code, out), (1, ""), err)
        self.assertIn("보고 대상(orchestrator)을 찾지 못했다", err)
        self.assert_not_sent("[진행]")
        self.assertFalse((self.handoff / ".worker-1.reported").exists())

    def test_tell(self):
        """herdr-tell은 Orchestrator에 보낸 시각을 붙여 보냄"""
        fake_hc(self.tmp / "stub", self.hc_log, "hc-commander")
        del self.env["HERDR_ROLE"]  # 실행기 밖에서 연 Commander
        began = time.time()
        code, _, err = self.call("bin/herdr-tell", "결정 A로 간다")
        self.assertEqual(code, 0, err)
        (message,) = self.sent("t9")
        stamp = re.search(r"^결정 A로 간다 \(commander (\d{4}-\d\d-\d\d \d\d:\d\d) 보냄\)$", message)
        self.assertTrue(stamp, message)
        self.assert_time("%Y-%m-%d %H:%M", stamp.group(1), began)
        self.assertEqual(self.sent("t7"), [])


class OrchestratorReportTest(DeliveryCase):
    """Orchestrator의 보고. 따로 적지 않으면 Commander가 없다"""
    ROLE = "orchestrator"

    def test_no_commander(self):
        """Commander가 없으면 pending-decisions.md에 남기고 사용자에게 알림"""
        out, err = self.delivered("[차단] D-01 결정 필요")
        self.assertRegex(read(self.handoff / "pending-decisions.md"),
                         r"\A- \d{4}-\d\d-\d\d \d\d:\d\d \[차단\] D-01 결정 필요 \(orchestrator [^\n]*\)\n\Z")
        (notice,) = read(self.handoff / "notify.log").splitlines()
        self.assertIn("[demo] Commander 없음: [차단]\t[차단] D-01 결정 필요", notice)
        self.assertIn("pending-decisions.md", out)
        self.assertIn("pending-decisions.md", err)

    def test_counts_as_a_report(self):
        """Commander 없음 기록도 보고로 셈(턴 종료 hook)"""
        self.delivered("[차단] D-01 결정 필요")
        self.assert_just_now(".orchestrator.reported")

    def test_clear_request(self):
        """Orchestrator의 [CLEAR 요청]은 감시자가 볼 표시를 남김"""
        self.delivered("[차단] D-01 결정 필요")
        self.assertFalse((self.handoff / ".orchestrator.clear-request").exists())
        self.delivered("[CLEAR 요청] 소프트 신호")
        self.assert_just_now(".orchestrator.clear-request")

    def test_notified_tags(self):
        """옛 알림 설정에도 [승인요청]은 알리고 실제 [차단]과 구분"""
        fake_hc(self.tmp / "stub", self.hc_log, "hc-commander")
        self.settings(HERDR_NOTIFY_TAGS='"차단 완료"')
        messages = ["[승인요청] D-02 배포 승인 필요", "[진행] D-03 x", "[차단] D-04 검사 실행 불가"]
        for message in messages:
            self.delivered(message)
            self.assert_sent("t7", message)
        notices = [line.split("\t")[2:] for line in read(self.handoff / "notify.log").splitlines()]
        self.assertEqual(notices, [["[demo] [승인요청]", messages[0]], ["[demo] [차단]", messages[2]]])


if __name__ == "__main__":
    unittest.main()
