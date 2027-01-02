"""설치된 herdr-queue가 무거운 검사를 차례로 돌리고, 순서·시간 제한·시작 가드·메모리 상한을 지키는지 확인한다.

실행: python3 -B tests/test_heavy_queue.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 대기열은 임시 폴더에만 둔다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import os
import re
import shutil
import signal
import sys
import time
import unittest

import installed_project as installed
from installed_project import read, until_exists, wait_until

setUpModule = installed.setUpModule
DEAD_TICKET = ('{"id":"dead","project":"x","role":"r","sha":"","pid":999999,"prio":5,"created":1,"state":"run","started":1}')


class QueueCase(installed.CheckCase):
    """공용 검사 대기열. 돌린 명령은 이름을 order.log에 남긴다"""

    def setUp(self):
        super().setUp()
        self.queue_folder = self.tmp / "heavy"
        self.env.update(HERDR_HEAVY_DIR=str(self.queue_folder), HERDR_HEAVY_POLL="0.1")
        self.order_log, self.gate = self.write("order.log", ""), self.tmp / "gate"

    def queue(self, *args, **options):
        """성공해야 하는 대기열 명령의 표준 출력"""
        code, out, err = self.call("bin/herdr-queue", *args, **options)
        self.assertEqual((code, err), (0, ""), out)
        return out

    def order(self):
        return read(self.order_log).split()

    def run_shell(self, role, script, *options, **env):
        return self.start("bin/herdr-queue", "run", "--role", role, *options, "--", "bash", "-c", script, **env)

    def hold(self, role):
        """gate가 생길 때까지 자리를 쥐는 명령을 돌리고, 자리를 얻은 뒤에 돌아온다"""
        run = self.run_shell(role, "echo %s >>'%s'; %s; echo %s-end >>'%s'" % (role, self.order_log, until_exists(self.gate), role, self.order_log))
        wait_until("%s가 자리를 얻음" % role, lambda: role in self.order())
        return run

    def wait_in_line(self, role, position):
        """자리를 기다리는 명령을 넣고, 그 순번에 선 뒤에 돌아온다"""
        run = self.run_shell(role, "echo %s >>'%s'" % (role, self.order_log))
        row = r"(?m)^%d +대기 +demo/%s\b" % (position, role)
        wait_until("%s가 줄을 섬" % role, lambda: re.search(row, self.queue()) or run.process.poll() is not None)
        self.assertIsNone(run.process.poll(), "%s가 기다리지 않고 끝났다" % role)
        return run

    def release(self, *runs):
        """쥔 자리를 내놓게 하고 모두 성공으로 끝나기를 기다린다"""
        self.gate.touch()
        for run in runs:
            self.assertEqual(run.finish(), 0, run.err)


class OrderTest(QueueCase):
    """차례"""

    def test_empty(self):
        """빈 대기열"""
        self.assertEqual(self.queue("ahead"), "0\n")
        self.assertIn("대기열이 비었다", self.queue())

    def test_table(self):
        """대기열 표에 실행과 대기"""
        runs = self.hold("a"), self.wait_in_line("b", 1)
        self.assertRegex(self.queue(), r"(?m)^- +실행 +demo/a\b")
        self.assertEqual(self.queue("ahead"), "2\n")
        self.release(*runs)

    def test_one_at_a_time(self):
        """무거운 검사는 하나씩"""
        self.release(self.hold("a"), self.wait_in_line("b", 1))
        self.assertEqual(self.order(), ["a", "a-end", "b"])

    def test_other_project_does_not_wait(self):
        """다른 프로젝트의 줄이 돌거나 기다려도 기다리지 않고, 그 줄을 세지 않음"""
        runs = self.hold("a"), self.wait_in_line("b", 1)
        other = self.run_shell("a", "echo other >>'%s'; %s" % (self.order_log, until_exists(self.gate)), HERDR_PROJECT="other")
        wait_until("다른 프로젝트가 돎", lambda: "other" in self.order() or "번째로 기다린다" in other.err)
        self.assertEqual(self.order(), ["a", "other"], other.err)
        self.assertEqual(self.queue("ahead", HERDR_PROJECT="other"), "1\n")
        self.assertEqual(self.queue("ahead"), "2\n")
        self.release(*runs, other)

    def test_same_project_waits_beside_another(self):
        """다른 프로젝트의 줄이 함께 돌아도 같은 프로젝트의 줄은 차례로"""
        other = self.run_shell("a", "echo other >>'%s'; %s" % (self.order_log, until_exists(self.gate)), HERDR_PROJECT="other")
        wait_until("다른 프로젝트가 돎", lambda: "other" in self.order())
        runs = self.hold("a"), self.wait_in_line("b", 1)
        wait_until("순번을 알림", lambda: "번째로 기다린다" in runs[1].err)
        self.assertIn("1번째로 기다린다 · 앞: demo/a 실행", runs[1].err)
        self.assertNotIn("other/", runs[1].err)
        self.release(*runs, other)
        self.assertEqual(self.order(), ["other", "a", "a-end", "b"])

    def test_tells_position(self):
        """기다리는 동안 순번과 앞 검사를 알림"""
        holder, waiting = self.hold("a"), self.wait_in_line("b", 1)
        wait_until("순번을 알림", lambda: "1번째로 기다린다 · 앞: demo/a 실행" in waiting.err)
        self.release(holder, waiting)

    def test_does_not_repeat_notice(self):
        """순번과 앞 검사가 그대로면 대기 안내를 되풀이하지 않음"""
        holder, waiting = self.hold("a"), self.wait_in_line("b", 1)
        wait_until("순번을 알림", lambda: "번째로 기다린다" in waiting.err)
        time.sleep(1.5)  # 안내에 든 경과 시간(초)이 바뀔 만큼 더 기다리게 둔다
        self.release(holder, waiting)
        self.assertEqual(waiting.err.count("번째로 기다린다"), 1, waiting.err)

    def test_urgent_mark(self):
        """급함 표시"""
        runs = self.hold("h"), self.wait_in_line("n1", 1), self.wait_in_line("n2", 2)
        self.assertIn("1건을 맨 앞으로", self.queue("urgent", "n2"))
        self.assertNotIn("급함 예약", self.queue())
        self.release(*runs)

    def test_urgent_goes_first(self):
        """급한 검사가 먼저 들어온 검사를 앞지름"""
        runs = self.hold("h"), self.wait_in_line("n1", 1), self.wait_in_line("n2", 2)
        self.queue("urgent", "n2")
        self.release(*runs)
        self.assertEqual(self.order(), ["h", "h-end", "n2", "n1"])

    def test_urgent_reservation(self):
        """대기 중인 검사가 없으면 다음 검사에 급함 예약"""
        self.queue("urgent", "u1")
        self.assertIn("다음 검사 급함 예약: demo/u1\n", self.queue())

    def run_reserved(self):
        """u1의 다음 검사를 급하게 예약한 뒤 n1, u1 순으로 넣어 돌린다"""
        self.queue("urgent", "u1")
        self.release(self.hold("h"), self.wait_in_line("n1", 1), self.wait_in_line("u1", 1))

    def test_reserved_goes_first(self):
        """예약한 역할의 다음 검사는 맨 앞에 섬"""
        self.run_reserved()
        self.assertEqual(self.order(), ["h", "h-end", "u1", "n1"])

    def test_reservation_is_used_once(self):
        """예약은 한 번 쓰면 없어짐"""
        self.run_reserved()
        self.assertNotIn("급함 예약", self.queue())

    def test_dead_ticket(self):
        """죽은 프로세스의 자리는 치움"""
        ticket = self.write("heavy/tickets/dead.json", DEAD_TICKET)
        self.assertEqual(self.run_shell("c", "true").finish(), 0)
        self.assertFalse(ticket.exists())


class LimitTest(QueueCase):
    """시간 제한과 시작 가드"""

    def test_waiting_is_not_counted(self):
        """시간 제한은 실행 시간에만(대기는 세지 않음)"""
        limit, waited = 3, self.tmp / "waited"
        holder = self.hold("h")
        limited = self.run_shell("t", "sleep 0.2", "--timeout", limit, "--wait-file", waited)
        wait_until("t가 기다림", lambda: re.search(r"(?m)^1 +대기 +demo/t\b", self.queue()))
        time.sleep(limit + 1)  # 제한보다 오래 기다리게 한다
        self.release(holder, limited)
        self.assertGreaterEqual(int(read(waited)), limit)

    def test_timeout_kills_the_group(self):
        """시간 초과면 124와 함께 프로세스 묶음째 끝냄"""
        child = self.tmp / "child.pid"
        run = self.run_shell("k", "sleep 60 & echo $! >'%s'; wait" % child, "--timeout", 3)
        code = run.finish()
        pid = int(read(child))
        self.addCleanup(self.kill, pid)
        self.assertEqual(code, 124, run.err)
        self.assertIn("대기 시간은 세지 않았다", run.err)
        deadline = time.monotonic() + 10
        while self.kill(pid, 0):
            self.assertLess(time.monotonic(), deadline, "명령이 띄운 자식이 남았다")
            time.sleep(0.05)
        self.assertEqual(self.run_shell("k", "sleep 60", "--timeout", 1).finish(), 124, "가장 짧은 제한")

    def kill(self, pid, sign=signal.SIGKILL):
        try:
            os.kill(pid, sign)
            return True
        except ProcessLookupError:
            return False

    def guarded(self):
        """부하 기준이 아주 낮아 자리를 얻고도 시작하지 못하는 실행"""
        if os.getloadavg()[0] == 0:  # 한가한 Linux의 1분 부하는 정확히 0이라 어떤 기준으로도 막히지 않는다
            busy = self.spawn(sys.executable, "-c", "import time; end = time.time() + %d\nwhile time.time() < end: pass" % installed.WAIT_SECONDS)
            wait_until("1분 부하가 0보다 커짐", lambda: os.getloadavg()[0] > 0)
            busy.process.kill()
            busy.process.wait()
        run = self.run_shell("g", "true", HERDR_HEAVY_FORCE_MAX_LOAD="0.0001")
        wait_until("시작을 미룬다고 알림", lambda: "시작을 미룬다" in run.err)
        return run

    def test_start_guard(self):
        """시작 가드를 넘지 못하면 자리를 쥐고 기다림"""
        self.assertIn("1분 부하", self.guarded().err)
        self.assertRegex(self.queue(), r"(?m)^- +실행 +demo/g\b")
        # 설치된 설정(부하 기준 auto)도 읽어, 기계가 한가하면 돌고 바쁘면 미룬다
        run = self.run_shell("i", "true", HERDR_HEAVY_DIR=self.tmp / "other",
                             HERDR_HEAVY_ENV_FILE=installed.project / ".agents/harness.env")
        wait_until("설치된 설정으로 돌거나 미룸", lambda: run.process.poll() is not None or "시작을 미룬다" in run.err)
        self.assertIn(run.process.poll(), (0, None), run.err)

    def test_interrupted(self):
        """중단되면 자리를 내놓음"""
        run = self.guarded()
        run.process.send_signal(signal.SIGTERM)
        self.assertEqual(run.finish(), 128 + signal.SIGTERM)
        self.assertEqual(self.queue("ahead"), "0\n")


class MemoryLimitTest(QueueCase):
    """메모리 상한: 직접 부른 herdr-queue도 옆의 harness.env 값을 herdr-scope에 넘긴다(herdr-check를 거치지 않는 뮤테이션 등).
    herdr-scope 자리에는 받은 상한을 max에 적는 명령을 둔다"""

    def setUp(self):
        super().setUp()
        self.max = self.tmp / "max"
        shutil.copy(str(self.project / ".agents/bin/herdr-queue"), str(self.write("qm/bin/herdr-queue", "")))
        self.write("qm/bin/herdr-scope", '#!/bin/bash\necho "$2" >"%s"; shift 3; exec "$@"\n' % self.max)
        for name in "herdr-queue", "herdr-scope":
            (self.tmp / "qm/bin" / name).chmod(0o755)

    def limit(self, setting=None, **env):
        """옆의 harness.env가 그 내용일 때(None이면 파일이 없다) herdr-scope가 받은 상한"""
        if setting is not None:
            self.write("qm/harness.env", setting + "\n")
        if self.max.exists():
            self.max.unlink()
        code, _, err = self.call(self.tmp / "qm/bin/herdr-queue", "run", "--role", "m", "--", "true", **env)
        self.assertEqual(code, 0, err)
        return read(self.max).rstrip("\n")

    def test_default(self):
        """메모리 상한: 설정이 없으면 50%"""
        self.assertEqual(self.limit(), "50%")

    def test_environment(self):
        """메모리 상한: 환경 변수 값(herdr-check가 넘긴 값)"""
        self.assertEqual(self.limit(HERDR_HEAVY_MEM_MAX="3G"), "3G")

    def test_empty_environment(self):
        """메모리 상한: 빈 환경 변수는 전처럼 상한 없음(herdr-check가 넘긴 빈 값)"""
        self.assertEqual(self.limit(HERDR_HEAVY_MEM_MAX=""), "")

    def test_setting(self):
        """메모리 상한: 직접 불러도 harness.env 값"""
        self.assertEqual(self.limit("HERDR_HEAVY_MEM_MAX=4G # 고정값"), "4G")

    def test_setting_before_environment(self):
        """메모리 상한: harness.env가 환경 변수보다 앞"""
        self.assertEqual(self.limit("HERDR_HEAVY_MEM_MAX=4G # 고정값", HERDR_HEAVY_MEM_MAX="3G"), "4G")

    def test_forced(self):
        """메모리 상한: HERDR_HEAVY_FORCE_MEM_MAX가 가장 앞"""
        self.assertEqual(self.limit("HERDR_HEAVY_MEM_MAX=4G # 고정값", HERDR_HEAVY_FORCE_MEM_MAX="2G"), "2G")

    def test_percent(self):
        """메모리 상한: 퍼센트 값"""
        self.assertEqual(self.limit("HERDR_HEAVY_MEM_MAX=30%"), "30%")

    def test_command_after_value(self):
        """메모리 상한: 뒤에 명령이 붙은 값은 환경 변수로"""
        self.assertEqual(self.limit("HERDR_HEAVY_MEM_MAX=4G; export HERDR_HEAVY_MEM_MAX", HERDR_HEAVY_MEM_MAX="3G"), "3G")

    def test_zero(self):
        """메모리 상한: 0은 그대로 넘김(상한 없음)"""
        self.assertEqual(self.limit("HERDR_HEAVY_MEM_MAX=0"), "0")

    def test_shell_syntax(self):
        """메모리 상한: 셸 문법이 든 값은 herdr-check가 풀어 넘긴 환경 변수로"""
        setting = "HERDR_HEAVY_MEM_MAX=${BIG:-4G}"
        self.assertEqual(self.limit(setting, HERDR_HEAVY_MEM_MAX="4G"), "4G")
        self.assertEqual(self.limit(setting), "50%")

    def test_empty_setting(self):
        """메모리 상한: 빈 값은 없는 것으로 봄"""
        self.assertEqual(self.limit("HERDR_HEAVY_MEM_MAX="), "50%")


if __name__ == "__main__":
    unittest.main()
