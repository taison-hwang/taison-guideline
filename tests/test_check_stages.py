"""설치된 herdr-check의 가벼운 단계와 무거운 단계, 같은 커밋의 검사가 겹칠 때를 확인한다.

실행: python3 -B tests/test_check_stages.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import re
import time
import unittest

import installed_project as installed
from installed_project import read, until_exists, wait_until

setUpModule = installed.setUpModule


class StageCase(installed.CheckCase):
    """가벼운 검사와 무거운 검사. 검사 명령은 돈 단계를 count.log에 남긴다"""

    def setUp(self):
        super().setUp()
        self.env.update(HERDR_HEAVY_DIR=str(self.tmp / "heavy"), HERDR_HEAVY_POLL="0.1")
        self.head = self.commit(self.repo, {".gitignore": "count.log\n", "a.txt": "a\n"})
        self.gate = self.tmp / "gate"

    def ran(self):
        count = self.repo / "count.log"
        return read(count).split() if count.exists() else []


class StagesTest(StageCase):
    """두 단계"""
    ROLE = "worker-8"

    def test_order(self):
        """가벼운 단계 다음 무거운 단계"""
        self.settings(HERDR_CHECK_CMD='"echo light >>count.log"', HERDR_CHECK_HEAVY_CMD='"echo heavy >>count.log"')
        code, _, err = self.check()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.ran(), ["light", "heavy"])

    def test_queue_time_is_recorded(self):
        """검사 기록에 대기열 시간"""
        self.settings(HERDR_CHECK_CMD='"echo light >>count.log"', HERDR_CHECK_HEAVY_CMD='"echo heavy >>count.log"')
        self.check()
        _, row = self.ledger("checks")
        self.assertEqual((len(row), row[5]), (8, "PASS"))
        self.assertRegex(row[7], "^[0-9]+$")

    def test_light_failure(self):
        """가벼운 단계가 실패하면 무거운 단계는 돌지 않음"""
        self.settings(HERDR_CHECK_CMD='"echo light >>count.log; false"', HERDR_CHECK_HEAVY_CMD='"echo heavy >>count.log"')
        code, _, err = self.check()
        self.assertEqual(code, 1, err)
        self.assertEqual(self.ran(), ["light"])

    def test_waiting_is_not_counted(self):
        """무거운 단계만 있어도 검사, 대기열 대기는 시간 제한·실행 시간에 넣지 않음"""
        limit = 4
        self.settings(HERDR_CHECK_HEAVY_CMD='"sleep 0.3"', HERDR_CHECK_TIMEOUT=str(limit))
        self.assertEqual(self.check_state(), "NONE")
        holder = self.start("bin/herdr-queue", "run", "--role", "other", "--", "bash", "-c", until_exists(self.gate))
        self.wait_for_row("- +실행 +demo/other")
        check = self.start("bin/herdr-check")
        self.wait_for_row("1 +대기 +demo/worker-8")
        time.sleep(limit + 1)  # 시간 제한보다 오래 기다리게 한다
        self.gate.touch()
        self.assertEqual((check.finish(), holder.finish()), (0, 0), check.err)
        _, row = self.ledger("checks")
        self.assertEqual(row[5], "PASS")
        self.assertGreaterEqual(int(row[7]), limit)
        self.assertLess(int(row[6]), limit)

    def wait_for_row(self, row):
        wait_until("대기열 표에 %s" % row, lambda: re.search("(?m)^%s\\b" % row, self.call("bin/herdr-queue")[1]))


class SameCommitTest(StageCase):
    """같은 역할·같은 SHA의 전체 검사가 이미 돌면 새로 넣지 않고 그 결과를 함께 쓴다"""
    ROLE = "worker-14"

    def check_twice(self, result):
        """무거운 단계가 도는 동안 같은 커밋을 한 번 더 검사한다"""
        self.settings(HERDR_CHECK_HEAVY_CMD='"echo run >>count.log; %s; %s"' % (until_exists(self.gate).replace("$", "\\$"), result))
        first = self.start("bin/herdr-check")
        wait_until("첫 검사가 돎", self.ran)
        second = self.start("bin/herdr-check")
        wait_until("둘째 검사가 첫 검사를 기다림", lambda: re.search("같은 SHA.*이미 돌고 있다", second.err))
        self.gate.touch()
        return first.finish(), second.finish(), second.err

    def test_shares_pass(self):
        """같은 SHA 검사가 돌고 있으면 두 번째는 새로 돌지 않고 그 결과(PASS)를 씀"""
        first, second, said = self.check_twice("true")
        self.assertEqual((first, second), (0, 0), said)
        self.assertIn("앞서 돈 같은 SHA의 검사 결과를 씀", said)
        self.assertEqual(self.ran(), ["run"])
        self.assertEqual([row[2:6:3] for row in self.ledger("checks")[1:]], [["worker-14", "PASS"]])

    def test_shares_failure(self):
        """앞 검사가 FAIL이면 기다린 검사도 그 FAIL을 쓰고 다시 돌지 않음"""
        first, second, said = self.check_twice("false")
        self.assertEqual((first, second), (1, 1), said)
        self.assertEqual(self.ran(), ["run"])

    def test_passed_commit(self):
        """이미 PASS 기록이 있는 SHA는 다시 돌지 않음"""
        self.settings(HERDR_CHECK_HEAVY_CMD='"echo run >>count.log"')
        self.assertEqual(self.check()[0], 0)
        code, _, err = self.check()
        self.assertEqual(code, 0, err)
        self.assertIn("이미 통과했다", err)
        self.assertEqual(self.ran(), ["run"])


if __name__ == "__main__":
    unittest.main()
