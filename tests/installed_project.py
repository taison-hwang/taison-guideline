"""여러 시험이 함께 쓰는 설치본을 고른다. 시험이 아니라 모듈이라 이름이 test_로 시작하지 않는다.

HERDR_TEST_PROJECT가 있으면 그 설치본을 쓰고(tests/smoke.sh), 없으면 임시 폴더에 새로 깐다.
쓰는 쪽은 `setUpModule = installed.setUpModule`을 두고, 시험 안에서 `installed.project`로 읽는다.
"""
import os
from pathlib import Path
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
