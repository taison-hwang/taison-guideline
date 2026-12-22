"""설치된 herdr-clean이 모르는 인자를 정리로 알아듣지 않는지 확인한다.

실행: python3 -B tests/test_clean_arguments.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 지울 캐시는 임시 폴더에 둔다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
from pathlib import Path
import subprocess
import tempfile
import unittest

import installed_project as installed
from installed_project import isolated_env

setUpModule = installed.setUpModule


class CleanArgumentsTest(unittest.TestCase):
    """캐시 정리의 인자"""

    def test_unknown_arguments(self):
        """herdr-clean: 모르는 인자는 지우지 않고 끝 코드 2"""
        with tempfile.TemporaryDirectory() as tmp:
            worktree = Path(tmp) / "cache/herdr/check/demo/worker-x"
            worktree.mkdir(parents=True)
            env = isolated_env(Path(tmp) / "home", XDG_CACHE_HOME=Path(tmp) / "cache", HERDR_PROJECT="demo")
            for args in (["--help"], ["-n"], ["--dry-run", "extra"]):
                done = subprocess.run([str(installed.project / ".agents/bin/herdr-clean"), *args], env=env,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
                self.assertEqual(done.returncode, 2, args)
                self.assertIn("herdr-clean --dry-run", done.stdout + done.stderr)
                self.assertTrue(worktree.is_dir(), args)


if __name__ == "__main__":
    unittest.main()
