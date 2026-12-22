"""설치된 herdr-flow가 배정·보고·검사·판정 장부로 내는 작업별 흐름과 역할별 요약을 확인한다.

실행: python3 -B tests/test_flow_report.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 시험마다 가짜 HOME에 장부를 새로 만든다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import re
import subprocess
import unittest

import installed_project as installed
from installed_project import isolated_env

setUpModule = installed.setUpModule
RECEIVED = "epoch time role session_id tag task"
REPORTS = "epoch time role session_id tag task sha result"
CHECKS = "epoch time role session_id sha result seconds queue_s"
VERDICTS = "epoch time role task base sha patch result record tool model effort seconds"
# 빈 칸은 '-'로 적는다
RECEIVED_ROWS = """
400 x worker-1 s 배정 B-01
2000 x worker-1 s 병합 B-01
3100 x worker-3 s 배정 D-01
3300 x worker-3 s 병합 D-01
4000 x worker-4 s 배정 E-01
4200 x worker-4 s 병합 E-01
"""
REPORT_ROWS = """
900 x verifier-1 s 완료 B-01 - -
1000 x worker-1 s 완료 B-01 sha1 -
1300 x verifier-1 s 판정 B-01 sha1 ISSUES
1500 x worker-1 s 완료 B-01 sha2 -
1700 x verifier-1 s 판정 B-01 sha2 PASS
2600 x worker-1 s 완료 B-01 sha3 -
3000 x worker-2 s 완료 C-01 sha9 -
3200 x worker-3 s 완료 D-01 - -
4100 x worker-4 s 완료 E-01 - -
4500 x worker-4 s 병합완료 E-01 shaE -
4600 x worker-4 s 완료 E-01 - -
"""
# 대기열 칸이 생기기 전의 줄은 끝 칸이 없다
CHECK_ROWS = """
700 x worker-1 s sha1 PASS 300 600
1400 x worker-1 s sha2 PASS 100
2400 x worker-1 s sha3 INHERIT 0
2900 x worker-2 s sha9 FAIL 50
"""
USER_MERGE_RECEIVED = """
5000 x worker-5 s 배정 F-01
5200 x worker-5 s 병합 F-01
"""
USER_MERGE_REPORTS = """
5100 x worker-5 s 완료 F-01 - -
5600 x worker-5 s 병합대기 F-01 shaF -
"""
VERDICT_ROWS = """
4100 x worker-4 E-01 b shaE1 p1 ISSUES r1 codex m high 300
4150 x worker-4 E-01 b shaE2 p2 PASS r2 codex m high 120
"""


def ledger(header, *tables):
    rows = [header] + [row for table in tables for row in table.strip().splitlines()]
    return "".join("\t".join("" if cell == "-" else cell for cell in row.split(" ")) + "\n" for row in rows)


class FlowCase(installed.HarnessCase):
    """흐름 측정"""

    def setUp(self):
        super().setUp()
        self.env = isolated_env(self.tmp / "home")
        self.ledgers(received=ledger(RECEIVED, RECEIVED_ROWS), reports=ledger(REPORTS, REPORT_ROWS), checks=ledger(CHECKS, CHECK_ROWS))

    def ledgers(self, **texts):
        for name, text in texts.items():
            self.write("home/.claude/herdr/handoff/flow/%s.tsv" % name, text)

    def add_user_merge(self):
        self.ledgers(received=ledger(RECEIVED, RECEIVED_ROWS, USER_MERGE_RECEIVED),
                     reports=ledger(REPORTS, REPORT_ROWS, USER_MERGE_REPORTS))

    def run_flow(self, *args):
        return subprocess.run([str(installed.project / ".agents/bin/herdr-flow"), *args], env=self.env, cwd=str(self.tmp),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")

    def flow(self, *args):
        """성공해야 하는 측정의 출력 줄들"""
        done = self.run_flow("--project", "flow", *args)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout.splitlines()


class TaskFlowTest(FlowCase):
    """작업별 구간(초)"""

    def assert_task(self, *cells):
        """작업, 작업 시간, 관문 대기, 병합, 검사 수, 검사 시간, 판정, 검증 시간"""
        header, *rows = self.flow("--tsv")
        self.assertEqual(header, "task\twork_s\tgate_wait_s\tmerge_s\tchecks\tcheck_s\tverdicts\tverify_s")
        self.assertEqual([row for row in rows if row.startswith(cells[0] + "\t")], ["\t".join(cells)])

    def test_whole_flow(self):
        """작업별: 작업·관문 대기·병합 시간, 검사, 판정(예전 검증 세션의 [판정])"""
        self.assert_task("B-01", "600", "1000", "600", "3", "400", "ISSUES>PASS", "0")

    def test_no_report_after_merge_order(self):
        """병합 지시 뒤 완료가 없으면 병합 칸은 비움"""
        self.assert_task("D-01", "100", "100", "", "0", "0", "", "0")

    def test_merged(self):
        """병합 구간은 [병합완료]까지"""
        self.assert_task("E-01", "100", "100", "300", "0", "0", "", "0")

    def test_user_merge(self):
        """user 방식의 병합 구간은 [병합대기]까지"""
        self.add_user_merge()
        self.assert_task("F-01", "100", "100", "400", "0", "0", "", "0")

    def test_without_assignment(self):
        """배정 기록이 없으면 그 칸은 비움"""
        self.add_user_merge()
        self.assert_task("C-01", "", "", "", "1", "50", "", "0")

    def test_verdict_ledger(self):
        """검증 서브에이전트의 판정과 검증 시간(verdicts.tsv)"""
        self.add_user_merge()
        self.ledgers(verdicts=ledger(VERDICTS, VERDICT_ROWS))
        self.assert_task("E-01", "100", "100", "300", "0", "0", "ISSUES>PASS", "420")
        summary = [line for line in self.flow() if line.startswith("독립 검증 ")]
        self.assertEqual(len(summary), 1)
        self.assertTrue(summary[0].startswith("독립 검증 2회 · PASS 아님 1회 · 합계 7m00s"), summary)


class SummaryTest(FlowCase):
    """사람이 읽는 표"""

    def setUp(self):
        super().setUp()
        self.add_user_merge()

    def roles(self):
        """역할 → 검사, PASS, FAIL, 이어받음, 경량, 합계, 평균, 최대, 대기열"""
        rows = [re.split(" {2,}", line) for line in self.flow() if line.startswith("worker-")]
        self.assertEqual([row[0] for row in rows], ["worker-1", "worker-2"])
        return {row[0]: row[1:] for row in rows}

    def test_gate_wait_total(self):
        """표에 관문 대기 합계"""
        self.assertEqual([line.split(" · ")[0] for line in self.flow() if line.startswith("관문 대기 합계")], ["관문 대기 합계 21m40s"])

    def test_checks_by_role(self):
        """역할별 검사 요약(이어받음 포함)"""
        self.assertEqual(self.roles()["worker-1"][:4], ["3", "2", "0", "1"])

    def test_queue_by_role(self):
        """역할별 대기열 대기 시간(예전 기록은 0)"""
        self.assertEqual({role: row[8] for role, row in self.roles().items()}, {"worker-1": "10m00s", "worker-2": "0s"})

    def test_without_ledgers(self):
        """기록이 없으면 실패"""
        done = self.run_flow("--project", "nothing")
        self.assertEqual((done.returncode, done.stdout), (1, ""), done.stderr)
        self.assertIn("기록이 없다", done.stderr)
        self.assertNotIn("Traceback", done.stderr)


if __name__ == "__main__":
    unittest.main()
