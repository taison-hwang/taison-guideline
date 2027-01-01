"""설치된 herdr-verify가 잠금·실행 도중 받은 취소도 빠짐없이 처리한다.

실행: python3 -B tests/test_verify_cancel_race.py
"""
import os
import shutil
import signal
import subprocess
import unittest

import installed_project as installed
from installed_project import fake, git, read

setUpModule = installed.setUpModule


class CancelRaceTest(installed.VerifyCase):
    def setUp(self):
        super().setUp()
        self.assigned("V-27", {"new.txt": "new\n"})
        self.answer("CANCEL")
        fake("sitecustomize-verify-cancel.py", self.tmp / "sitecustomize.py")
        self.child = self.agent / "cancel.child"
        self.addCleanup(self.stop_leftovers)

    def stop_leftovers(self):
        if self.child.exists() and read(self.child).strip():
            pid = int(read(self.child))
            if installed.command_line(str(pid)).strip() == "sleep 91.7":
                os.kill(pid, signal.SIGKILL)

    def cancelled_at(self, point):
        run = self.start("bin/herdr-verify", "V-27", cwd=self.work, PYTHONPATH=self.tmp, CANCEL_AT=point)
        if point == "fork":
            self.give(5, lambda: "forked" in run.err)
            self.assertIn("forked", run.err)
            cancel = self.start("bin/herdr-verify", "--cancel", "V-27", cwd=self.work)
        self.give(6, lambda: run.process.poll() is not None)
        self.assertIsNotNone(run.process.poll(), "취소 후 6초 넘게 실행 중\n" + run.out + run.err)
        if point == "fork":
            self.assertEqual(cancel.process.wait(timeout=6), 0, cancel.err)
        else:
            self.assertIn("ready", run.err)
        folder = self.verify_folder("V-27")
        self.assertFalse(folder.with_suffix(".lockd").exists(), "잠금이 남았다")
        self.assertFalse(folder.exists(), "worktree가 남았다")
        self.assertNotIn(folder.name, git(self.repo, "worktree", "list"))
        self.assertEqual(self.verdicts("V-27"), [])
        self.assertEqual(self.background(), [], "검증 프로세스가 남았다")
        if self.child.exists():
            self.assertFalse(installed.command_line(read(self.child).strip()))
        self.assertEqual(run.finish(), 143, run.out + run.err)

    @unittest.skipUnless(shutil.which("cc"), "pthread_atfork 시험에 C 컴파일러가 필요하다")
    def test_at_fork(self):
        """--cancel이 fork 직후 Python으로 돌아오기 전에 보낸 TERM도 검증을 끝냄"""
        subprocess.run(["cc", "-shared", "-fPIC", "-pthread", str(installed.ROOT / "tests/fakes/verify-fork.c"),
                        "-o", str(self.tmp / "fork.so")], check=True)
        self.cancelled_at("fork")

    def test_before_pid(self):
        """부모가 fork 결과를 받기 전에 취소해도 검증 세션이 남지 않음"""
        self.cancelled_at("pid")

    def test_during_popen(self):
        """검증 도구가 뜨고 Popen이 돌아오기 전에 취소해도 도구와 자식이 남지 않음"""
        self.cancelled_at("tool")

    def test_at_lock(self):
        """잠금 PID를 쓰자마자 취소해도 잠금을 거둠"""
        self.cancelled_at("lock")

    def test_during_cleanup(self):
        """잠금을 쥔 채 검증 worktree를 거두는 중 취소해도 잠금과 판정이 남지 않음"""
        self.answer("PASS")
        self.cancelled_at("cleanup")

    def test_at_worktree(self):
        """검증 worktree를 만들자마자 취소해도 등록과 폴더를 거둠"""
        self.cancelled_at("worktree")

    def test_twice(self):
        """취소로 검증 worktree를 거두는 중에 취소가 또 와도 잠금을 거둠"""
        self.cancelled_at("twice")

    def test_after_verdict(self):
        """판정 줄을 적은 뒤에 온 취소는 그 판정과 끝 코드를 그대로 둠"""
        self.answer("PASS")
        run = self.start("bin/herdr-verify", "V-27", cwd=self.work, PYTHONPATH=self.tmp, CANCEL_AT="ledger")
        self.assertEqual(run.finish(), 0, run.out + run.err)
        self.assertIn("ready", run.err)
        self.assertNotIn("취소", run.out + run.err)
        self.assertEqual([row[7] for row in self.verdicts("V-27")], ["PASS"])
        folder = self.verify_folder("V-27")
        self.assertFalse(folder.with_suffix(".lockd").exists(), "잠금이 남았다")
        self.assertFalse(folder.exists(), "worktree가 남았다")


if __name__ == "__main__":
    unittest.main()
