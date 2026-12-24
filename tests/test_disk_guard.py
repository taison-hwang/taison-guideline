"""설치된 herdr-clean이 쓰지 않는 하네스 캐시만 고르고, herdr-check가 디스크 여유가 모자라면 그것을 지운 뒤 검사를 보류하는지 확인한다.

실행: python3 -B tests/test_disk_guard.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 캐시와 임시 폴더는 이 시험의 것만 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import os
from pathlib import Path
import time
import unittest

import installed_project as installed

setUpModule = installed.setUpModule


class DiskGuardTest(installed.DirectVerifyCase):
    """검사용 worktree 자리 둘(쓰지 않는 worker-old, 이 시험이 잠금을 쥔 worker-busy)과 Go 빌드 폴더 둘(이틀 전 것, 안의 파일이 새 것)이 있다"""

    def setUp(self):
        super().setUp()
        checks = self.tmp / self.CACHE / "herdr/check/demo"
        self.old, self.busy = checks / "worker-old", checks / "worker-busy"
        for folder in self.old, self.busy, checks / "worker-busy.lockd":
            folder.mkdir(parents=True)
        (checks / "worker-busy.lockd/pid").write_text("%d\n" % os.getpid())
        builds = Path(self.env["HERDR_CLEAN_TMP"])
        self.stale, self.fresh = builds / "go-build111", builds / "go-build222"
        for folder in self.stale, self.fresh:
            folder.mkdir(parents=True)
            (folder / "a").touch()
        then = time.time() - 2 * 24 * 3600
        for path in self.stale / "a", self.stale, self.fresh:
            os.utime(str(path), (then, then))

    def dry_run(self):
        """지우지 않고 알린 글"""
        code, out, err = self.call("bin/herdr-clean", "--dry-run", cwd=self.work)
        self.assertEqual((code, err), (0, ""), out)
        self.assertEqual([folder.is_dir() for folder in (self.old, self.busy, self.stale, self.fresh)], [True] * 4)
        return out

    def test_dry_run(self):
        """herdr-clean --dry-run은 지우지 않고 쓰는 중인 것은 건드리지 않음"""
        out = self.dry_run()
        self.assertIn("지움: check/demo/worker-old", out)
        self.assertIn("쓰는 중이라 둔다: check/demo/worker-busy", out)

    def test_go_builds(self):
        """herdr-clean은 하루 넘게 손대지 않은 go-build만 지울 것으로 고름(안의 파일이 새로우면 둠)"""
        out = self.dry_run()
        self.assertIn("go-build111", out)
        self.assertNotIn("go-build222", out)

    def test_no_space(self):
        """디스크 여유가 모자라면 하네스 캐시를 정리하고 검사를 보류"""
        self.settings(HERDR_MIN_DISK_GB=999999)
        self.change("PASS")
        code, out, err = self.check(cwd=self.work)
        self.assertEqual(code, 5, out + err)
        self.assertIn("코드 문제가 아니다", out + err)
        self.assertEqual([folder.is_dir() for folder in (self.old, self.busy, self.stale, self.fresh)], [False, True, False, True])


if __name__ == "__main__":
    unittest.main()
