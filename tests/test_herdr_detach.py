"""설치된 herdr-detach로 띄운 뒤 작업이 부른 쪽이 죽어도 남는지, 하네스의 명령이 모두 그것으로 떼는지 확인한다.

실행: python3 -B tests/test_herdr_detach.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다).
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import tempfile
import time
import unittest

import installed_project as installed
from installed_project import ROOT, lines, read

setUpModule = installed.setUpModule


class HerdrDetachTest(unittest.TestCase):
    """뒤 작업 떼기"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.detach = str(installed.project / ".agents/bin/herdr-detach")

    def survivor(self):
        """명령 실행 도구(Codex)처럼, 명령이 끝나자마자 그 프로세스 그룹을 죽인 뒤에 남은 뒤 작업의 명령줄"""
        pid_file = self.tmp / "detach.pid"
        command = "%s %s sleep 30 >%s" % tuple(shlex.quote(str(p)) for p in (self.detach, self.tmp / "detach.log", pid_file))
        shell = subprocess.Popen(["bash", "-c", command], start_new_session=True)
        self.assertEqual(shell.wait(), 0)
        try:
            os.killpg(shell.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        time.sleep(0.3)
        pid = int(read(pid_file))
        seen = subprocess.run(["ps", "-o", "args=", "-p", str(pid)], stdout=subprocess.PIPE, encoding="utf-8").stdout.strip()
        if seen == "sleep 30":
            os.kill(pid, signal.SIGKILL)
        return seen

    def test_survives_group_kill(self):
        """herdr-detach: 그룹을 바로 죽여도 뒤 작업이 살아남음(5회)"""
        self.assertEqual([self.survivor() for _ in range(5)], ["sleep 30"] * 5)

    def test_output_input_and_usage(self):
        """herdr-detach: 출력·오류를 출력 파일에 덧붙이고 입력은 비움, 인자가 모자라면 끝 코드 2"""
        log = self.tmp / "detach.log"
        log.write_text("앞 기록\n", encoding="utf-8")
        subprocess.run([self.detach, "--append", str(log), "sh", "-c", "echo out; echo err >&2; cat; echo 입력 끝"], check=True,
                       stdout=subprocess.DEVNULL)
        deadline = time.monotonic() + 5
        while "입력 끝" not in lines(log) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(lines(log), ["앞 기록", "out", "err", "입력 끝", ""])
        short = subprocess.run([self.detach, "x"], cwd=str(self.tmp), stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
        self.assertEqual((short.returncode, short.stdout), (2, ""))
        self.assertIn("사용법: herdr-detach", short.stderr)
        self.assertFalse((self.tmp / "x").exists())

    def test_only_way_to_detach(self):
        """뒤 작업은 모두 herdr-detach로 뗀다(setsid가 없는 macOS에서 nohup만으로 띄우지 않음)"""
        for name in ("herdr-report", "herdr-verify", "herdr-watch"):
            text = read(ROOT / "core/bin" / name)
            self.assertIn('BIN + "/herdr-detach"', text, name)
            self.assertIsNone(re.search(r"setsid nohup|detach=\(nohup\)", text), name)


if __name__ == "__main__":
    unittest.main()
