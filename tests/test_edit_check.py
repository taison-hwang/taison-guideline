"""설치된 check-edit hook이 방금 고친 파일만 빠르게 검사해 실패를 그 자리에서 돌려주는지 확인한다.

실행: python3 -B tests/test_edit_check.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import unittest

import installed_project as installed
from installed_project import read

setUpModule = installed.setUpModule


class EditCheckTest(installed.CheckCase):
    """편집 검사. 빠른 검사는 BAD가 든 파일에서 실패한다. 하네스 프로젝트 저장소의 파일에만 돌므로 파일은 거기에 두고, hook은 다른 저장소에서 부른다"""
    PATCH = "*** Begin Patch\n*** Update File: bad.txt\n@@\n-x\n+BAD\n*** Delete File: gone.txt\n*** End Patch"

    def setUp(self):
        super().setUp()
        self.settings(HERDR_CHECK_FILE_CMD='"! grep -n BAD {files}"')
        self.bad, self.ok = self.project / "bad.txt", self.project / "ok.txt"
        self.bad.write_text("BAD\n")
        self.ok.write_text("ok\n")

    def edit(self, tool, tool_input, **options):
        data = {"tool_name": tool, "tool_input": tool_input}
        if tool == "apply_patch":
            data["cwd"] = str(self.project)
        return self.hook("check-edit.sh", data, **options)

    def assert_returned(self, done):
        """bad.txt의 실패를 에이전트에게 돌려준다(끝 코드 2와 표준 오류)"""
        code, out, err = done
        self.assertEqual((code, out), (2, ""), err)
        self.assertIn("bad.txt", err)
        self.assertIn("1:BAD", err)
        self.assertNotIn("gone.txt", err)

    def test_no_command(self):
        """빠른 검사 명령이 없으면 편집 hook은 통과"""
        self.settings(HERDR_CHECK_FILE_CMD="")
        self.assertEqual(self.edit("Edit", {"file_path": str(self.bad)}), (0, "", ""))

    def test_good_file(self):
        """Claude 편집: 문제 없으면 통과"""
        self.assertEqual(self.edit("Write", {"file_path": str(self.ok)}), (0, "", ""))

    def test_bad_file(self):
        """Claude 편집: 실패하면 끝 코드 2와 출력"""
        self.assert_returned(self.edit("Edit", {"file_path": str(self.bad)}))

    def test_patch(self):
        """Codex apply_patch: 상대 경로를 cwd 기준으로 검사"""
        self.assert_returned(self.edit("apply_patch", {"command": self.PATCH}))

    def test_patch_as_list(self):
        """Codex apply_patch: command 배열도 읽음"""
        self.assert_returned(self.edit("apply_patch", {"command": ["apply_patch", self.PATCH]}))

    def test_good_patch(self):
        """Codex apply_patch: 문제 없는 파일은 통과"""
        self.assertEqual(self.edit("apply_patch", {"command": "*** Begin Patch\n*** Add File: ok.txt\n*** End Patch"}), (0, "", ""))

    def test_orchestrator(self):
        """Orchestrator 편집은 검사하지 않음"""
        self.assertEqual(self.edit("Edit", {"file_path": str(self.bad)}, HERDR_ROLE="orchestrator"), (0, "", ""))

    def test_other_tool(self):
        """다른 도구는 검사하지 않음"""
        self.assertEqual(self.edit("Bash", {"command": "ls"}), (0, "", ""))

    def assert_installed(self, settings, matcher):
        found = [hook["command"] for entry in json.loads(read(installed.project / settings))["hooks"]["PostToolUse"]
                 if entry.get("matcher") == matcher for hook in entry["hooks"]]
        self.assertTrue(any("check-edit.sh" in command for command in found), found)

    def test_claude_matcher(self):
        """hook 설정: Claude 편집 matcher"""
        self.assert_installed(".claude/settings.json", "Edit|Write|MultiEdit|NotebookEdit")

    def test_codex_matcher(self):
        """hook 설정: Codex apply_patch matcher"""
        self.assert_installed(".codex/hooks.json", "^apply_patch$")


if __name__ == "__main__":
    unittest.main()
