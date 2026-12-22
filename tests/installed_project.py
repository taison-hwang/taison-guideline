"""여러 시험이 함께 쓰는 설치본을 고른다. 시험이 아니라 모듈이라 이름이 test_로 시작하지 않는다.

HERDR_TEST_PROJECT가 있으면 그 설치본을 쓰고(tests/smoke.sh), 없으면 임시 폴더에 새로 깐다.
쓰는 쪽은 `setUpModule = installed.setUpModule`을 두고, 시험 안에서 `installed.project`로 읽는다.
설치·갱신 자체를 보는 시험은 HarnessCase로 자기 임시 폴더에 깐 프로젝트를 쓴다.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
project = None


def setUpModule():
    global project
    given = os.environ.get("HERDR_TEST_PROJECT")
    if given:
        project = Path(given)
        return
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    os.environ["HERDR_HARNESS_INBOX"] = str(Path(tmp.name) / "inbox")  # 고장 보고가 실제 보고함에 가지 않게
    project = Path(tmp.name) / "demo"
    subprocess.run([sys.executable, "-B", str(ROOT / "bin/harness"), "init", str(project)], check=True,
                   stdout=subprocess.DEVNULL)


class HarnessCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def run_harness(self, command, folder, source, **options):
        return subprocess.run([str(source / "bin/harness"), command, str(folder)], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, encoding="utf-8", **options)

    def harness(self, command, folder, source=ROOT, **options):
        """성공해야 하는 init·sync를 부르고 알린 글을 낸다"""
        done = self.run_harness(command, folder, source, **options)
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        return done.stdout

    def assert_refused(self, reason, command, folder, source=ROOT):
        done = self.run_harness(command, folder, source)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn(reason, done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def installed(self, name="demo"):
        folder = self.tmp / name
        self.harness("init", folder)
        return folder

    def write(self, name, text):
        """임시 폴더 아래에 파일을 쓴다(없는 폴더도 만든다)"""
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def harness_copy(self):
        copy = self.tmp / "harness"
        for top in ("bin", "core", "templates"):
            shutil.copytree(str(ROOT / top), str(copy / top), symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
        return copy


def read(path):
    return path.read_text(encoding="utf-8")


def lines(path):
    return read(path).split("\n")


def count(text, path):
    """그 글이 든 줄의 수"""
    return sum(text in line for line in lines(path))
