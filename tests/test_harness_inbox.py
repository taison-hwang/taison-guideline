"""설치된 herdr-harness-report가 공용 보고함에 남기는 보고와, jq가 없는 기계의 bash-guard가 보고함을 채우지 않는지 확인한다.

실행: python3 -B tests/test_harness_inbox.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 보고함은 시험마다 새로 둔다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import installed_project as installed
from installed_project import count, isolated_env, lines, path_without, read

setUpModule = installed.setUpModule


class HarnessInboxTest(unittest.TestCase):
    """하네스 고장 보고함(herdr-harness-report)"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.inbox = self.tmp / "hr-inbox"
        self.env = isolated_env(self.tmp / "home", HERDR_HARNESS_INBOX=self.inbox, HERDR_PROJECT="demo")

    def run_tool(self, name, *args, stdin="", **env):
        return subprocess.run([str(installed.project / ".agents" / name), *args], env=dict(self.env, **env), input=stdin,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")

    def report(self, code, summary, **options):
        """role-guard의 고장을 남기고 보고 파일의 경로를 낸다"""
        done = self.run_tool("bin/herdr-harness-report", "role-guard", summary, **options)
        self.assertEqual((done.returncode, done.stderr), (code, ""))
        return Path(done.stdout.rstrip("\n"))

    def first_report(self):
        return self.report(0, "KeyError: x", stdin="Traceback x", HERDR_ROLE="worker-1")

    def test_first_report(self):
        """보고함: 처음 남기면 프로젝트·하네스 판·역할·요약·자세한 내용을 적은 파일 하나(끝 코드 0)"""
        path = self.first_report()
        self.run_tool("bin/herdr-harness-report", "role-guard", "KeyError: x")  # 다시 남겨도 처음 적은 내용은 그대로다
        self.assertEqual(list(self.inbox.iterdir()), [path])
        version = read(installed.project / ".agents/harness.version").strip()
        self.assertRegex(version, "^[0-9a-f]")
        for line in ("# 하네스 고장: role-guard", "- 프로젝트: demo", "- 하네스 판: " + version, "- 요약: KeyError: x", "Traceback x", "- 처리: 접수 전"):
            self.assertIn(line, lines(path))
        self.assertTrue(any(line.startswith("- 역할·도구: worker-1") for line in lines(path)), read(path))

    def test_repeated_report(self):
        """보고함: 같은 고장은 같은 파일에 다시 남은 시각만 더하고(끝 코드 3), 다른 고장은 새 파일"""
        first = self.first_report()
        before = read(first)
        self.assertEqual(self.report(3, "KeyError: x"), first)
        self.assertRegex(read(first)[len(before):], r"\A- 다시 남: [^\n]+\n\Z")
        self.assertTrue(read(first).startswith(before))
        other = self.report(0, "KeyError: y")
        self.assertEqual(count("- 다시 남:", first), 1)
        self.assertEqual(sorted(self.inbox.iterdir()), sorted([first, other]))
        self.assertNotEqual(first, other)

    def test_notice(self):
        """보고함: --notice로 남기면 파일 제목과 사용자 알림이 고장이 아니라 알림이다"""
        done = self.run_tool("bin/herdr-harness-report", "--notice", "model-review", "새 모델 x")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(lines(Path(done.stdout.rstrip("\n")))[0], "# 하네스 알림: model-review")
        (sent,) = read(self.tmp / "home/.claude/herdr/handoff/demo/notify.log").splitlines()
        self.assertIn("[하네스 알림]", sent)
        self.assertNotIn("고장", sent)

    def test_usage(self):
        """보고함: 인자가 모자라면 사용법(끝 코드 2)"""
        for args in (["role-guard"], [], ["--notice", "role-guard"]):
            done = self.run_tool("bin/herdr-harness-report", *args)
            self.assertEqual(done.returncode, 2, args)
            self.assertIn("herdr-harness-report <출처>", done.stdout + done.stderr)
        self.assertFalse(self.inbox.exists())

    def test_guard_without_jq(self):
        """jq가 없어도 bash-guard는 빈 입력을 막지 않고 막을 명령은 막음(Python 판은 jq를 쓰지 않아 보고함에 남길 고장이 없다)"""
        env = dict(PATH=path_without(self.tmp / "masked", "jq"), HERDR_ROLE="worker-1")
        empty = self.run_tool("hooks/bash-guard.sh", stdin="{}", **env)
        self.assertEqual((empty.returncode, empty.stdout, empty.stderr), (0, "", ""))
        payload = {"tool_name": "Bash", "tool_input": {"command": "git commit --no-verify -m x"}}
        blocked = self.run_tool("hooks/bash-guard.sh", stdin=json.dumps(payload), **env)
        self.assertEqual(blocked.returncode, 2, blocked.stderr)
        self.assertIn("bash-guard: 커밋 검사(pre-commit 등)를 건너뛰지 않는다", blocked.stderr)
        self.assertFalse(self.inbox.exists())


if __name__ == "__main__":
    unittest.main()
