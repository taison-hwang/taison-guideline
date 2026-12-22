"""herdr_lib의 잠금(<경로>.lockd 폴더)을 여러 프로세스가 쥐고 풀고 걷을 때의 계약을 확인한다. 저장소의 core를 부른다.

실행: python3 -B tests/test_lock.py
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
BIN, HOOKS = ROOT / "core/bin", ROOT / "core/hooks"
DEAD_PID = "999999\n"
HOLD_SECONDS = 3
RACE_ROUNDS, RACERS = 15, 8

# 다른 프로세스에서 잠금 하나를 다룬다: <core/bin> <동작> <잠금 경로> [기록 파일]
LOCK_USER = """
import os, sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
import herdr_lib as h
op, p = sys.argv[2], sys.argv[3]
if op == "try":
    if not h.lock(p, try_=True):
        sys.exit(1)
    print(os.getpid())
if op == "busy":
    sys.exit(0 if h.lock_busy(p) else 1)
if op == "unlock":
    h.unlock(p)
if op == "hold":
    h.lock(p)
    open(sys.argv[4], "w").write("%d\\n" % os.getpid())
    time.sleep(HOLD_SECONDS)
    h.unlock(p)
if op == "race" and h.lock(p, try_=True):
    open(sys.argv[4], "a").write("%d\\n" % os.getpid())
    time.sleep(0.5)
if op == "child":
    # 셸의 ( ... ) & 처럼 자식이 부모 번호로 쥐고 풀며, 부모가 끝나기 전에는 남이 걷지 않는다
    me = os.getpid()
    if os.fork() == 0:
        h.lock(p, pid=me)
        os._exit(0)
    os.wait()
    held = open(p + ".lockd/pid").read().strip() == str(me) and h.lock_busy(p) and not h.lock(p, try_=True)
    h.unlock(p, pid=me)
    sys.exit(0 if held and not os.path.exists(p + ".lockd") else 1)
""".replace("HOLD_SECONDS", str(HOLD_SECONDS))


class LockTest(unittest.TestCase):
    """잠금(flock 없이 mkdir)"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "lk"
        self.folder = Path(tmp.name) / "lk.lockd"
        self.reap = Path(tmp.name) / "lk.lockd.reap"
        self.pid_file = self.folder / "pid"
        self.log = Path(tmp.name) / "log"

    def start(self, op):
        return subprocess.Popen([sys.executable, "-c", LOCK_USER, str(BIN), op, str(self.path), str(self.log)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")

    def finish(self, process):
        out, err = process.communicate()
        return process.returncode, out, err

    def run_op(self, op):
        return self.finish(self.start(op))

    def hold(self):
        """다른 프로세스가 잠금을 쥔 뒤에 돌아온다"""
        holder = self.start("hold")
        self.addCleanup(holder.communicate)
        self.addCleanup(holder.kill)
        deadline = time.monotonic() + 30
        while not (self.log.exists() and self.log.read_text().endswith("\n")):
            self.assertLess(time.monotonic(), deadline, "잠금을 쥐지 못했다")
            time.sleep(0.05)
        return holder

    def leave_dead_lock(self):
        self.folder.mkdir()
        self.pid_file.write_text(DEAD_PID)

    def take(self):
        """잠금을 쥐고 (쥔 프로세스 번호, 표준 오류)를 낸다"""
        code, out, err = self.run_op("try")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.pid_file.read_text(), out)
        return out, err

    def assert_refused(self):
        self.assertEqual(self.run_op("try"), (1, "", ""))

    def test_try_fails_while_held(self):
        """잠금: 쥐면 다른 프로세스는 try 실패"""
        self.hold()
        self.assert_refused()

    def test_busy_while_holder_lives(self):
        """잠금: 쥔 프로세스가 살아 있으면 busy"""
        self.hold()
        self.assertEqual(self.run_op("busy"), (0, "", ""))

    def test_unlock_leaves_lock_of_other(self):
        """잠금: 남의 잠금은 풀지 않음"""
        self.hold()
        self.assertEqual(self.run_op("unlock"), (0, "", ""))
        self.assertEqual(self.pid_file.read_text(), self.log.read_text())

    def test_holder_releases_own_lock(self):
        """잠금: 자기 잠금은 풂"""
        self.assertEqual(self.finish(self.hold()), (0, "", ""))
        self.assertFalse(self.folder.exists())

    def test_dead_holder_is_reaped(self):
        """잠금: 죽은 프로세스의 잠금은 걷고 쥠"""
        self.leave_dead_lock()
        _, err = self.take()
        self.assertIn("버려진 잠금을 걷는다", err)

    def test_finished_holder_is_reaped(self):
        """잠금: 끝난 프로세스의 잠금을 다른 프로세스가 걷고 쥠"""
        self.leave_dead_lock()
        first, _ = self.take()
        second, _ = self.take()
        self.assertNotEqual(first, second)

    def test_child_holds_for_parent(self):
        """잠금: 자식이 부모 번호로 쥔 잠금은 부모가 살아 있는 동안 남이 걷지 않고, 부모가 품"""
        self.assertEqual(self.run_op("child"), (0, "", ""))

    def test_lock_without_pid_is_kept(self):
        """잠금: 번호를 아직 적지 않은 잠금(1분 안)은 걷지 않음"""
        self.folder.mkdir()
        self.assert_refused()
        self.assertTrue(self.folder.is_dir())
        self.assertFalse(self.pid_file.exists())

    def test_race_has_one_winner(self):
        """잠금: 여럿이 동시에 버려진 잠금을 걷어도 둘이 함께 쥐지 않음(15회)"""
        for _ in range(RACE_ROUNDS):
            self.leave_dead_lock()
            self.log.write_text("")
            racers = [self.start("race") for _ in range(RACERS)]
            for code, _, err in [self.finish(racer) for racer in racers]:
                self.assertEqual(code, 0, err)
            self.assertEqual(len(self.log.read_text().splitlines()), 1)
            shutil.rmtree(self.folder)

    def test_abandoned_reap_lock(self):
        """잠금: 걷기 잠금이 버려져 있어도(1분 넘음) 결국 걷고 쥠"""
        self.reap.mkdir()
        old = time.mktime((2020, 1, 1, 0, 0, 0, 0, 0, -1))
        os.utime(self.reap, (old, old))
        self.leave_dead_lock()
        self.take()

    def test_no_bytecode_cache(self):
        """core/bin에 바이트코드 캐시가 생기지 않음"""
        self.assertEqual(self.run_op("unlock"), (0, "", ""))
        self.assertFalse((BIN / "__pycache__").exists())


class LockSourceTest(unittest.TestCase):
    """잠금(flock 없이 mkdir): 명령이 잠금을 herdr_lib 하나로 쥔다"""

    def files_matching(self, pattern, files):
        files = [f for f in files if f.is_file()]
        self.assertTrue(files)
        return [str(f) for f in files if re.search(pattern, f.read_bytes())]

    def test_no_flock(self):
        """flock에 기대는 잠금 없음"""
        self.assertEqual(self.files_matching(rb"flock [-0-9]", [*BIN.iterdir(), *HOOKS.iterdir()]), [])

    def test_no_shared_shell_files(self):
        """셸 공용 파일(잠금·병합 방식·사용 한도)이 없고 부르는 곳도 없음"""
        self.assertEqual([n for n in ("lock", "merge-mode", "usage") if (BIN / ("herdr-%s.sh" % n)).exists()], [])
        for top in (ROOT / "core", ROOT / "bin"):
            self.assertEqual(self.files_matching(rb"herdr-(lock|merge-mode|usage)[.]sh", top.rglob("*")), [])

    def test_verify_uses_shared_lock(self):
        """herdr-verify는 잠금을 herdr_lib로 쥔다(걷기 코드를 따로 두지 않음)"""
        source = (BIN / "herdr-verify").read_text(encoding="utf-8")
        self.assertIn("h.lock(wt)", source)
        self.assertNotIn(".stale.", source)

    def test_report_uses_shared_lock(self):
        """herdr-report의 검사 폴더 잠금도 herdr_lib로 쥐고, 뒤 검사 자식은 부모 번호로 쥐고 품"""
        source = (BIN / "herdr-report").read_text(encoding="utf-8")
        self.assertIn("h.lock(wt, pid=me)", source)
        self.assertIn("h.unlock(wt, pid=me)", source)


if __name__ == "__main__":
    unittest.main()
