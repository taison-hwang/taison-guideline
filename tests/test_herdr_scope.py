"""설치된 herdr-scope가 명령을 systemd 사용자 scope에 넣거나(그럴 수 있는 기계에서만) 그대로 실행하는지 확인한다.

실행: python3 -B tests/test_herdr_scope.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설치본에 쓰는 것은 없다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다. 건너뛴 시험은 세지 않는다.
"""
import os
import shutil
import stat
import subprocess
import unittest

import installed_project as installed

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule


def user_systemd():
    """scope를 만들 수 있는 기계인지. herdr-scope와 같은 자리의 소켓을 본다"""
    bus = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/x", "bus")
    return bool(shutil.which("systemd-run")) and os.path.exists(bus) and stat.S_ISSOCK(os.stat(bus).st_mode) and subprocess.run(
        ["systemctl", "--user", "show-environment"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


class ScopeTest(installed.HarnessCase):
    def scope(self, *args, **env):
        given = {k: v for k, v in os.environ.items() if k == "XDG_RUNTIME_DIR"}
        return subprocess.run([str(installed.project / ".agents/bin/herdr-scope"), *args], cwd=str(self.tmp), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, encoding="utf-8", env=installed.isolated_env(self.tmp / "home", **given, **env))

    @unittest.skipUnless(user_systemd(), "systemd 사용자 관리자가 없는 기계에서는 scope를 만들지 못한다")
    def test_own_scope(self):
        """herdr-scope: 자기 scope에서 메모리 상한을 걸고 끝 코드를 넘김"""
        done = self.scope("smoke", "64M", "--", "bash", "-c", "cat /proc/self/cgroup; exit 7", HERDR_SCOPE="1")
        self.assertEqual(done.returncode, 7, done.stderr)
        self.assertRegex(done.stdout, r"herdr-smoke-.*\.scope")

    def test_off(self):
        """herdr-scope: HERDR_SCOPE=0이면 그대로 실행"""
        done = self.scope("x", "1G", "--", "echo", "ok", HERDR_SCOPE="0")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "ok\n", ""))


if __name__ == "__main__":
    unittest.main()
