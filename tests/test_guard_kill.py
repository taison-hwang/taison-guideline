"""설치된 guard-kill hook이 넓은 패턴의 kill만 막고, 대신 쓰라는 herdr-queue cancel이 자기 검사만 멈추는지 확인한다.

실행: python3 -B tests/test_guard_kill.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다).
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

import installed_project as installed

setUpModule = installed.setUpModule


class GuardKillTest(unittest.TestCase):
    """넓은 패턴 kill 막기"""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.main, cls.worktree = Path(tmp.name) / "gk-main", Path(tmp.name) / "gk-wt"
        for args in (["init", "-q", "-b", "main", str(cls.main)],
                     ["-C", str(cls.main), "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "i"],
                     ["-C", str(cls.main), "worktree", "add", "-q", str(cls.worktree), "-b", "gkwt"]):
            subprocess.run(["git", *args], check=True)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.inbox = Path(tmp.name) / "inbox"

    def run_hook(self, text, role="worker-1"):
        env = dict(os.environ, HOME=str(self.inbox.parent), HERDR_NOTIFY="0", HERDR_ROLE=role, HERDR_PROJECT="demo",
                   HERDR_HARNESS_INBOX=str(self.inbox))
        if not role:
            del env["HERDR_ROLE"]
        return subprocess.run([str(installed.project / ".agents/hooks/guard-kill.py")], input=text, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")

    def guard(self, cwd, command, **options):
        return self.run_hook(json.dumps({"tool_name": "Bash", "cwd": str(cwd), "tool_input": {"command": command}}), **options)

    def assert_quiet_pass(self, done, command=None):
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""), command)

    def reports(self):
        return list(self.inbox.glob("*")) if self.inbox.exists() else []

    def blocks(self, cwd, *commands):
        for command in commands:
            done = self.guard(cwd, command)
            self.assertEqual((done.returncode, done.stdout), (2, ""), (command, done.stderr))
            self.assertTrue(done.stderr.startswith("막음: "), done.stderr)
            self.assertNotIn("hook이 고장", done.stderr)  # 고장 나도 kill이 든 명령은 끝 코드 2로 막는다

    def passes(self, cwd, *commands):
        for command in commands:
            self.assert_quiet_pass(self.guard(cwd, command), command)

    def test_pattern_of_queue_runs(self):
        """막음: 패턴으로 대기열 실행 전체를 죽이는 pkill(실제 사고)"""
        command = 'pkill -f "herdr-queue run --role"'
        self.blocks(self.main, command)
        self.assertIn("herdr-queue cancel", self.guard(self.main, command).stderr)

    def test_pattern_in_worktree(self):
        """막음: linked worktree에서도 경로 없는 패턴"""
        self.blocks(self.worktree, 'cd app && pkill -f "make app-it"')

    def test_by_name_or_user(self):
        """막음: killall, pkill -u, pkill 이름"""
        self.blocks(self.main, "killall node", "pkill -9 -u $USER", "sleep 1; pkill chrome")

    def test_lookup_fed_to_kill(self):
        """막음: pgrep·ps 결과를 kill에 넘김"""
        self.blocks(self.main, "kill $(pgrep -f vite)", "pgrep -f vite | xargs kill -9",
                    'ps aux | grep vite | awk "{print \\$2}" | xargs kill')

    def test_main_checkout_path(self):
        """막음: 메인 체크아웃 경로로 좁혀도(세션의 명령줄에 들어 있다)"""
        self.blocks(self.main, 'pkill -f "%s/frontend"' % self.main, 'pkill -f "%s"' % self.main)

    def test_worktree_top_path(self):
        """막음: worktree 최상위 경로만(자기 세션 명령줄에도 맞는다)"""
        self.blocks(self.worktree, 'pkill -f "%s"' % self.worktree)

    def test_kill_by_pid(self):
        """통과: PID로 죽이는 kill"""
        self.passes(self.main, "kill 12345", "sleep 100 & kill -9 $!", "kill -TERM $pid; wait $pid")

    def test_narrowed_to_worktree(self):
        """통과: 자기 worktree 경로로 좁힌 pkill·pgrep"""
        self.passes(self.worktree, 'pkill -f "%s/node_modules/.bin/vite"' % self.worktree, 'pkill -f "$PWD/app/build"',
                    'kill $(pgrep -f "%s/server")' % self.worktree)

    def test_children_and_plain_text(self):
        """통과: pkill -P <PID>(그 PID의 자식만)와 명령 안의 글자"""
        self.passes(self.main, "pkill -P 4242", 'git commit -m "pkill -f x 금지"', "grep -n pkill README.md", "echo killall")

    def test_quotes_and_heredoc(self):
        """통과: 따옴표·heredoc 안의 글자(커밋 메시지, 검색어)"""
        self.passes(self.main, 'git commit -m "stop; pkill -f vite"', 'grep -rn "kill $(pgrep" docs/',
                    "git commit -F - <<EOF\npkill -f x\nEOF")

    def test_wrapped(self):
        """막음: 래퍼·sh -c·kill -1·for 루프 우회"""
        self.blocks(self.main, "timeout 5 pkill -f vite", "bash -c 'pkill -f vite'", "kill -9 -1",
                    "for p in $(pgrep vite); do kill $p; done")

    def test_without_role(self):
        """역할이 없는 세션에는 적용하지 않음"""
        self.assert_quiet_pass(self.guard(self.main, "pkill -f x", role=""))

    def test_without_command(self):
        """Bash가 아니면(명령 없음) 보고 없이 넘어감"""
        self.assert_quiet_pass(self.run_hook("{}\n"))
        self.assertEqual(self.reports(), [])

    def assert_reported(self):
        reports = self.reports()
        self.assertEqual(len(reports), 1, reports)
        self.assertRegex(reports[0].name, r"^demo-guard-kill-.*\.md$")
        text = reports[0].read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^# 하네스 고장: guard-kill")
        self.assertIn("not json", text)

    def test_unreadable_input_without_kill(self):
        """고장(입력을 못 읽음): 하네스 보고함에 남기고 kill 없는 명령은 통과"""
        self.assert_quiet_pass(self.run_hook("not json\n"))
        self.assert_reported()

    def test_unreadable_input_with_kill(self):
        """고장(입력을 못 읽음): kill이 든 명령은 막고 보고함을 알려 줌"""
        done = self.run_hook("not json; pkill -f vite\n")
        self.assertEqual((done.returncode, done.stdout), (2, ""), done.stderr)
        self.assertIn("guard-kill hook이 고장", done.stderr)
        self.assertIn("하네스 보고함", done.stderr)

    def assert_registered(self, config, matcher):
        entries = json.loads((installed.project / config).read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
        commands = [hook["command"] for entry in entries if entry.get("matcher") == matcher for hook in entry["hooks"]]
        self.assertTrue([c for c in commands if c.endswith("guard-kill.py")], commands)

    def test_registered_in_claude(self):
        """hook 설정: Claude Bash 사전 hook"""
        self.assert_registered(".claude/settings.json", "Bash")

    def test_registered_in_codex(self):
        """hook 설정: Codex Bash 사전 hook"""
        self.assert_registered(".codex/hooks.json", "^Bash$")


def running(pid):
    """그 프로세스가 아직 도는가. 부모를 잃고 거둬지기를 기다리는 좀비는 끝난 것으로 본다"""
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], stdout=subprocess.PIPE, encoding="utf-8").stdout.strip()
    return bool(state) and not state.startswith("Z")


class QueueCancelTest(unittest.TestCase):
    """넓은 패턴 kill 막기: herdr-queue cancel은 부른 세션의 프로젝트·역할 표만 멈춘다"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        # 기계의 메모리·부하 가드에 걸리면 자리를 얻은 명령이 시작하지 않는다
        self.env = dict(os.environ, HERDR_HEAVY_DIR=str(self.folder / "heavy"), HERDR_HEAVY_POLL="0.1", HERDR_PROJECT="demo",
                        HERDR_SCOPE="0", HERDR_HEAVY_FORCE_SLOTS="1", HERDR_HEAVY_FORCE_MIN_MEM_GB="0",
                        HERDR_HEAVY_FORCE_MAX_LOAD="0")
        self.env.pop("HERDR_ROLE", None)

    def command(self, *args):
        return [str(installed.project / ".agents/bin/herdr-queue"), *args]

    def queue(self, *args, **env):
        merged = {k: v for k, v in dict(self.env, **env).items() if v is not None}
        return subprocess.run(self.command(*args), env=merged, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")

    def wait_until(self, condition, what):
        deadline = time.monotonic() + 20
        while not condition():
            self.assertLess(time.monotonic(), deadline, what)
            time.sleep(0.05)

    def tickets(self):
        """대기열 표의 (상태, 프로젝트/역할, SHA)"""
        done = self.queue()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        rows = [line.split() for line in done.stdout.splitlines()]
        return [tuple(row[1:4]) for row in rows if row[1:2] in (["실행"], ["대기"])]

    def start(self, state, project, role, sha):
        """sleep 30을 대기열에 넣고 그 상태로 표에 오를 때까지 기다린다. 도는 sleep의 PID는 <SHA>.pid에 적힌다"""
        choose = [] if project == "demo" else ["--project", project]
        run = subprocess.Popen(self.command("run", *choose, "--role", role, "--sha", sha, "--", "sh", "-c",
                                            'echo $$ >"$0.tmp"; mv "$0.tmp" "$0"; exec sleep 30', str(self.folder / (sha + ".pid"))),
                               env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(run.wait)
        self.addCleanup(run.terminate)
        self.wait_until(lambda: (state, project + "/" + role, sha) in self.tickets(), "%s 표가 %s로 오르지 않았다" % (sha, state))
        return run

    def start_all(self):
        """ra의 실행 하나와 대기 하나 사이에 다른 프로젝트의 ra와 같은 프로젝트의 rb를 끼운다"""
        mine = self.start("실행", "demo", "ra", "aaa")
        others = [self.start("대기", "other", "ra", "bbb"), self.start("대기", "demo", "rb", "ccc")]
        return [mine, self.start("대기", "demo", "ra", "ddd")], others

    def cancel(self):
        done = self.queue("cancel", HERDR_ROLE="ra")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout

    def test_only_own_tickets(self):
        """cancel: 부른 세션의 프로젝트·역할 표(실행과 대기)만 멈춘다"""
        mine, others = self.start_all()
        out = self.cancel()
        self.assertRegex(out, r"(?m)^취소: demo/ra aaa \(실행")
        self.assertRegex(out, r"(?m)^취소: demo/ra ddd \(대기")
        self.assertEqual([run.wait(timeout=10) for run in mine], [143, 143])
        self.assertEqual([run.poll() for run in others], [None, None])

    def test_child_of_cancelled_run(self):
        """cancel: 멈춘 실행의 자식(명령)도 함께 끝나고 다른 역할·프로젝트의 표는 그대로"""
        self.start_all()
        started = self.folder / "aaa.pid"
        self.wait_until(started.exists, "명령이 시작하지 않았다")
        child = int(started.read_text())
        self.assertTrue(running(child))
        self.cancel()
        self.wait_until(lambda: not running(child), "멈춘 실행의 명령이 아직 돈다")
        self.assertLessEqual({("other/ra", "bbb"), ("demo/rb", "ccc")}, {ticket[1:] for ticket in self.tickets()})

    def test_nothing_to_cancel(self):
        """cancel: 취소할 것이 없으면 그렇게 알림"""
        self.assertEqual(self.queue("run", "--role", "rb", "--", "true").returncode, 0)  # 대기열을 쓴 적은 있다
        self.assertEqual(self.cancel(), "취소할 검사가 없다: demo/ra\n")

    def test_unknown_session(self):
        """cancel: 프로젝트·역할을 모르는 세션은 거부"""
        done = self.queue("cancel", HERDR_PROJECT=None)
        self.assertEqual((done.returncode, done.stdout), (1, ""), done.stderr)
        self.assertIn("취소할 대상을 정할 수 없다", done.stderr)


if __name__ == "__main__":
    unittest.main()
