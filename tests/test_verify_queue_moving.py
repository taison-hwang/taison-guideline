"""설치된 herdr-verify·verify-agent.py가 대기열이 움직이는 동안은 검증을 끊지 않고, 멈춘 채 상한을 넘으면 끊는지 확인한다.

실행: python3 -B tests/test_verify_queue_moving.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import os
from pathlib import Path
import signal
import subprocess
import time
import unittest

import installed_project as installed
from installed_project import fake, read

setUpModule = installed.setUpModule
OVER_WAIT = "대기열 대기가 상한 HERDR_VERIFY_WAIT_MAX=%d초를 넘었다"


class LineCase(installed.TimedVerifyCase):
    def line_up(self, *seconds):
        """앞사람이 자리를 쥐고 그 뒤에 나머지가 차례로 선다. 저마다 그만큼(초) 돈다"""
        runs = [self.hold_queue(seconds[0])]
        for n, length in enumerate(seconds[1:], 2):
            runs.append(self.start("bin/herdr-queue", "run", "--role", "other-%d" % n, "--", "sleep", length))
            self.give(5, lambda: len(self.tickets()) == n)
            self.by_then(len(self.tickets()) == n, "5초 안에 %d번째 줄이 섬" % n)
        return runs

    def tickets(self):
        return list((self.tmp / "heavy-verify").glob("tickets/*.json"))

    def stop(self, runs):
        for run in runs:
            if run.process.poll() is None:
                run.process.terminate()
            run.finish()


class HeadlessTest(LineCase):
    """헤드리스 검증 세션(codex exec)"""

    def test_moving(self):
        """독립 검증: 앞 줄이 차례로 끝나는 동안은 대기 합계가 대기 상한(6초)과 실행+대기 상한(10초)을 넘어도 끊지 않고 PASS"""
        self.limits(4, wait=6, poll=0.5)
        self.change("QUEUE")
        runs = self.line_up(3.5, 3.5, 3.5, 3.5)
        began = time.monotonic()
        code, out, err = self.judge("V-90")
        took = time.monotonic() - began
        self.stop(runs)
        self.assertEqual(code, 0, out + err)
        self.assertGreater(took, 10)
        self.assertEqual(self.status("V-90"), "PASS")

    def test_stuck_after_moving(self):
        """독립 검증: 움직이던 대기열이 멈춘 채 대기 상한(3초)을 넘으면 끊고 ERROR(대기 상한), 대기열 줄도 정리"""
        self.limits(20, wait=3, poll=0.5)
        self.change("QUEUE")
        runs = self.line_up(2.5, 30)
        began = time.monotonic()
        code, out, err = self.judge("V-91")
        took = time.monotonic() - began
        waiting = [json.loads(read(path))["role"] for path in self.tickets()]
        self.stop(runs)
        self.assertEqual(code, 6, out + err)
        self.assertLess(took, 20)
        self.assertEqual(waiting, ["other-2"])
        self.assertIn(OVER_WAIT % 3, self.last_record("V-91"))
        self.assertEqual(self.status("V-91"), "NONE")

    def test_requeued(self):
        """독립 검증: 멈춘 대기열에 줄을 다시 넣어 가며 기다려도 대기 상한(3초)에서 끊김(다시 넣은 것은 움직임이 아님)"""
        self.limits(15, wait=3, poll=0.5)
        self.change("PASS")
        fake("codex-requeueing", self.tmp / "requeue/codex", DIR=self.agent, PROJECT=self.project)
        runs = self.line_up(12)
        code, out, err = self.judge("V-92", PATH="%s:%s" % (self.tmp / "requeue", self.env["PATH"]))
        self.stop(runs)
        self.assertEqual(code, 6, out + err)
        self.assertIn(OVER_WAIT % 3, self.last_record("V-92"))

    def own_queue(self, task, first=":"):
        """멈춘 대기열에서 기다리며 따로 둔 대기열을 돌리는 검증자의 (끝 코드, 걸린 초, 기록). first는 검증자가 처음 하는 일이다"""
        self.change("PASS")
        fake("codex-own-queue", self.tmp / task / "codex", DIR=self.agent, PROJECT=self.project, FIRST=first)
        runs = self.line_up(40)
        began = time.monotonic()
        code, _, _ = self.judge(task, PATH="%s:%s" % (self.tmp / task, self.env["PATH"]))
        took = time.monotonic() - began
        self.stop(runs)
        return code, took, self.last_record(task)

    def test_own_queue(self):
        """독립 검증: 따로 둔 대기열에 줄이 드나들어도 진짜 대기열이 멈춘 채 대기 상한(3초)을 넘으면 끊고 ERROR"""
        self.limits(20, wait=3, poll=0.5)
        code, took, record = self.own_queue("V-100")
        self.assertEqual(code, 6, record)
        self.assertLess(took, 7)
        self.assertIn(OVER_WAIT % 3, record)
        self.assertEqual(self.status("V-100"), "NONE")

    def test_own_queue_unmarked(self):
        """독립 검증: 대기 기록이 어느 대기열 것인지 적은 파일이 없어지면 움직임을 믿지 않고 대기 상한(3초)에서 끊음"""
        self.limits(20, wait=3, poll=0.5)
        code, took, record = self.own_queue("V-101", 'rm -f "$HERDR_QUEUE_WAIT_DIR/.queue"')
        self.assertEqual(code, 6, record)
        self.assertLess(took, 7)
        self.assertIn(OVER_WAIT % 3, record)

    def test_own_queue_mismarked(self):
        """독립 검증: 그 파일이 깨지면 대기를 적지 않아 실행 시간 제한(5초)에서 끊음"""
        self.limits(5, wait=30, poll=0.5)
        code, took, record = self.own_queue("V-102", 'printf "\\377\\0" >"$HERDR_QUEUE_WAIT_DIR/.queue"')
        self.assertEqual(code, 6, record)
        self.assertLess(took, 9)
        self.assertIn("실행 시간 제한 HERDR_VERIFY_TIMEOUT=5초를 넘었다", record)

    def test_lost_watchdog(self):
        """독립 검증: 상한을 재는 감시 프로세스가 KILL로 죽으면 검증 세션을 끝내고, 먼저 써 둔 PASS도 채택하지 않고 ERROR"""
        self.lose_watchdog("V-93", signal.SIGKILL)

    def test_terminated_watchdog(self):
        """독립 검증: 감시 프로세스만 TERM으로 끝나도 검증 세션을 끝내고, 먼저 써 둔 PASS도 채택하지 않고 ERROR"""
        self.lose_watchdog("V-99", signal.SIGTERM)

    def lose_watchdog(self, task, sig):
        self.limits(60, poll=0.5)
        self.change("EARLY")
        run = self.judging(task)
        self.give(5, lambda: self.sleeping("97.3"))
        self.by_then(self.sleeping("97.3"), "5초 안에 검증 도구가 실행 중")
        listed = subprocess.run(["ps", "-axww", "-o", "pid=,ppid=,args="], stdout=subprocess.PIPE, encoding="utf-8", errors="replace", check=True)
        rows = [line.split(None, 2) for line in listed.stdout.splitlines()]
        forks = sorted(int(pid) for pid, parent, *command in rows if int(parent) == run.process.pid and "herdr-verify" in "".join(command))
        self.assertEqual(len(forks), 2)
        os.kill(forks[1], sig)  # 먼저 뜨는 것이 실행기, 다음이 감시 프로세스다
        began = time.monotonic()
        self.assertEqual(run.finish(), 6, run.out + run.err)
        self.assertLess(time.monotonic() - began, 20)
        self.assertEqual(self.sleeping("97.3"), [])
        self.assertIn("감시 프로세스가 죽어", self.last_record(task))
        self.assertEqual(self.status(task), "NONE")

    def test_stubborn_cancelled(self):
        """독립 검증: TERM을 무시하는 검증도 취소하면 30초 뒤 묶음째 KILL하고 143"""
        self.limits(80, poll=0.5)
        self.change("STUBBORN")
        run = self.judging("V-98")
        self.give(5, lambda: self.sleeping("90.07"))
        self.by_then(self.sleeping("90.07"), "5초 안에 검증 도구가 실행 중")
        began = time.monotonic()
        run.process.terminate()
        self.assertEqual(run.finish(), 143, run.out + run.err)
        self.assertLess(time.monotonic() - began, 50)
        self.assertEqual(self.sleeping("90.07"), [])


class AgentTest(LineCase, installed.FellBackCase):
    """내장 Agent 요청. 에이전트가 검증 worktree에서 대기열 명령을 돌린다"""
    EARLIER = ()

    def setUp(self):
        super().setUp()
        self.settings(HERDR_VERIFIER_TOOL="claude")

    def started(self, task, left):
        """안내대로 Agent를 부른 요청의 (ID, 검증 worktree). 남은 수명은 left초다"""
        self.commit(self.work, {task + ".txt": "x\n"})
        rid, _ = self.requested(task)
        self.agent_called(rid, "toolu_" + task)
        req = self.request(rid)
        req["created"] = int(time.time()) - req["max_age"] + left
        self.request_file(rid).write_text(json.dumps(req, ensure_ascii=False), encoding="utf-8")
        return rid, Path(req["wt"])

    def queued_by_agent(self, folder):
        """에이전트가 Bash로 넣은 대기열 명령. 에이전트의 환경에는 HERDR_QUEUE_WAIT_DIR이 없다"""
        self.assertNotIn("HERDR_QUEUE_WAIT_DIR", self.env)
        return self.start("bin/herdr-queue", "run", "--role", "worker-13-verify", "--", "true", cwd=folder)

    def test_moving(self):
        """[S-D] 내장 Agent: 대기열이 움직이는 동안 기다린 시간은 요청 수명에서 빼, 수명(6초)보다 오래 기다린 판정도 PASS"""
        runs = self.line_up(3, 3, 3, 3)
        rid, folder = self.started("V-94", 6)
        self.assertEqual(self.queued_by_agent(folder).finish(), 0)
        self.stop(runs)
        self.assertGreater(time.time(), sum(self.request(rid)[key] for key in ("created", "max_age")))
        self.assertIsNone(self.agent_stopped(rid, "toolu_V-94", "판정: PASS"))
        self.assertEqual([row[7] for row in self.verdicts("V-94")], ["PASS"])
        self.assertEqual(self.status("V-94"), "PASS")
        self.assertFalse(folder.exists())

    def test_moving_asked_again(self):
        """[S-E·S-J] 내장 Agent: 대기열이 움직여 늘어난 수명 안이면 다시 불러도, --probe와 herdr-clean이 봐도 살아 있는 요청"""
        runs = self.line_up(3, 3, 3, 30)
        rid, folder = self.started("V-95", 5)
        waiter = self.queued_by_agent(folder)
        self.pause(7)
        self.settings(HERDR_VERIFIER_TOOL="codex")
        self.assertEqual(self.judge("V-95", "--probe")[1], "agent\n")
        self.settings(HERDR_VERIFIER_TOOL="claude")
        code, out, err = self.judge("V-95")
        reclaim = self.spawn("python3", self.project / ".agents/hooks/verify-agent.py", "reclaim", self.request_file(rid), cwd=self.work)
        self.assertEqual((reclaim.finish(), reclaim.out), (0, "KEEP\n"))
        self.stop([waiter] + runs)
        self.assertEqual(code, 8, out + err)
        self.assertIn("이미 돌고 있다", out)
        self.assertEqual(self.request(rid)["status"], "running")

    def test_stuck(self):
        """[S-D] 내장 Agent: 멈춘 대기열에서 요청 수명을 넘기면 지금처럼 판정을 채택하지 않고 ERROR"""
        runs = self.line_up(30)
        rid, folder = self.started("V-96", 3)
        waiter = self.queued_by_agent(folder)
        self.pause(4)
        self.stop([waiter] + runs)
        self.assertIsNone(self.agent_stopped(rid, "toolu_V-96", "판정: PASS"))
        self.assertEqual([row[7] for row in self.verdicts("V-96")], ["ERROR"])
        self.assertIn("요청 수명", read(Path(self.request(rid)["record"])))

    def test_stuck_with_own_queue(self):
        """[S-D] 내장 Agent: 검증자가 임시 폴더에 따로 둔 대기열을 돌려도 멈춘 대기열의 요청 수명은 늘지 않아 ERROR"""
        runs = self.line_up(30)
        rid, folder = self.started("V-89", 4)
        waiter = self.queued_by_agent(folder)
        inner = folder / ".herdr-tmp"
        inner.mkdir(exist_ok=True)
        for n in range(4):
            runs.append(self.start("bin/herdr-queue", "run", "--role", "inner-%d" % n, "--", "sleep", 1.5, cwd=inner, HERDR_HEAVY_DIR=inner / "heavy"))
        self.pause(6)
        self.stop([waiter] + runs)
        self.assertIsNone(self.agent_stopped(rid, "toolu_V-89", "판정: PASS"))
        self.assertEqual([row[7] for row in self.verdicts("V-89")], ["ERROR"])

    def test_told(self):
        """내장 Agent: 움직이는 대기열의 대기는 시간 한도에 세지 않는다고 검증자에게 알림"""
        self.commit(self.work, {"told.txt": "x\n"})
        rid, _ = self.requested("V-97")
        self.assertIn("대기열이 움직이는 동안의 대기는 한도에 세지 않는다", self.request(rid)["prompt"])


if __name__ == "__main__":
    unittest.main()
