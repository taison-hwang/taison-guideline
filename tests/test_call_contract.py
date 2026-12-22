"""설치된 SKILL.md의 "작업별 호출" 표에 적은 명령과 옵션이 실제 사용법에 있는지 확인한다.

실행: python3 -B tests/test_call_contract.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다).
표가 실제 CLI와 어긋나는 것을 잡는 시험이라 이 기계에 설치된 hc·herdr의 사용법을 읽는다. 부르는 것은 `hc <하위 명령> --help`,
`herdr pane process-info --help`, `herdr pane read --help`, 거부돼야 하는 `herdr pane process-info w0:p0`뿐이다(세션과 상태를
바꾸지 않는다). 없는 도구의 몫은 보지 않는다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

import installed_project as installed
from installed_project import isolated_env, lines, read

setUpModule = installed.setUpModule


class CallContractTest(unittest.TestCase):
    """작업별 호출 계약"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env = isolated_env(Path(tmp.name) / "home")

    def calls(self):
        """표의 칸에 `…`로 적은 것마다의 낱말들. 생략할 수 있다는 []는 뗀다"""
        text = "\n".join(lines(installed.project / ".agents/skills/running-herdr-autopilot/SKILL.md"))
        section = re.search(r"(?ms)^## 작업별 호출[^\n]*\n(.*?)(?=^## |\Z)", text).group(1)
        rows = [line for line in section.split("\n") if line.startswith("|")]
        return [re.sub(r"[][]", "", call).split() for row in rows for call in re.findall("`([^`]*)`", row)]

    def usage(self, *command):
        """사용법을 묻는 실제 CLI 호출의 끝 코드와, 표준 출력·오류를 합친 글"""
        done = subprocess.run(command, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              encoding="utf-8")
        return done.returncode, done.stdout

    def problems(self, call):
        """그 호출에서 실제 사용법에 없는 것들"""
        name, options = call[0], [word for word in call if re.match("--[a-z]", word)]
        if re.match(r"(\.agents/bin/)?herdr-", name):
            program = installed.project / ".agents/bin" / os.path.basename(name)
            if not os.access(str(program), os.X_OK):
                return ["%s(없음)" % name]
            usage = read(program)
        elif name == "hc" and shutil.which("hc"):
            code, usage = self.usage("hc", call[1], "--help")
            if code:
                return ["hc-%s(도움말 실패)" % call[1]]
        else:
            return []
        return [" ".join([name, option]) for option in options if option not in usage]

    def test_table(self):
        """표에 호출이 있다"""
        for expected in (["herdr-view", "--all"], ["herdr-tell"]):
            self.assertTrue(any(call[:len(expected)] == expected for call in self.calls()), expected)

    def test_options(self):
        """표의 실행기·hc 하위 명령과 옵션이 실제 사용법에 있다(모두 있음)"""
        calls = self.calls()
        self.assertTrue({"herdr-tell", "hc"} <= {call[0] for call in calls if call}, calls)
        self.assertEqual([problem for call in calls if call for problem in self.problems(call)], [])

    @unittest.skipUnless(shutil.which("herdr"), "herdr가 없다")
    def test_herdr_cli(self):
        """herdr CLI: process-info는 --pane을 받고 위치 인자는 거부, pane read는 JSON 형식이 없다"""
        code, process_usage = self.usage("herdr", "pane", "process-info", "--help")
        self.assertEqual(code, 0, process_usage)
        self.assertIn("--pane", process_usage)
        self.assertNotEqual(self.usage("herdr", "pane", "process-info", "w0:p0")[0], 0)
        read_usage = self.usage("herdr", "pane", "read", "--help")[1]
        self.assertIn("pane read", read_usage)
        self.assertNotIn("json", read_usage.lower())


if __name__ == "__main__":
    unittest.main()
