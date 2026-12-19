"""herdr-timeout·herdr-detach가 부르는 쪽과 맺은 계약: 끝 코드, 프로세스 묶음, 신호, 출력 파일."""

import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time
import unittest


BIN = Path(__file__).resolve().parents[1] / "core/bin"
TIMEOUT = str(BIN / "herdr-timeout")
DETACH = str(BIN / "herdr-detach")


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def wait_until(cond, secs=5.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return cond()


class TmpCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def pid_from(self, name):
        path = self.tmp / name
        self.assertTrue(wait_until(lambda: path.exists() and path.read_text().strip()), "%s가 쓰이지 않았다" % name)
        return int(path.read_text().split()[0])


    def script_without_shebang(self):
        path = self.tmp / "no-shebang"
        path.write_text('echo "ran $*"\n')
        path.chmod(0o755)
        return str(path)


class TimeoutTest(TmpCase):
    def run_tool(self, *args, **kw):
        return subprocess.run([TIMEOUT, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, **kw)

    def test_인자가_모자라거나_제한이_숫자가_아니면_사용법을_내고_2(self):
        for args in ([], ["5"], ["abc", "true"], ["1.5", "true"], ["-1", "true"], ["5x", "true"]):
            p = self.run_tool(*args)
            self.assertEqual(p.returncode, 2, args)
            self.assertEqual(p.stderr, "사용법: herdr-timeout <초>[s|m|h|d] <명령> [인자...]\n", args)
            self.assertEqual(p.stdout, "", args)

    def test_제한_안에_끝나면_명령의_끝_코드와_출력을_그대로_낸다(self):
        p = self.run_tool("5", "/bin/sh", "-c", "echo out; echo err >&2; exit 3")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (3, "out\n", "err\n"))

    def test_단위를_붙인_제한도_받고_0은_제한_없이_돈다(self):
        for limit in ("5s", "1m", "1h", "1d", "0", "0s"):
            self.assertEqual(self.run_tool(limit, "/bin/sh", "-c", "sleep 0.3; exit 7").returncode, 7, limit)

    def test_명령이_신호로_죽으면_128에_신호_번호를_더한다(self):
        self.assertEqual(self.run_tool("5", "/bin/sh", "-c", "kill -TERM $$").returncode, 128 + signal.SIGTERM)
        self.assertEqual(self.run_tool("5", "/bin/sh", "-c", "kill -KILL $$").returncode, 128 + signal.SIGKILL)

    def test_실행하지_못하면_127(self):
        p = self.run_tool("5", str(self.tmp / "없는-명령"))
        self.assertEqual(p.returncode, 127)
        self.assertIn("실행하지 못했다: %s: " % (self.tmp / "없는-명령"), p.stderr)

    def test_샤뱅이_없는_실행_파일은_sh로_돌린다(self):
        p = self.run_tool("5", self.script_without_shebang(), "a", "b")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "ran a b\n", ""))

    def test_빈_명령_이름도_127(self):
        p = self.run_tool("5", "")
        self.assertEqual((p.returncode, p.stderr), (127, "실행하지 못했다: : No such file or directory\n"))

    def test_제한_끝의_줄바꿈_하나는_받는다(self):
        self.assertEqual(self.run_tool("5\n", "true").returncode, 0)

    def test_명령은_PATH에서_찾는다(self):
        self.assertEqual(self.run_tool("5", "sh", "-c", "exit 4").returncode, 4)

    def test_제한을_넘으면_묶음째_끊고_124(self):
        pidfile = self.tmp / "bg.pid"
        t0 = time.monotonic()
        p = self.run_tool("1", "/bin/sh", "-c", "sleep 30 & echo $! >%s; sleep 30; exit 0" % pidfile)
        self.assertEqual(p.returncode, 124)
        self.assertLess(time.monotonic() - t0, 4)
        self.assertTrue(wait_until(lambda: not alive(self.pid_from("bg.pid"))), "묶음의 뒤 프로세스가 남았다")

    def test_제한보다_일찍_끊지_않는다(self):
        # 초 단위 시계로 재면 초가 바뀌는 순간 제한이 찬 것으로 보여, 초의 뒤쪽에서 시작한 명령이 일찍 끊긴다
        time.sleep((1.5 - time.time() % 1) % 1)
        self.assertEqual(self.run_tool("1", "/bin/sh", "-c", "sleep 0.8; exit 7").returncode, 7)

    def test_TERM을_무시하는_명령은_5초_뒤_KILL로_끊는다(self):
        t0 = time.monotonic()
        p = self.run_tool("1", "/bin/sh", "-c", "trap '' TERM; echo $$ >%s; sleep 30 & wait; sleep 30" % (self.tmp / "sh.pid"))
        took = time.monotonic() - t0
        self.assertEqual(p.returncode, 124)
        self.assertGreaterEqual(took, 5.0)
        self.assertLess(took, 9)
        self.assertTrue(wait_until(lambda: not alive(self.pid_from("sh.pid"))))

    def test_명령은_자기_프로세스_묶음의_우두머리로_돈다(self):
        p = self.run_tool("5", "/bin/sh", "-c", "ps -o pgid= -p $$; echo $$")
        pgid, pid = p.stdout.split()
        self.assertEqual(pgid, pid)

    def test_받은_신호를_묶음에_넘기고_명령의_끝_코드로_끝난다(self):
        # 셸은 & 자식의 INT를 무시하게 띄우므로, 묶음에 간 INT를 받는지 보려면 무시를 푼 명령이 필요하다
        holder = ("import signal, subprocess, sys\n"
                  "signal.signal(signal.SIGINT, signal.SIG_DFL)\n"
                  "p = subprocess.Popen(['sleep', '30'])\n"
                  "open(sys.argv[1], 'w').write(str(p.pid))\n"
                  "p.wait()\n")
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            pidfile = self.tmp / ("fwd-%d.pid" % sig)
            tool = subprocess.Popen([TIMEOUT, "30", "python3", "-c", holder, str(pidfile)])
            bg = self.pid_from(pidfile.name)
            tool.send_signal(sig)
            self.assertEqual(tool.wait(timeout=5), 128 + sig)
            self.assertTrue(wait_until(lambda: not alive(bg)), "신호 %d가 묶음에 닿지 않았다" % sig)

    def test_명령은_표준_입력을_그대로_받는다(self):
        p = self.run_tool("5", "cat", input="글\n")
        self.assertEqual((p.returncode, p.stdout), (0, "글\n"))


class DetachTest(TmpCase):
    def detach(self, *args, **kw):
        return subprocess.run([DETACH, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, **kw)

    def test_인자가_모자라면_사용법을_내고_2(self):
        for args in ([], ["x"], ["--append"], ["--append", "x"]):
            p = self.detach(*args)
            self.assertEqual((p.returncode, p.stdout), (2, ""), args)
            self.assertEqual(p.stderr, "사용법: herdr-detach [--append] <출력 파일> <명령> [인자...]\n", args)
        self.assertFalse((self.tmp / "x").exists())

    def test_출력_파일을_열지_못하면_띄우지_않고_1(self):
        log = self.tmp / "없는-폴더" / "out.log"
        p = self.detach(str(log), "sh", "-c", "touch %s" % (self.tmp / "ran"))
        self.assertEqual((p.returncode, p.stdout), (1, ""))
        self.assertIn("출력 파일을 열지 못했다: %s: " % log, p.stderr)
        time.sleep(0.3)
        self.assertFalse((self.tmp / "ran").exists())

    def test_프로세스_번호를_한_줄로_내고_명령이_끝나기를_기다리지_않는다(self):
        t0 = time.monotonic()
        p = self.detach(str(self.tmp / "out.log"), "sleep", "30")
        self.assertLess(time.monotonic() - t0, 3)
        self.assertEqual(p.returncode, 0)
        self.assertRegex(p.stdout, r"\A[0-9]+\n\Z")
        pid = int(p.stdout)
        self.addCleanup(lambda: alive(pid) and os.kill(pid, signal.SIGKILL))
        self.assertTrue(alive(pid))

    def test_새_세션의_우두머리로_돌고_HUP을_무시하며_입력은_비어_있다(self):
        log = self.tmp / "out.log"
        p = self.detach(str(log), "python3", "-c",
                        "import os, signal, sys\n"
                        "print(os.getpid(), os.getsid(0), os.getpgrp())\n"
                        "print(signal.getsignal(signal.SIGHUP) == signal.SIG_IGN)\n"
                        "print(repr(sys.stdin.read()))\n"
                        "print(os.path.samefile('/dev/null', '/dev/stdin') or os.fstat(0).st_rdev == os.stat('/dev/null').st_rdev)\n")
        pid = p.stdout.strip()
        self.assertTrue(wait_until(lambda: log.read_text().count("\n") == 4), log.read_text())
        self.assertEqual(log.read_text().splitlines(), ["%s %s %s" % (pid, pid, pid), "True", "''", "True"])
        self.assertNotEqual(int(pid), os.getsid(0))

    def test_출력과_오류를_출력_파일에_쓰고_append가_없으면_비우고_시작한다(self):
        log = self.tmp / "out.log"
        log.write_text("옛 글\n")
        self.detach(str(log), "sh", "-c", "echo out; echo err >&2")
        self.assertTrue(wait_until(lambda: log.read_text() == "out\nerr\n"), log.read_text())

    def test_append면_있던_글_뒤에_덧붙인다(self):
        log = self.tmp / "out.log"
        log.write_text("옛 글\n")
        self.detach("--append", str(log), "sh", "-c", "echo out; echo err >&2")
        self.assertTrue(wait_until(lambda: log.read_text() == "옛 글\nout\nerr\n"), log.read_text())

    def test_실행하지_못하면_프로세스_번호는_내고_이유를_출력_파일에_남긴다(self):
        log = self.tmp / "out.log"
        cmd = str(self.tmp / "없는-명령")
        p = self.detach(str(log), cmd)
        self.assertEqual(p.returncode, 0)
        self.assertRegex(p.stdout, r"\A[0-9]+\n\Z")
        self.assertTrue(wait_until(lambda: "실행하지 못했다: %s: " % cmd in log.read_text()), log.read_text())

    def test_샤뱅이_없는_실행_파일은_sh로_돌린다(self):
        log = self.tmp / "log"
        self.detach(str(log), self.script_without_shebang(), "a", "b")
        self.assertTrue(wait_until(lambda: log.read_text() == "ran a b\n"), log.read_text())

    def test_빈_명령_이름이면_이유를_출력_파일에_남긴다(self):
        log = self.tmp / "log"
        self.detach(str(log), "")
        self.assertTrue(wait_until(lambda: log.read_text() == "실행하지 못했다: : No such file or directory\n"), log.read_text())

    def test_부른_쪽의_프로세스_묶음을_죽여도_살아남는다(self):
        pidfile = self.tmp / "pid"
        caller = subprocess.Popen(["sh", "-c", "'%s' '%s' sleep 30 >'%s'" % (DETACH, self.tmp / "out.log", pidfile)],
                                  start_new_session=True)
        caller.wait()
        try:
            os.killpg(caller.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        pid = self.pid_from("pid")
        self.addCleanup(lambda: alive(pid) and os.kill(pid, signal.SIGKILL))
        time.sleep(0.3)
        self.assertTrue(alive(pid))

    def test_명령의_출력이_부른_쪽의_파이프를_붙잡지_않는다(self):
        p = subprocess.run([DETACH, str(self.tmp / "out.log"), "sleep", "30"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=5)
        pid = int(p.stdout)
        self.addCleanup(lambda: alive(pid) and os.kill(pid, signal.SIGKILL))


if __name__ == "__main__":
    unittest.main()
