"""설치된 herdr-report가 Orchestrator가 둘일 때 누구에게 보내는지 확인한다.

실행: python3 -B tests/test_report_target.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다).
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed
from installed_project import fake_hc

setUpModule = installed.setUpModule


class ReportTargetTest(installed.CheckCase):
    """보고 대상이 둘일 때. 가짜 hc는 Orchestrator로 t8과 그 뒤에 뜬 t9를 답한다"""
    ROLE = "worker-6"

    def test_latest_orchestrator(self):
        """Orchestrator가 둘이면(교체 중) 가장 최근 세션에 보고"""
        fake_hc(self.tmp / "stub", self.hc_log, "hc-two-orchestrators")
        code, _, err = self.report("[진행] Z-01 x")
        self.assertEqual(code, 0, err)
        self.assert_sent("t9", "[진행] Z-01 x")
        self.assertEqual(self.sent("t8"), [])


if __name__ == "__main__":
    unittest.main()
