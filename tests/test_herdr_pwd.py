"""herdr_lib가 물려받은 PWD를 bash처럼 다루는지: 지금 폴더를 가리키는 절대 경로일 때만 그대로 믿고, 아니면 실제 폴더를 낸다.

다른 시험은 PWD를 지금 폴더에 맞춰 명령을 부르거나 어긋난 PWD를 우연히 물려주므로, 어긋난 PWD를 믿는 고장은 여기서만 잡힌다.
"""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

BIN = Path(__file__).resolve().parents[1] / "core/bin"


class InheritedPwdTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = os.path.realpath(tmp.name)
        self.here, self.other, self.link, self.gone = (os.path.join(root, name) for name in ("here", "other", "link", "gone"))
        os.mkdir(self.here)
        os.mkdir(self.other)
        os.symlink("here", self.link)

    def seen(self, inherited, expression):
        """폴더 here에서 PWD를 inherited로(None이면 없이) 물려받아 뜬 프로세스에서 본 식의 값"""
        env = {k: v for k, v in os.environ.items() if k != "PWD"}
        if inherited is not None:
            env["PWD"] = inherited
        code = "import os, sys; sys.path.insert(0, %r); import herdr_lib as h; print(%s)" % (str(BIN), expression)
        done = subprocess.run([sys.executable, "-B", "-c", code], cwd=self.here, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout.rstrip("\n")

    def pwd(self, inherited):
        return self.seen(inherited, "h.pwd()")

    def test_name_of_this_folder_is_kept_without_resolving_links(self):
        self.assertEqual(self.pwd(self.here), self.here)
        self.assertEqual(self.pwd(self.link), self.link)

    def test_name_of_another_folder_is_not_trusted(self):
        self.assertEqual(self.pwd(self.other), self.here)

    def test_name_of_a_folder_that_is_gone_is_not_trusted(self):
        self.assertEqual(self.pwd(self.gone), self.here)

    def test_relative_name_is_not_trusted_even_if_it_leads_here(self):
        self.assertEqual(self.pwd("."), self.here)

    def test_without_pwd_the_real_folder_is_used(self):
        self.assertEqual(self.pwd(None), self.here)
        self.assertEqual(self.pwd(""), self.here)

    def test_commands_started_after_reading_settings_inherit_the_corrected_pwd(self):
        after = "h.source_env('/no/such/harness.env', {}) or os.environ.get('PWD')"
        for inherited, expected in ((self.link, self.link), (self.other, self.here), (None, self.here)):
            with self.subTest(inherited=inherited):
                self.assertEqual(self.seen(inherited, after), expected)


if __name__ == "__main__":
    unittest.main()
