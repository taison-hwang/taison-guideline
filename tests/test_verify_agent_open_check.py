"""설치된 herdr-verify가 열린 요청을 확인하는 hook(verify-agent.py pending)의 실패나 읽을 수 없는 답을 '열린 요청 없음'으로 읽지 않는지 확인한다.
그렇게 읽으면 실행 중인 검증의 worktree를 지우고 새 요청을 만든다(표 S-E·S-G).

실행: python3 -B tests/test_verify_agent_open_check.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
from pathlib import Path
import shutil
import subprocess
import unittest

import installed_project as installed
from installed_project import read

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule

# bash 3.2의 here-string은 임시 파일(sh-thd-…)을 쓴다. 그것만 막는다(bash 5.1부터는 작은 here-string에 임시 파일을 쓰지 않는다)
NO_HERE_STRING_FILES = '(version 1)(allow default)(deny file-write* (regex #"/sh-thd-[^/]*$"))'


def sandboxed():
    """그 임시 파일만 막는 샌드박스를 만들 수 있는 기계인지. macOS뿐이다"""
    return bool(shutil.which("sandbox-exec")) and subprocess.run(["sandbox-exec", "-p", NO_HERE_STRING_FILES, "/usr/bin/true"],
                                                                 stderr=subprocess.DEVNULL).returncode == 0


class OpenCheckCase(installed.ErroredCallCase):
    def assert_untouched(self, task, rid):
        """실행 중인 검증의 worktree·요청이 그대로고 새 요청이 없다"""
        req = self.request(rid)
        self.assertEqual(read(Path(req["wt"], ".herdr-owner")), "agent:%s\n" % rid)
        self.assertEqual(req["status"], "running")
        self.assertEqual(self.request_ids(task), [rid])


class HookFailedTest(OpenCheckCase):
    BEFORE = OpenCheckCase.BEFORE + ("S-24", "S-25")

    def test_stops(self):
        """[S-E] 열린 요청을 확인하는 hook이 실패하면 멈춤(끝 코드 2, 실행 중인 검증의 worktree·요청 그대로, 새 요청 없음)"""
        rid = self.agent_running("S-26")
        code, out, err = self.judged_beside_broken("S-26")
        self.assertEqual(code, 2, out + err)
        self.assert_untouched("S-26", rid)
        self.assertEqual(self.verdicts("S-26"), [])


class AnswerTest(OpenCheckCase):
    BEFORE = OpenCheckCase.BEFORE + ("S-24", "S-25", "S-26")

    @unittest.skipUnless(sandboxed(), "here-string의 임시 파일만 막는 샌드박스를 만들 수 없는 기계다")
    def test_without_here_string_files(self):
        """[S-G] here-string의 임시 파일을 만들 수 없는 환경에서도 열린 요청을 읽어 같은 요청을 알림(실행 중인 검증의 worktree·요청 그대로)"""
        rid = self.agent_running("S-27")
        run = self.spawn("sandbox-exec", "-p", NO_HERE_STRING_FILES, self.project / ".agents/bin/herdr-verify", *self.order("S-27"), cwd=self.work)
        self.assertEqual(run.finish(), 8, run.out + run.err)
        self.assertIn("요청 %s 은 이미 돌고 있다" % rid, run.out)
        self.assert_untouched("S-27", rid)

    def test_unexpected(self):
        """[S-E] 열린 요청을 확인하는 hook이 예상하지 못한 출력을 내면 멈춤(끝 코드 2, 실행 중인 검증의 worktree·요청 그대로)"""
        rid = self.agent_running("S-27")
        code, out, err = self.judged_by("verify-agent-what.py", "S-27")
        self.assertEqual(code, 2, out + err)
        self.assert_untouched("S-27", rid)


if __name__ == "__main__":
    unittest.main()
