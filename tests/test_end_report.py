"""Focused regression tests for the watcher's end-report relay."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "core/bin/herdr-end-report"
TELL = SCRIPT.with_name("herdr-tell")


class EndReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.handoff = self.root / ".claude/herdr/handoff/demo"
        self.handoff.mkdir(parents=True)
        stub = self.root / "hc"
        stub.write_text("""#!/usr/bin/env python3
import json, os, pathlib, sys
root = pathlib.Path(os.environ['TEST_ROOT'])
args = sys.argv[1:]
if args[0] in os.environ.get('TEST_HC_FAILS', '').split():
    sys.exit(1)
if args[0] == 'ls':
    if '--all' in args:
        print(json.dumps({'terminals': [{'address': a} for a in json.loads((root / 'terminals.json').read_text())]}))
    elif 'role=commander' in args and not os.environ.get('TEST_NO_COMMANDER'):
        print(json.dumps({'terminals': [{'address': 'commander-1'}]}))
    else:
        print('{"terminals": []}')
elif args[0] == 'get':
    print(json.dumps(json.loads((root / 'terminals.json').read_text()).get(args[1], {})))
elif args[0] == 'send':
    with (root / 'sent.log').open('a') as out:
        out.write(args[1] + ' ' + args[2] + '\\n')
""")
        stub.chmod(0o755)
        (self.root / "terminals.json").write_text("{}")
        self.env = dict(os.environ, HOME=str(self.root), TEST_ROOT=str(self.root),
                        HERDR_PROJECT="demo", HERDR_ENDREPORT_GRACE="0", HERDR_NOTIFY="0",
                        PATH=f"{self.root}:{os.environ['PATH']}")
        self.now = int(time.time())

    def run_watcher(self):
        subprocess.run([str(SCRIPT)], env=self.env, check=True)

    def sent(self):
        log = self.root / "sent.log"
        return log.read_text() if log.exists() else ""

    def test_missing_forward_once_and_forwarded_event_suppressed(self):
        (self.handoff / "reports.tsv").write_text(
            "epoch\ttime\trole\tsession_id\ttag\ttask\tsha\tresult\tmessage\n"
            f"{self.now-10}\tt\tworker-1\ts1\t병합완료\tA-1\tabc\t\t[병합완료] A-1 abc\n"
            f"{self.now-9}\tt\tworker-2\ts2\t차단\tB-1\t\t\t[차단] B-1 이유\n"
            f"{self.now-8}\tt\torchestrator\ts3\t차단\tB-1\t\t\t[차단] B-1\n"
        )
        self.run_watcher()
        self.run_watcher()
        self.assertEqual(self.sent().count("[종료 보고 누락]"), 1)
        self.assertIn("A-1", self.sent())
        self.assertNotIn("B-1", self.sent())

    def test_finished_worker_is_not_a_completed_task_and_idle_is_ignored(self):
        (self.root / "terminals.json").write_text(json.dumps({
            "worker-1": {"address": "worker-1", "state": "finished", "finished_ms": (self.now-2)*1000,
                         "reason": "killed", "labels": {"role": "worker-1"}},
            "worker-2": {"address": "worker-2", "state": "live", "status": {"state": "idle"},
                         "labels": {"role": "worker-2"}},
        }))
        self.run_watcher()
        self.assertIn("세션 종료: killed", self.sent())
        self.assertIn("세션 종료는 작업 완료가 아님", self.sent())
        self.assertNotIn("worker-2", self.sent())

    def ledger(self, name, head, *lines):
        (self.handoff / name).write_text("\t".join(head) + "\n" + "".join(
            "\t".join([str(self.now + ago), "t", *cells]) + "\n" for ago, *cells in lines))

    def reports(self, *lines):
        self.ledger("reports.tsv", ("epoch", "time", "role", "session_id", "tag", "task", "sha", "result", "message"),
                    *lines)

    def received(self, *lines):
        self.ledger("received.tsv", ("epoch", "time", "role", "session_id", "tag", "task", "grade", "verify"), *lines)

    def ended(self, address, born, died):
        (self.root / "terminals.json").write_text(json.dumps({address: {
            "address": address, "state": "finished", "reason": "killed", "labels": {"role": "worker-1"},
            "created_ms": (self.now + born) * 1000, "finished_ms": (self.now + died) * 1000}}))

    def fresh(self):
        shutil.rmtree(self.handoff / "watch", ignore_errors=True)
        (self.root / "sent.log").unlink(missing_ok=True)

    def test_end_right_after_a_forwarded_closing_report_is_quiet(self):
        for tag in ("병합완료", "병합대기", "차단"):
            with self.subTest(tag):
                self.fresh()
                self.ended("t5", -1000, -100)
                self.reports((-150, "worker-1", "s1", tag, "A-1", "", "", f"[{tag}] A-1"),
                             (-150, "orchestrator", "o1", tag, "A-1", "", "", f"[{tag}] A-1"))
                self.received((-900, "worker-1", "s1", "배정", "A-1", "일반", ""))
                self.run_watcher()
                self.assertEqual(self.sent(), "")

    def test_end_right_after_an_unforwarded_merge_report_is_reported_once_as_the_report(self):
        self.ended("t5", -1000, -100)
        self.reports((-100, "worker-1", "s1", "병합완료", "A-1", "abc", "", "[병합완료] A-1 abc"))
        self.received((-900, "worker-1", "s1", "배정", "A-1", "일반", ""))
        self.run_watcher()
        self.assertEqual(self.sent().count("[종료 보고 누락]"), 1)
        self.assertIn("worker-1 [병합완료] A-1:", self.sent())

    def test_late_report_of_the_previous_task_does_not_make_a_working_session_look_idle(self):
        for name, late in {"새 배정 뒤에 온 앞 작업의 완료": -300, "새 배정과 같은 초": -400}.items():
            with self.subTest(name):
                self.fresh()
                self.ended("t5", -1000, -100)
                self.reports((-500, "worker-1", "s1", "진행", "A-1", "", "", "[진행] A-1"),
                             (late, "worker-1", "s1", "완료", "A-1", "", "", "[완료] A-1"),
                             (late + 10, "orchestrator", "o1", "완료", "A-1", "", "", "[완료] A-1"))
                self.received((-900, "worker-1", "s1", "배정", "A-1", "일반", ""),
                              (-400, "worker-1", "s1", "배정", "B-1", "일반", ""))
                self.run_watcher()
                self.assertIn("worker-1(t5) 세션 종료: killed; 작업 B-1.", self.sent())

    def test_reports_under_a_task_name_not_seen_before_the_last_order_are_that_orders_work(self):
        self.ended("t5", -1000, -100)
        self.reports((-1100, "worker-2", "s9", "진행", "B-1", "", "", "[진행] B-1 절반"),
                     (-600, "worker-1", "s1", "병합완료", "A-1", "abc", "", "[병합완료] A-1 abc"),
                     (-590, "orchestrator", "o1", "답변", "A-1", "", "", "[답변] A-1 병합 abc"),
                     (-100, "worker-1", "s1", "병합완료", "B-1", "def", "", "[병합완료] B-1 def"),
                     (-100, "orchestrator", "o1", "답변", "B-1", "", "", "[답변] B-1 병합 def"))
        self.received((-1000, "worker-1", "s1", "배정", "A-1", "일반", ""))
        self.run_watcher()
        self.assertEqual(self.sent(), "")

    def test_late_report_from_the_previous_terminal_of_a_reused_role_is_not_the_new_terminals_rest(self):
        self.ended("t6", -200, -100)
        self.reports((-150, "worker-1", "s1", "완료", "A-1", "", "", "[완료] A-1"),
                     (-140, "orchestrator", "o1", "완료", "A-1", "", "", "[완료] A-1"))
        self.received((-900, "worker-1", "s1", "배정", "A-1", "일반", ""),
                      (-190, "worker-1", "s2", "배정", "B-1", "일반", ""))
        self.run_watcher()
        self.assertIn("worker-1(t6) 세션 종료: killed; 작업 B-1.", self.sent())

    def test_a_task_name_that_is_not_an_id_is_still_named_in_the_warning(self):
        self.ended("t5", -1000, -100)
        self.reports((-500, "worker-1", "s1", "진행", "T2", "", "", "[진행] T2 절반"))
        self.received((-900, "worker-1", "s1", "배정", "T2", "일반", ""))
        self.run_watcher()
        self.assertIn("worker-1(t5) 세션 종료: killed; 작업 T2.", self.sent())

    def test_late_report_is_recognised_by_an_earlier_report_when_the_first_order_has_no_task_name(self):
        self.ended("t5", -1000, -100)
        self.reports((-500, "worker-1", "s1", "진행", "A-1", "", "", "[진행] A-1"),
                     (-300, "worker-1", "s1", "완료", "A-1", "", "", "[완료] A-1"),
                     (-290, "orchestrator", "o1", "완료", "A-1", "", "", "[완료] A-1"))
        self.received((-900, "worker-1", "s1", "배정", "", "일반", ""),
                      (-400, "worker-1", "s1", "배정", "B-1", "일반", ""))
        self.run_watcher()
        self.assertIn("worker-1(t5) 세션 종료: killed; 작업 B-1.", self.sent())

    def test_reporting_an_earlier_task_after_finishing_the_last_ordered_one_is_rest(self):
        orders = ((-900, "worker-1", "s1", "배정", "G-01", "일반", ""),
                  (-600, "worker-1", "s1", "배정", "G-01-P", "일반", ""))
        done = ((-550, "worker-1", "s1", "완료", "G-01-P", "", "", "[완료] G-01-P"),
                (-540, "orchestrator", "o1", "완료", "G-01-P", "", "", "[완료] G-01-P"))
        cases = {
            "곧 끝난 차단": ((-150, "차단"), ""),
            "한참 전에 전달된 병합완료": ((-500, "병합완료"), ""),
            "한참 전의 차단": ((-500, "차단"), "worker-1(t5) 세션 종료: killed; 작업 G-01."),
        }
        for name, ((at, tag), expected) in cases.items():
            with self.subTest(name):
                self.fresh()
                self.ended("t5", -1000, -100)
                self.reports(*done, (at, "worker-1", "s1", tag, "G-01", "", "", f"[{tag}] G-01"),
                             (at + 10, "orchestrator", "o1", tag, "G-01", "", "", f"[{tag}] G-01"))
                self.received(*orders)
                self.run_watcher()
                self.assertIn(expected, self.sent()) if expected else self.assertEqual(self.sent(), "")

    def test_only_a_completion_of_the_last_ordered_task_after_that_order_makes_a_late_report_rest(self):
        cases = {
            "지시받은 작업은 차단만 보고": (((-350, "차단", "B-1"),), ((-900, "A-1"), (-400, "B-1"))),
            "다시 지시받기 전의 완료": (((-800, "완료", "B-1"),), ((-900, "B-1"), (-700, "A-1"), (-400, "B-1"))),
            "다시 지시받은 초의 완료": (((-400, "완료", "B-1"),), ((-900, "B-1"), (-700, "A-1"), (-400, "B-1"))),
        }
        for name, (said, orders) in cases.items():
            with self.subTest(name):
                self.fresh()
                self.ended("t5", -1000, -100)
                rows = [(at, "worker-1", "s1", tag, task, "", "", f"[{tag}] {task}") for at, tag, task in said]
                rows += [(at + 5, "orchestrator", "o1", tag, task, "", "", f"[{tag}] {task}") for at, tag, task in said]
                self.reports(*sorted(rows), (-300, "worker-1", "s1", "완료", "A-1", "", "", "[완료] A-1"),
                             (-290, "orchestrator", "o1", "완료", "A-1", "", "", "[완료] A-1"))
                self.received(*((at, "worker-1", "s1", "배정", task, "일반", "") for at, task in orders))
                self.run_watcher()
                self.assertIn("worker-1(t5) 세션 종료: killed; 작업 B-1.", self.sent())

    def test_a_task_finished_by_the_next_terminal_of_a_reused_role_is_not_the_ended_terminals_own_finish(self):
        self.ended("t5", -1000, -300)
        self.reports((-700, "worker-1", "s1", "차단", "A-1", "", "", "[차단] A-1 이유"),
                     (-690, "orchestrator", "o1", "차단", "A-1", "", "", "[차단] A-1 이유"),
                     (-200, "worker-1", "s2", "완료", "B-1", "", "", "[완료] B-1"),
                     (-190, "orchestrator", "o1", "완료", "B-1", "", "", "[완료] B-1"))
        self.received((-900, "worker-1", "s1", "배정", "A-1", "일반", ""),
                      (-800, "worker-1", "s1", "배정", "B-1", "일반", ""))
        self.run_watcher()
        self.assertEqual(self.sent(), "")

    def test_an_unforwarded_completion_of_the_ordered_task_is_not_hidden_by_another_tasks_forwarded_report(self):
        cases = {
            "지시 둘": ((-900, "A-1"), (-600, "B-1")),
            "지시 하나": ((-900, "B-1"),),
        }
        for name, orders in cases.items():
            with self.subTest(name):
                self.fresh()
                self.ended("t5", -1000, -100)
                self.reports((-500, "worker-1", "s1", "완료", "B-1", "", "", "[완료] B-1"),
                             (-300, "worker-1", "s1", "완료", "A-1", "", "", "[완료] A-1"),
                             (-290, "orchestrator", "o1", "완료", "A-1", "", "", "[완료] A-1"))
                self.received(*((at, "worker-1", "s1", "배정", task, "일반", "") for at, task in orders))
                self.run_watcher()
                self.assertIn("worker-1(t5) 세션 종료: killed; 작업 B-1.", self.sent())

    def test_an_orchestrator_line_before_the_completion_is_not_its_forward(self):
        self.ended("t5", -1000, -100)
        self.reports((-590, "orchestrator", "o1", "답변", "B-1", "", "", "[답변] B-1 배정함"),
                     (-500, "worker-1", "s1", "완료", "B-1", "", "", "[완료] B-1"),
                     (-300, "worker-1", "s1", "완료", "A-1", "", "", "[완료] A-1"),
                     (-290, "orchestrator", "o1", "완료", "A-1", "", "", "[완료] A-1"))
        self.received((-900, "worker-1", "s1", "배정", "A-1", "일반", ""),
                      (-600, "worker-1", "s1", "배정", "B-1", "일반", ""))
        self.run_watcher()
        self.assertIn("worker-1(t5) 세션 종료: killed; 작업 B-1.", self.sent())

    def test_an_order_after_the_last_report_means_working_even_when_its_task_name_is_unreadable(self):
        for name in ("F-02를", "", "때"):
            with self.subTest(name):
                self.fresh()
                self.ended("t5", -1000, -100)
                self.reports((-400, "worker-1", "s1", "완료", "F-02", "", "", "[완료] F-02"),
                             (-390, "orchestrator", "o1", "완료", "F-02", "", "", "[완료] F-02"))
                self.received((-900, "worker-1", "s1", "배정", "F-02", "일반", ""),
                              (-250, "worker-1", "s1", "병합", name, "", ""))
                self.run_watcher()
                self.assertIn("worker-1(t5) 세션 종료: killed; 작업 F-02.", self.sent())

    def test_a_closing_report_is_judged_by_time_when_task_names_do_not_compare(self):
        for name, said in {"작업 ID가 아닌 낱말": "사용자", "문장부호가 붙은 ID": "A-1:"}.items():
            with self.subTest(name):
                self.fresh()
                self.ended("t5", -1000, -100)
                self.reports((-150, "worker-1", "s1", "차단", said, "", "", f"[차단] {said} 이유"),
                             (-140, "orchestrator", "o1", "차단", said, "", "", f"[차단] {said} 이유"))
                self.received((-900, "worker-1", "s1", "배정", "A-1", "일반", ""))
                self.run_watcher()
                self.assertEqual(self.sent(), "")

    def test_an_order_row_without_a_task_id_is_not_the_sessions_task(self):
        self.ended("t5", -1000, -100)
        self.reports((-150, "worker-1", "s1", "병합완료", "X-1", "abc", "", "[병합완료] X-1 abc"),
                     (-140, "orchestrator", "o1", "답변", "X-1", "", "", "[답변] X-1 병합 abc"))
        self.received((-900, "worker-1", "s1", "배정", "X-1", "일반", ""),
                      (-200, "worker-1", "s1", "병합", "때", "", ""))
        self.run_watcher()
        self.assertEqual(self.sent(), "")

    def test_reused_role_does_not_turn_a_normal_end_into_the_next_sessions_task(self):
        self.ended("t5", -1000, -100)
        self.reports((-150, "worker-1", "s1", "병합완료", "SR-02", "abc", "", "[병합완료] SR-02 abc"),
                     (-140, "orchestrator", "o1", "답변", "SR-02", "", "", "[답변] SR-02 병합 abc"))
        self.received((-900, "worker-1", "s1", "배정", "SR-02", "일반", ""),
                      (-50, "worker-1", "s2", "배정", "BR-01", "일반", ""))
        self.run_watcher()
        self.assertEqual(self.sent(), "")

    def test_reused_role_names_the_task_the_ended_terminal_was_on(self):
        self.ended("t5", -1000, -100)
        self.reports((-500, "worker-1", "s1", "진행", "SR-02", "", "", "[진행] SR-02 절반"))
        self.received((-900, "worker-1", "s1", "배정", "SR-02", "일반", ""),
                      (-50, "worker-1", "s2", "배정", "BR-01", "일반", ""))
        self.run_watcher()
        self.assertIn("worker-1(t5) 세션 종료: killed; 작업 SR-02.", self.sent())
        self.assertNotIn("BR-01", self.sent())

    def test_new_terminal_of_a_reused_role_is_not_excused_by_the_previous_terminals_report(self):
        self.ended("t6", -200, -100)
        self.reports((-250, "worker-1", "s1", "병합완료", "A-1", "abc", "", "[병합완료] A-1 abc"),
                     (-240, "orchestrator", "o1", "답변", "A-1", "", "", "[답변] A-1 병합 abc"))
        self.received((-900, "worker-1", "s1", "배정", "A-1", "일반", ""),
                      (-200, "worker-1", "s2", "배정", "B-1", "일반", ""))
        self.run_watcher()
        self.assertIn("worker-1(t6) 세션 종료: killed; 작업 B-1.", self.sent())

    def test_new_terminal_that_ends_before_any_assignment_is_not_excused_by_the_previous_terminals_report(self):
        self.ended("t6", -200, -100)
        self.reports((-250, "worker-1", "s1", "병합완료", "A-1", "abc", "", "[병합완료] A-1 abc"),
                     (-240, "orchestrator", "o1", "답변", "A-1", "", "", "[답변] A-1 병합 abc"))
        self.received((-900, "worker-1", "s1", "배정", "A-1", "일반", ""))
        self.run_watcher()
        self.assertIn("worker-1(t6) 세션 종료: killed; 작업 미기록.", self.sent())

    def test_end_after_a_new_assignment_warns_with_the_new_task_even_right_after_a_merge_report(self):
        self.ended("t5", -1000, -100)
        self.reports((-150, "worker-1", "s1", "병합완료", "A-1", "abc", "", "[병합완료] A-1 abc"),
                     (-140, "orchestrator", "o1", "답변", "A-1", "", "", "[답변] A-1 병합 abc"))
        self.received((-900, "worker-1", "s1", "배정", "A-1", "일반", ""),
                      (-130, "worker-1", "s1", "배정", "B-1", "일반", ""))
        self.run_watcher()
        self.assertIn("worker-1(t5) 세션 종료: killed; 작업 B-1.", self.sent())

    def test_end_after_done_report_is_quiet_only_when_that_report_was_forwarded_and_no_order_followed(self):
        done = (-400, "worker-1", "s1", "완료", "AC-01", "", "", "[완료] AC-01")
        forward = (-300, "orchestrator", "o1", "완료", "AC-01", "", "", "[완료] AC-01 조사 끝")
        assigned = (-900, "worker-1", "s1", "배정", "AC-01", "일반", "")
        merged = (-500, "worker-1", "s1", "병합완료", "AC-01", "abc", "", "[병합완료] AC-01 abc")
        blocked = (-500, "worker-1", "s1", "차단", "AC-01", "", "", "[차단] AC-01 이유")
        progress = (-400, "worker-1", "s1", "진행", "AC-01", "", "", "[진행] AC-01 절반")
        cases = {
            "전달한 뒤 끔": ((done, forward), (assigned,), False),
            "진행을 전달하고 끝남": ((progress, forward), (assigned,), True),
            "병합완료를 전달하고 한참 뒤 끔": ((merged, forward), (assigned,), False),
            "병합완료를 전달하지 않고 한참 뒤 끔": ((merged,), (assigned,), True),
            "차단을 전달하고 한참 뒤 끝남": ((blocked, forward), (assigned,), True),
            "전달 없이 끔": ((done,), (assigned,), True),
            "전달 뒤 다시 지시받고 끝남": ((done, forward), (assigned, (-250, "worker-1", "s1", "병합", "AC-01", "", "")), True),
            "보고와 같은 초에 지시받고 끝남": ((done, forward), (assigned, (-400, "worker-1", "s1", "병합", "AC-01", "", "")), True),
        }
        for name, (reports, received, warned) in cases.items():
            with self.subTest(name):
                self.fresh()
                self.ended("t8", -1000, -100)
                self.reports(*reports)
                self.received(*received)
                self.run_watcher()
                self.assertEqual("작업 AC-01." in self.sent(), warned, self.sent())

    def test_forward_is_recognised_by_the_task_id_in_the_orchestrators_message(self):
        self.reports(
            (-40, "orchestrator", "o1", "진행", "A-1", "", "", "[진행] A-1 병합 지시"),
            (-30, "worker-1", "s1", "병합완료", "SR-01", "638899c", "", "[병합완료] SR-01 638899c"),
            (-30, "worker-2", "s2", "병합완료", "ER-01", "a99efbf", "", "[병합완료] ER-01 a99efbf"),
            (-30, "worker-3", "s3", "병합완료", "A-1", "abc", "", "[병합완료] A-1 abc"),
            (-20, "orchestrator", "o1", "답변", "알림:", "", "", "[답변] 알림: SR-01 병합 638899c"),
            (-10, "orchestrator", "o1", "답변", "알림:", "", "", "[답변] 알림: MC-01 병합 1234567, ER-01 병합 a99efbf, A-10·XA-1 대기"),
        )
        self.run_watcher()
        self.assertNotIn("SR-01", self.sent())
        self.assertNotIn("ER-01", self.sent())
        self.assertIn("worker-3 [병합완료] A-1:", self.sent())

    def test_body_search_is_for_task_ids_only_and_ignores_punctuation_stuck_to_the_id(self):
        self.reports(
            (-30, "worker-1", "s1", "차단", "사용자", "", "", "[차단] 사용자 결정 필요: 배포 키"),
            (-30, "worker-2", "s2", "차단", "A-1:", "", "", "[차단] A-1: 이유"),
            (-30, "worker-3", "s3", "병합완료", "V2-S3-WEB(+EXPORT)", "abc", "", "[병합완료] V2-S3-WEB(+EXPORT) abc"),
            (-30, "worker-4", "s4", "병합완료", "B-1", "abc", "", "[병합완료] B-1 abc"),
            (-20, "orchestrator", "o1", "답변", "알림:", "", "", "[답변] 알림: V2-S3-WEB 병합 abc, 사용자에게 보일 변경 없음. B-1-2 대기"),
            (-30, "worker-5", "s5", "차단", "배포", "", "", "[차단] 배포 키 없음"),
            (-30, "worker-6", "s6", "차단", "clear", "", "", "[차단] clear 실패"),
            (-10, "orchestrator", "o1", "차단", "A-1", "", "", "[차단] A-1 이유"),
            (-10, "orchestrator", "o1", "차단", "배포", "", "", "[차단] 배포 키 없음. clear 는 따로 본다"),
        )
        self.run_watcher()
        self.assertIn("worker-1 [차단] 사용자:", self.sent())
        self.assertNotIn("worker-5", self.sent())
        self.assertIn("worker-6 [차단] clear:", self.sent())
        self.assertNotIn("worker-2", self.sent())
        self.assertNotIn("worker-3", self.sent())
        self.assertIn("worker-4 [병합완료] B-1:", self.sent())

    def test_forward_is_recognised_in_a_ledger_made_before_the_message_column(self):
        (self.handoff / "reports.tsv").write_text(
            "epoch\ttime\trole\tsession_id\ttag\ttask\tsha\tresult\n"
            f"{self.now-40}\tt\torchestrator\to1\t답변\t\"세션\t\t\t[답변] 세션 점검\t\n"
            f"{self.now-30}\tt\tworker-1\ts1\t병합완료\tSR-01\t638899c\t\t[병합완료] SR-01 638899c\t\n"
            f"{self.now-30}\tt\tworker-2\ts2\t병합완료\tSR-02\tabc\t\t[병합완료] SR-02 abc\t\n"
            f"{self.now-30}\tt\tworker-3\ts3\t병합완료\tSR-03\tabc\t\n"
            f"{self.now-20}\tt\torchestrator\to1\t답변\t알림:\t\t\t[답변] 알림: SR-01 병합 638899c\t\n"
            f"{self.now-30}\tt\tworker-4\ts4\t차단\tSR-04:\t\t\n"
            f"{self.now-20}\tt\torchestrator\to1\t답변\tSR-03\t\t\n"
            f"{self.now-20}\tt\torchestrator\to1\t차단\tSR-04\t\t\n"
            f"{self.now-10}\tt\tworker-9\ts9\t차단\n"
            f"{self.now-10}\tt\n"
            f"{self.now-5}\tt\torchestrator\to1\t답변\n"
        )
        self.run_watcher()
        self.assertNotIn("SR-01", self.sent())
        self.assertNotIn("SR-03", self.sent())
        self.assertNotIn("SR-04", self.sent())
        self.assertIn("worker-9 [차단] :", self.sent())
        self.assertIn("worker-2 [병합완료] SR-02: [병합완료] SR-02 abc", self.sent())

    def test_linked_project_only_commander_to_commander(self):
        agents = self.root / ".agents"
        (agents / "bin").mkdir(parents=True)
        shutil.copy2(TELL, agents / "bin/herdr-tell")
        shutil.copy2(TELL.with_name("herdr_lib.py"), agents / "bin/herdr_lib.py")
        (agents / "harness.env").write_text("HERDR_LINKED_PROJECTS='books uni-auth'\n")
        command = [str(agents / "bin/herdr-tell"), "--project", "books", "--to", "commander", "요청"]
        env = dict(self.env, HERDR_ROLE="commander")
        subprocess.run(command, env=env, check=True, capture_output=True, text=True)
        self.assertIn("[연동 demo → books] 요청", self.sent())
        before = self.sent()
        self.assertNotEqual(subprocess.run(command, env=dict(env, HERDR_ROLE="worker-1"),
                                           capture_output=True).returncode, 0)
        self.assertNotEqual(subprocess.run([*command[:2], "other", *command[3:]], env=env,
                                           capture_output=True).returncode, 0)
        self.assertNotEqual(subprocess.run([str(agents / "bin/herdr-tell"), "--project", "books",
                                           "--to", "worker-1", "요청"], env=env,
                                           capture_output=True).returncode, 0)
        self.assertEqual(self.sent(), before)

    def test_missing_commander_queues_notice_once(self):
        self.env["TEST_NO_COMMANDER"] = "1"
        (self.handoff / "reports.tsv").write_text(
            "epoch\ttime\trole\tsession_id\ttag\ttask\tsha\tresult\n"
            f"{self.now-10}\tt\tworker-1\ts1\t차단\tC-1\t\t\n"
        )
        self.run_watcher()
        self.run_watcher()
        pending = (self.handoff / "pending-decisions.md").read_text()
        self.assertEqual(pending.count("[종료 보고 누락]"), 1)
        self.assertIn("C-1", pending)

    def test_reassignment_after_completion_is_not_final_completion(self):
        (self.handoff / "reports.tsv").write_text(
            "epoch\ttime\trole\tsession_id\ttag\ttask\tsha\tresult\n"
            f"{self.now-20}\tt\tworker-1\ts1\t완료\tD-1\tabc\t\n"
        )
        (self.handoff / "received.tsv").write_text(
            "epoch\ttime\trole\tsession_id\ttag\ttask\tgrade\tverify\n"
            f"{self.now-10}\tt\tworker-2\ts2\t배정\tD-1\t일반\t\n"
        )
        self.run_watcher()
        self.assertIn("이전 완료는 최종 작업 완료가 아님", self.sent())
        self.assertIn("D-1", self.sent())

    def markers(self):
        return {p.name for p in (self.handoff / "watch/end-reports").iterdir()} - {"since"}

    def marker(self, key):
        return hashlib.sha256(key.encode()).hexdigest()

    def test_each_kind_of_notice_has_its_wording_and_its_once_only_key(self):
        (self.handoff / "reports.tsv").write_text(
            "epoch\ttime\trole\tsession_id\ttag\ttask\tsha\tresult\tmessage\n"
            f"{self.now-30}\tt\tworker-1\ts1\t완료\tD-1\tabc\t\t[완료] D-1\n"
            f"{self.now-10}\tt\tworker-3\ts3\t병합대기\tE-1\tdef\t\t\n"
            f"{self.now-9}\tt\tworker-3\ts3\t차단\tE-2\t\t\t{'가' * 300}\n"
        )
        (self.handoff / "received.tsv").write_text(
            "epoch\ttime\trole\tsession_id\ttag\ttask\tgrade\tverify\n"
            f"{self.now-20}\tt\tworker-2\ts2\t배정\tD-1\t일반\t\n"
        )
        (self.root / "terminals.json").write_text(json.dumps({
            "w9": {"address": "w9", "state": "finished", "finished_ms": (self.now-2)*1000, "signal": "SIGKILL",
                   "labels": {"role": "worker-9"}},
        }))
        self.run_watcher()
        self.assertEqual(self.sent(), "".join("commander-1 [종료 보고 누락] %s\n" % line for line in (
            "worker-1 [완료] D-1 뒤 worker-2에 재배정됨. 이전 완료는 최종 작업 완료가 아님 · 다음 조치: 재배정 상태 확인",
            "worker-3 [병합대기] E-1: [병합대기] E-1 def · 다음 조치: Orchestrator 보고 확인",
            "worker-3 [차단] E-2: %s · 다음 조치: Orchestrator 보고 확인" % ("가" * 220),
            "worker-9(w9) 세션 종료: SIGKILL; 작업 미기록. 세션 종료는 작업 완료가 아님 · 다음 조치: 작업 상태 확인",
        )))
        self.assertEqual(self.markers(), {self.marker(key) for key in (
            f"reassign:2:{self.now-20}:D-1",
            f"report:3:{self.now-10}:worker-3:E-1:병합대기",
            f"report:4:{self.now-9}:worker-3:E-2:차단",
            f"session:w9:{self.now-2}",
        )})

    def closing_reports(self, *ages):
        (self.handoff / "reports.tsv").write_text(
            "epoch\ttime\trole\tsession_id\ttag\ttask\tsha\tresult\tmessage\n"
            + "".join(f"{self.now-age}\tt\tworker-1\ts1\t병합완료\tT-{age}\tabc\t\t\n" for age in ages))

    def test_first_run_looks_back_an_hour_and_keeps_that_start(self):
        self.closing_reports(4000, 100)
        self.run_watcher()
        since = int((self.handoff / "watch/end-reports/since").read_text())
        self.assertTrue(self.now - 3600 <= since <= self.now - 3590)
        self.assertIn("T-100", self.sent())
        self.assertNotIn("T-4000", self.sent())
        (self.handoff / "watch/end-reports/since").write_text(str(self.now - 5000))
        self.run_watcher()
        self.assertIn("T-4000", self.sent())
        self.assertEqual(int((self.handoff / "watch/end-reports/since").read_text()), self.now - 5000)

    def test_reports_wait_out_the_grace_period_and_the_first_run_looks_back_twice_that(self):
        self.env["HERDR_ENDREPORT_GRACE"] = "2500"
        self.closing_reports(5500, 4000, 100)
        self.run_watcher()
        since = int((self.handoff / "watch/end-reports/since").read_text())
        self.assertTrue(self.now - 5000 <= since <= self.now - 4990)
        self.assertEqual(self.sent().count("[종료 보고 누락]"), 1)
        self.assertIn("T-4000", self.sent())

    def test_unreadable_grace_is_no_grace(self):
        self.env["HERDR_ENDREPORT_GRACE"] = "곧"
        self.closing_reports(1)
        self.run_watcher()
        self.assertIn("T-1", self.sent())

    def test_failed_send_queues_the_notice_once(self):
        self.env["TEST_HC_FAILS"] = "send"
        self.closing_reports(10)
        self.run_watcher()
        self.run_watcher()
        pending = (self.handoff / "pending-decisions.md").read_text()
        self.assertEqual(pending.count("[종료 보고 누락] worker-1 [병합완료] T-10: [병합완료] T-10 abc"), 1)
        self.assertRegex(pending, r"\A- \d{4}-\d\d-\d\d \d\d:\d\d \[종료 보고 누락\] [^\n]* · 다음 조치: Orchestrator 보고 확인\n\Z")
        self.assertEqual(self.sent(), "")

    def test_terminal_that_cannot_be_read_is_skipped_and_reports_still_go_out(self):
        self.env["TEST_HC_FAILS"] = "get"
        (self.root / "terminals.json").write_text(json.dumps({
            "w9": {"address": "w9", "state": "finished", "finished_ms": (self.now-2)*1000, "labels": {"role": "worker-9"}},
        }))
        self.closing_reports(10)
        self.run_watcher()
        self.assertEqual(self.sent().count("[종료 보고 누락]"), 1)
        self.assertIn("T-10", self.sent())

    def test_when_terminals_cannot_be_listed_reports_are_queued(self):
        self.env["TEST_HC_FAILS"] = "ls"
        self.closing_reports(10)
        self.run_watcher()
        self.assertIn("T-10", (self.handoff / "pending-decisions.md").read_text())
        self.assertEqual(self.sent(), "")

    def test_nothing_to_tell_writes_nothing_but_the_start(self):
        self.run_watcher()
        self.assertEqual(self.markers(), set())
        self.assertEqual(self.sent(), "")
        self.assertFalse((self.handoff / "pending-decisions.md").exists())

    def test_missing_project_exits_2_and_says_which_variable(self):
        env = {k: v for k, v in self.env.items() if k != "HERDR_PROJECT"}
        done = subprocess.run([str(SCRIPT)], env=env, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (2, "", "필요한 환경 변수가 없다: 'HERDR_PROJECT'\n"))


if __name__ == "__main__":
    unittest.main()
