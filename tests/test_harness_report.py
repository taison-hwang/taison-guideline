"""herdr-harness-report가 남기는 보고 파일의 이름과 끝 코드."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


REPORT = str(Path(__file__).resolve().parents[1] / "core/bin/herdr-harness-report")


def posix_cksum(data):
    return subprocess.run(["cksum"], input=data, stdout=subprocess.PIPE, check=True).stdout.split()[0].decode()


@unittest.skipUnless(shutil.which("cksum"), "cksum 명령이 없다")
class HarnessReportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.inbox = self.root / "inbox"
        self.env = dict(os.environ, HOME=str(self.root), HERDR_HARNESS_INBOX=str(self.inbox), HERDR_PROJECT="demo",
                        HERDR_NOTIFY="0", HERDR_TESTING="1")

    def report(self, source, summary):
        return subprocess.run([REPORT, source, summary], env=self.env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")

    def test_file_name_ends_with_posix_cksum_of_project_source_summary(self):
        done = self.report("role-guard", "KeyError: 한글 x")
        self.assertEqual(done.returncode, 0, done.stderr)
        key = posix_cksum("demo\nrole-guard\nKeyError: 한글 x".encode())
        self.assertEqual(done.stdout, "%s\n" % (self.inbox / ("demo-role-guard-%s.md" % key)))
        self.assertTrue((self.inbox / ("demo-role-guard-%s.md" % key)).is_file())

    def test_same_failure_adds_one_line_to_the_same_file_and_exits_3(self):
        first = self.report("bash-guard", "같은 고장")
        again = self.report("bash-guard", "같은 고장")
        other = self.report("bash-guard", "다른 고장")
        self.assertEqual((first.returncode, again.returncode, other.returncode), (0, 3, 0))
        self.assertEqual(first.stdout, again.stdout)
        self.assertNotEqual(first.stdout, other.stdout)
        self.assertEqual(Path(first.stdout.strip()).read_text(encoding="utf-8").count("- 다시 남: "), 1)


if __name__ == "__main__":
    unittest.main()
