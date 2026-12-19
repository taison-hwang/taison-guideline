"""herdr-flow가 장부에서 내는 작업별 흐름(--tsv), 표, 요약 줄, 끝 코드."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


FLOW = str(Path(__file__).resolve().parents[1] / "core/bin/herdr-flow")

REPORTS = (
    "epoch\ttime\trole\tsession_id\ttag\ttask\tsha\tresult\tmessage\n"
    "900\tx\tverifier-1\ts\t완료\tB-01\t\t\n"
    "1000\tx\tworker-1\ts\t완료\tB-01\tsha1\t\n"
    "1300\tx\tverifier-1\ts\t판정\tB-01\tsha1\tISSUES\n"
    "1500\tx\tworker-1\ts\t완료\tB-01\tsha2\t\n"
    "1700\tx\tverifier-1\ts\t판정\tB-01\tsha2\tPASS\n"
    "2600\tx\tworker-1\ts\t완료\tB-01\tsha3\t\n"
    "3000\tx\tworker-2\ts\t완료\tC-01\tsha9\t\n"
    "3050\tx\tworker-2\ts\t진행\tC-01\t\t\n"
    "3060\tx\tworker-2\ts\t완료\t\t\t\n"
    "낡은줄\tx\tworker-2\ts\t완료\tZ-01\t\t\n"
    "4100\tx\tworker-4\ts\t완료\tE-01\t\t\n"
    "4500\tx\tworker-4\ts\t병합완료\tE-01\tshaE\t\n"
    "4600\tx\tworker-4\ts\t완료\tE-01\t\t\n"
    "5100\tx\tworker-5\ts\t완료\tF-01\t\t\n"
    "5600\tx\tworker-5\ts\t병합대기\tF-01\tshaF\t\n"
)
RECEIVED = (
    "epoch\ttime\trole\tsession_id\ttag\ttask\n"
    "400\tx\tworker-1\ts\t배정\tB-01\n"
    "450\tx\tworker-1\ts\t배정\tB-01\n"
    "2000\tx\tworker-1\ts\t병합\tB-01\n"
    "3100\tx\tworker-3\ts\t배정\tD-01\n"
    "3300\tx\tworker-3\ts\t병합\tD-01\n"
    "4000\tx\tworker-4\ts\t배정\tE-01\n"
    "4200\tx\tworker-4\ts\t병합\tE-01\n"
    "5000\tx\tworker-5\ts\t배정\tF-01\n"
    "5200\tx\tworker-5\ts\t병합\tF-01\n"
    "5300\tx\tworker-5\ts\t배정\t\n"
)
CHECKS = (
    "epoch\ttime\trole\tsession_id\tsha\tresult\tseconds\tqueue_s\n"
    "700\tx\tworker-1\ts\tsha1\tPASS\t300\t600\n"
    "1400\tx\tworker-1\ts\tsha2\tPASS\t100\n"
    "2400\tx\tworker-1\ts\tsha3\tINHERIT\t0\n"
    "2900\tx\tworker-2\ts\tsha9abcdef\tFAIL\t50\n"
    "3500\tx\tworker-2\ts\tnobody\tLIGHT\t모름\t모름\n"
    "3600\tx\tworker-2\ts\t\tPASS\t4000\t7\n"
)
JUDGED = (
    "epoch\ttime\trole\ttask\tbase\tsha\tpatch\tresult\trecord\ttool\tmodel\teffort\tseconds\n"
    "4100\tx\tworker-4\tE-01\tb\tshaE1\tp1\tISSUES\tr1\tcodex\tm\thigh\t300\n"
    "4150\tx\tworker-4\tE-01\tb\tshaE2\tp2\tPASS\tr2\tcodex\tm\thigh\t120\n"
    "4160\tx\tworker-4\tE-01\tb\tshaE3\tp3\tERROR\tr3\tcodex\tm\thigh\t1.5\n"
    "4170\tx\tworker-4\t\tb\tshaE4\tp4\tPASS\tr4\tcodex\tm\thigh\t9\n"
)
LEDGERS = {"reports": REPORTS, "received": RECEIVED, "checks": CHECKS, "verdicts": JUDGED}

HEAD = "task\twork_s\tgate_wait_s\tmerge_s\tchecks\tcheck_s\tverdicts\tverify_s\n"
TSV = HEAD + (
    "B-01\t600\t1000\t600\t3\t400\tISSUES>PASS\t0\n"
    "D-01\t\t\t\t0\t0\t\t0\n"
    "E-01\t100\t100\t300\t0\t0\tISSUES>PASS>ERROR\t420\n"
    "F-01\t100\t100\t400\t0\t0\t\t0\n"
    "C-01\t\t\t\t1\t50\t\t0\n"
)
TABLE = """\
프로젝트 flow · 작업 5개 · 보고 14건 · 받은 지시 10건 · 검사 6회
작업             배정         첫 완료        병합 지시      작업   관문 대기      병합  검사  검사 시간                 판정  검증 시간
B-01  01-01 00:06  01-01 00:16  01-01 00:33  10m00s  16m40s  10m00s   3  6m40s        ISSUES>PASS      -
D-01  01-01 00:51            -  01-01 00:55       -       -       -   0     0s                  -      -
E-01  01-01 01:06  01-01 01:08  01-01 01:10   1m40s   1m40s   5m00s   0     0s  ISSUES>PASS>ERROR  7m00s
F-01  01-01 01:23  01-01 01:25  01-01 01:26   1m40s   1m40s   6m40s   0     0s                  -      -
C-01            -  01-01 00:50            -       -       -       -   1    50s                  -      -
관문 대기 합계 20m00s · 평균 6m40s · 최대 16m40s (3개 작업)
독립 검증 4회 · PASS 아님 2회 · 합계 7m09s · 평균 2m23s

역할        검사  PASS  FAIL  이어받음  경량     합계      평균     최대     대기열
worker-1   3     2     0     1   0  6m40s   3m20s  5m00s  10m00s
worker-2   3     1     1     0   1  1h07m  22m30s  1h06m      7s
'-'는 기록이 없는 구간이다. [배정]·[병합] 수신은 이 기능이 들어간 하네스로 띄운 워커부터 남는다.
검사 시간은 실행 시간이고 평균은 이어받음을 뺀 실제 실행의 평균이다. 공용 대기열(herdr-queue)에서 기다린 시간은 '대기열'에 따로 센다.
프로젝트 검사 명령 안에서 직접 잡는 잠금의 대기는 검사 시간에 들어 있다.
작업에 붙이지 못한 검사 2회(그 SHA로 보낸 [완료]·[판정]이 없다).
"""


class FlowTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.handoff = self.home / ".claude/herdr/handoff/flow"
        self.handoff.mkdir(parents=True)
        for name, text in LEDGERS.items():
            (self.handoff / (name + ".tsv")).write_text(text, encoding="utf-8")
        self.env = dict(os.environ, HOME=str(self.home), TZ="UTC")

    def flow(self, *args, **env):
        return subprocess.run([FLOW, *args], env=dict(self.env, **env), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8")

    def test_tsv_has_one_line_per_task_in_first_seen_order(self):
        done = self.flow("--project", "flow", "--tsv")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, TSV, ""))

    def test_table_shows_tasks_summaries_roles_and_notes(self):
        done = self.flow("--project", "flow")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, TABLE, ""))

    def test_project_defaults_to_herdr_project(self):
        self.assertEqual(self.flow("--tsv", HERDR_PROJECT="flow").stdout, TSV)

    def test_since_drops_older_lines_from_every_ledger(self):
        done = self.flow("--project", "flow", "--tsv", "--since", "1970-01-01T01:10:00+00:00")
        self.assertEqual(done.stdout, HEAD + "E-01\t\t-400\t300\t0\t0\t\t0\n"
                                             "F-01\t100\t100\t400\t0\t0\t\t0\n")
        self.assertEqual(self.flow("--project", "flow", "--tsv", "--since", "1970-01-01T01:10:00Z").stdout, done.stdout)

    def test_parts_with_nothing_to_show_are_left_out(self):
        (self.handoff / "checks.tsv").unlink()
        (self.handoff / "verdicts.tsv").unlink()
        out = self.flow("--project", "flow").stdout
        self.assertNotIn("독립 검증", out)
        self.assertNotIn("역할 ", out)
        self.assertNotIn("붙이지 못한", out)
        self.assertIn("관문 대기 합계 20m00s", out)

    def test_no_ledger_at_all_fails_with_where_it_looked(self):
        done = self.flow("--project", "none")
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertEqual(done.stderr, "기록이 없다: %s/.claude/herdr/handoff/none/{received,reports,checks}.tsv\n"
                                      "하네스를 sync한 뒤 새로 띄운 세션부터 쌓인다.\n" % self.home)

    def test_unreadable_since_fails(self):
        done = self.flow("--project", "flow", "--since", "어제")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (1, "", "--since 형식을 읽지 못했다: 어제\n"))


if __name__ == "__main__":
    unittest.main()
