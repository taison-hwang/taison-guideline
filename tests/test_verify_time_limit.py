"""설치된 herdr-verify가 실행 시간과 대기열에서 기다린 시간을 따로 재어, 상한을 넘긴 검증만 끊거나 채택하지 않는지 확인한다.

실행: python3 -B tests/test_verify_time_limit.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다. /proc가 있는 기계(리눅스)에서만 도는 시험이 하나 있다.
"""
import os
import signal
import subprocess
import time
import unittest

import installed_project as installed

setUpModule = installed.setUpModule
OVER_RUN = "실행 시간 제한 HERDR_VERIFY_TIMEOUT=%d초를 넘었다"
OVER_WAIT = "대기열 대기가 상한 HERDR_VERIFY_WAIT_MAX=%d초를 넘었다"
NOT_TAKEN = "판정(PASS)을 채택하지 않았다"


class LimitCase(installed.TimedVerifyCase):
    def assert_error(self, task, code, *reasons):
        """끝 코드 6이고, 마지막 줄은 그 까닭을 적은 ERROR이며, 완료 관문이 볼 판정은 없다"""
        self.assertEqual(code, 6)
        self.assertEqual(self.verdicts(task)[-1][7], "ERROR")
        for reason in reasons:
            self.assertIn(reason, self.last_record(task))
        self.assertEqual(self.status(task), "NONE")


class PolledTest(LimitCase):
    """실행 제한 4초, 감시 주기 1초"""

    def setUp(self):
        super().setUp()
        self.limits(4, poll=1)

    def waited(self):
        """대기열에서 실행 제한보다 오래 기다린 검증의 (끝 코드, 걸린 초)"""
        self.change("QUEUE")
        holder = self.hold_queue(8)
        began = time.monotonic()
        code, _, _ = self.judge("V-13")
        took = time.monotonic() - began
        self.assertEqual(holder.finish(), 0, holder.err)
        return code, took

    def test_waiting_is_not_running(self):
        """독립 검증: 대기열에서 실행 제한(4초)보다 오래 기다려도 실행 시간만 세어 판정(PASS)"""
        code, took = self.waited()
        self.assertEqual(code, 0)
        self.assertGreaterEqual(took, 6)
        self.assertEqual([row[7] for row in self.verdicts("V-13")], ["PASS"])

    def test_told(self):
        """독립 검증: 검증자에게 대기 시간은 실행 제한에 세지 않는다고 알림"""
        self.assertEqual(self.waited()[0], 0)
        self.assertIn("대기열에서 기다린 시간은 이 검증의 실행 시간 제한(4초)에 세지 않는다", self.prompt())

    def test_ran_too_long(self):
        """독립 검증: 실제 실행이 제한을 넘으면 끊고 ERROR(실행 시간 제한, 횟수에 세지 않음)"""
        self.change("RUNLONG")
        began = time.monotonic()
        code, _, _ = self.judge("V-14")
        took = time.monotonic() - began
        left = self.sleeping("97.3")
        self.assertLess(took, 20)
        self.assertEqual((len(self.sleeps("97.3")), left), (1, []))
        self.assert_error("V-14", code, OVER_RUN % 4, "끝 코드 124")

    def test_waited_too_long(self):
        """독립 검증: 대기가 HERDR_VERIFY_WAIT_MAX를 넘으면 끊고 ERROR(대기 상한), 대기열 줄도 정리"""
        self.limits(4, wait=3)
        self.change("QUEUE")
        holder = self.hold_queue(15)
        began = time.monotonic()
        code, _, _ = self.judge("V-15")
        took = time.monotonic() - began
        _, queue, _ = self.call("bin/herdr-queue")
        holder.process.terminate()
        holder.finish()
        self.assertLess(took, 14)
        self.assertIn("other-full", queue)
        self.assertNotIn("worker-13-verify", queue)
        self.assert_error("V-15", code, OVER_WAIT % 3)

    def test_terminated(self):
        """독립 검증: 취소(TERM)는 검증 세션을 끝내고 143, 판정·ERROR를 남기지 않음"""
        self.change("RUNLONG")
        run = self.judging("V-16")
        self.pause(2)
        self.by_then(self.sleeping("97.3"), "2초 안에 검증 도구가 실행 중")
        run.process.terminate()
        self.assertEqual(run.finish(), 143, run.err)
        self.assertIn("독립 검증을 취소했다", run.out + run.err)
        self.assertEqual(self.verdicts("V-16"), [])
        self.give(1, lambda: not self.sleeping("97.3"))
        self.by_then(not self.sleeping("97.3"), "끝난 뒤 1초 안에 검증 도구의 자식이 끝남")

    def test_ended_at_once(self):
        """독립 검증: 판정 없이 바로 끝나면(실패) 시간 초과 문구 없이 ERROR"""
        self.change("SILENT")
        self.assert_error("V-17", self.judge("V-17")[0], "대기열 대기 0초")
        self.assertNotIn("넘었다", self.last_record("V-17"))


class LongPollTest(LimitCase):
    """실행 제한 4초, 감시 주기 7.7초. 주기가 상한보다 길어도 끝난 때 다시 잰다"""

    def setUp(self):
        super().setUp()
        self.limits(4, poll=7.7)

    def test_ended_between_polls(self):
        """독립 검증: 실행 상한(4초)을 넘기는 검증은 PASS를 쓰기 전에 끊거나 채택하지 않아 ERROR, --status NONE(완료 관문이 열리지 않음)"""
        self.change("LATE")
        self.assert_error("V-18", self.judge("V-18")[0], OVER_RUN % 4)

    def test_stopped_watchdog(self):
        """독립 검증: 감시 루프가 늦어 끊지 못해도 끝난 때 실행 시간을 다시 재어 상한 뒤 PASS를 채택하지 않음"""
        self.judged_before("V-34", "PASS")
        for which in 0, 1:  # 먼저 뜨는 것이 검증 세션 실행기(옛 검사가 멈춘 것), 다음이 감시 루프다
            with self.subTest(which):
                self.change("LATE")
                run = self.judging("V-34")
                self.pause(1)
                children = self.forks(run)
                self.by_then(len(children) == 2, "1초 안에 실행기와 감시 루프가 뜸")
                os.kill(children[which], signal.SIGSTOP)
                try:
                    self.pause(6)
                finally:
                    os.kill(children[which], signal.SIGCONT)
                self.assert_error("V-34", run.finish(), NOT_TAKEN, OVER_RUN % 4)

    def forks(self, run):
        """그 herdr-verify가 자기 프로그램으로 띄운 자식들의 PID. 먼저 뜬 것부터다"""
        listed = subprocess.run(["ps", "-axww", "-o", "pid=,ppid=,args="], stdout=subprocess.PIPE, encoding="utf-8", errors="replace", check=True)
        rows = [line.split(None, 2) for line in listed.stdout.splitlines()]
        return sorted(int(pid) for pid, parent, *command in rows if int(parent) == run.process.pid and "herdr-verify" in "".join(command))

    def test_waited_too_long(self):
        """독립 검증: 대기 상한(3초)을 넘긴 뒤 끝난 PASS도 채택하지 않음"""
        self.limits(20, wait=3)
        self.change("QUEUE")
        holder = self.hold_queue(5.5)
        code, _, _ = self.judge("V-19")
        self.assertEqual(holder.finish(), 0, holder.err)
        self.assert_error("V-19", code, OVER_WAIT % 3)

    def test_in_time(self):
        """독립 검증: 상한 안에 끝난 PASS는 그대로(긴 감시 주기여도 기다리지 않고 끝남)"""
        self.judged_before("V-32", "PASS", "PASS")
        self.change("PASS")
        code, out, err = self.judge("V-32")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.status("V-32"), "PASS")

    def test_written_early(self):
        """독립 검증: 먼저 써 둔 PASS도 상한을 넘겨 끝나면 채택하지 않음(기존 결함), 남은 자손 없음"""
        self.judged_before("V-33", "PASS")
        self.change("EARLY")
        if os.access("/proc/self/task", os.R_OK):
            code, left = self.judged_and_left("V-33")
            self.assertEqual(left, [])
        else:
            code, _, _ = self.judge("V-33")
        self.assertEqual((len(self.sleeps("97.3")), self.sleeping("97.3")), (1, []))
        self.assert_error("V-33", code, NOT_TAKEN)


class SlowCleanupTest(LimitCase):
    """실행 제한 2초, 감시 주기 0.5초. 상한 안에 끝난 PASS는 그 뒤가 오래 걸려도 그대로다"""

    def setUp(self):
        super().setUp()
        self.limits(2, poll=0.5)

    @installed.needs_proc
    def test_descendants(self):
        """독립 검증: 끝난 뒤 남은 자손을 거두는 데 상한보다 오래 걸려도 판정은 끝난 때 기준(PASS), 그 자손도 거둔 뒤 끝남"""
        self.judged_before("V-40", "PASS")
        self.change("CLEANUP")
        began = time.monotonic()
        ended = self.judged_and_left("V-40")
        took = time.monotonic() - began
        self.assertEqual(ended, (0, []))
        self.assertGreaterEqual(took, 3)
        self.assertEqual(self.status("V-40"), "PASS")

    def test_stopped_runner(self):
        """독립 검증: 실행기만 멈췄다 깨어나도 상한 안에 끝난 PASS는 그대로"""
        self.judged_before("V-41", "PASS")
        self.change("SHORT")
        before = self.verifications()
        run = self.judging("V-41")
        self.give(5, lambda: self.verifications() > before)
        self.by_then(self.verifications() > before, "5초 안에 검증 도구가 뜸")
        os.kill(run.process.pid, signal.SIGSTOP)
        try:
            self.pause(3)
        finally:
            os.kill(run.process.pid, signal.SIGCONT)
        self.assertEqual(run.finish(), 0, run.out + run.err)
        self.assertEqual(self.status("V-41"), "PASS")


if __name__ == "__main__":
    unittest.main()
