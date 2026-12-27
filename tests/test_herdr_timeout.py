"""timeout 명령이 없는 기계에서도 설치된 herdr-timeout이 시간 제한을 걸고, 그것을 쓰는 빠른 검사와 알림이 도는지 확인한다.

실행: python3 -B tests/test_herdr_timeout.py
시험마다 자기 임시 폴더에 깐 프로젝트를 쓴다. PATH에서 timeout과 실제 알림 명령(herdr, notify-send)을 가린다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import os
import signal
import subprocess
import sys
import time
import unittest

import installed_project as installed
from installed_project import isolated_env, lines, path_without, read, set_setting


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class HerdrTimeoutTest(installed.HarnessCase):
    """timeout 명령이 없는 기계의 시간 제한(herdr-timeout)"""

    def setUp(self):
        super().setUp()
        self.project = self.installed()
        self.env = isolated_env(self.tmp / "home", PATH=path_without(self.tmp / "masked", "timeout", "gtimeout", "herdr", "notify-send"))

    def run_tool(self, name, *args, **env):
        """끝난 명령과 걸린 시간(초)"""
        began = time.monotonic()
        done = subprocess.run([str(self.project / ".agents/bin" / name), *args], cwd=str(self.project), env=dict(self.env, **env),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
        return done, time.monotonic() - began

    def test_kills_whole_group(self):
        """herdr-timeout: 제한을 넘으면 묶음째 끊고 끝 코드 124"""
        pids = self.tmp / "pids"
        done, took = self.run_tool("herdr-timeout", "1", "/bin/sh", "-c",
                                   'sleep 5 >/dev/null 2>&1 & echo $! $$ >"%s"; sleep 6; exit 0' % pids)
        self.assertEqual(done.returncode, 124, done.stderr)
        self.assertGreaterEqual(took, 1)
        self.assertLess(took, 4)
        group = [int(pid) for pid in read(pids).split()]
        self.assertEqual(len(group), 2)
        self.assertEqual([pid for pid in group if alive(pid)], [])

    def test_exit_code_within_limit(self):
        """herdr-timeout: 제한 안에 끝나면 명령의 끝 코드"""
        done, _ = self.run_tool("herdr-timeout", "5", "/bin/sh", "-c", "exit 3")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (3, "", ""))

    def python_startup(self, source):
        (self.tmp / "sitecustomize.py").write_text(source, encoding="utf-8")
        return {"PYTHONPATH": str(self.tmp), "PYTHONDONTWRITEBYTECODE": "1"}

    def test_setpgid_eperm_when_already_leader(self):
        """herdr-timeout: 이미 묶음의 우두머리면 setpgid의 EPERM 뒤에도 명령 실행"""
        env = self.python_startup("""
import errno
import os

setpgid = os.setpgid
def setpgid_with_eperm(pid, pgid):
    setpgid(pid, pgid)
    if pid == pgid == 0:
        raise PermissionError(errno.EPERM, os.strerror(errno.EPERM))
os.setpgid = setpgid_with_eperm
""")
        done, _ = self.run_tool("herdr-timeout", "5", sys.executable, "-S", "-c",
                                "import os; print(os.getpid() == os.getpgrp())", **env)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "True\n", ""))

    def test_forwards_signals_received_at_fork(self):
        """herdr-timeout: fork에서 돌아온 직후 받은 TERM·INT·HUP도 명령에 전달"""
        startup = """
import os
import signal

sent = %d
signal.pthread_sigmask(signal.SIG_SETMASK, [])
signal.signal(sent, signal.SIG_DFL)  # 뒤에서 도는 시험은 INT를 무시한 채 시작한다
fork = os.fork
def fork_and_signal():
    pid = fork()
    if pid:
        os.kill(os.getpid(), sent)
    return pid
os.fork = fork_and_signal
"""
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            with self.subTest(sig=sig.name):
                env = dict(self.env, **self.python_startup(startup % sig))
                tool = self.project / ".agents/bin/herdr-timeout"
                with subprocess.Popen([str(tool), "5", "/bin/cat"], cwd=str(self.project), env=env,
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as run:
                    self.assertEqual(run.wait(timeout=10), 128 + sig)
                    self.assertEqual(run.communicate(timeout=5), (b"", b""))

    def test_command_inherits_ignored_signals(self):
        """herdr-timeout: 호출자가 무시한 INT·HUP은 명령도 무시함"""
        startup = """
import signal

signal.pthread_sigmask(signal.SIG_SETMASK, [])
signal.signal(%d, signal.SIG_IGN)
"""
        for sig in (signal.SIGINT, signal.SIGHUP):
            with self.subTest(sig=sig.name):
                done, _ = self.run_tool("herdr-timeout", "5", "/bin/sh", "-c", "kill -%d $$; exit 42" % sig,
                                        **self.python_startup(startup % sig))
                self.assertEqual(done.returncode, 42, done.stderr)

    def test_command_inherits_unblocked_default_signals(self):
        """herdr-timeout: 기본 TERM·INT·HUP에 전달 처리기나 마스크가 남지 않음"""
        startup = """
import signal

signal.pthread_sigmask(signal.SIG_SETMASK, [])
for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
    signal.signal(sig, signal.SIG_DFL)
"""
        env = self.python_startup(startup)
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            with self.subTest(sig=sig.name):
                done, _ = self.run_tool("herdr-timeout", "5", "/bin/sh", "-c", "kill -%d $$; exit 42" % sig, **env)
                self.assertEqual(done.returncode, 128 + sig, done.stderr)

        # exec가 처리기를 지우기 직전에도 자식 쪽 TERM은 기본 동작을 해야 한다.
        env = self.python_startup(startup + """
import os

execvp = os.execvp
def execvp_after_term(file, args):
    # 처리기가 남았을 때 TERM을 같은 묶음에 반복해서 보내는 것을 막는다.
    os.killpg = lambda *_: None
    os.kill(os.getpid(), signal.SIGTERM)
    execvp(file, args)
os.execvp = execvp_after_term
""")
        done, _ = self.run_tool("herdr-timeout", "5", "/bin/true", **env)
        self.assertEqual(done.returncode, 128 + signal.SIGTERM, done.stderr)

    def test_command_inherits_signal_mask(self):
        """herdr-timeout: 호출자가 막은 TERM·USR2는 명령에서도 막혀 있음"""
        env = self.python_startup("""
import signal

signal.pthread_sigmask(signal.SIG_SETMASK, {signal.SIGTERM, signal.SIGUSR2})
""")
        command = """
import signal

assert signal.pthread_sigmask(signal.SIG_BLOCK, []) == {signal.SIGTERM, signal.SIGUSR2}
"""
        done, _ = self.run_tool("herdr-timeout", "5", sys.executable, "-S", "-c", command, **env)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_command_starts_with_default_sigpipe(self):
        """herdr-timeout: Python이 무시한 PIPE는 명령에서 기본 동작으로 돌아옴"""
        done, _ = self.run_tool("herdr-timeout", "5", "/bin/sh", "-c", "kill -PIPE $$; exit 42")
        self.assertEqual(done.returncode, 128 + signal.SIGPIPE, done.stderr)

    def test_quick_check_is_limited(self):
        """timeout 명령이 없어도 HERDR_CHECK_TIMEOUT이 빠른 파일 검사에 걸려 실패"""
        changed = str(self.write("demo/tt.txt", "x\n"))
        set_setting(self.project, "HERDR_CHECK_TIMEOUT", "1")
        set_setting(self.project, "HERDR_CHECK_FILE_CMD", "true")
        done, _ = self.run_tool("herdr-check", "--files", changed)  # 새로 깐 명령의 느린 첫 실행(macOS)을 아래에서 재지 않는다
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        set_setting(self.project, "HERDR_CHECK_FILE_CMD", '"sleep 4; true"')
        done, took = self.run_tool("herdr-check", "--files", changed)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("빠른 검사 실패: sleep 4; true", done.stderr)
        self.assertGreaterEqual(took, 1)
        self.assertLess(took, 4)

    def test_notify_command(self):
        """timeout 명령이 없어도 HERDR_NOTIFY_CMD 알림이 나가고 끝 코드 0"""
        pushed = self.tmp / "push.log"
        set_setting(self.project, "HERDR_NOTIFY_CMD", "'printf \"%%s\\n\" \"$HERDR_NOTIFY_TITLE\" >>\"%s\"'" % pushed)
        done, _ = self.run_tool("herdr-notify", "승인", "본문", HERDR_TESTING="0", HERDR_NOTIFY="1", HERDR_PROJECT="demo")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "알림: cmd\n", ""))
        self.assertEqual(lines(pushed), ["[demo] 승인", ""])
        record = lines(self.tmp / "home/.claude/herdr/handoff/demo/notify.log")
        self.assertEqual([line.split("\t")[1:] for line in record], [["cmd", "[demo] 승인", "본문"], []])


if __name__ == "__main__":
    unittest.main()
