"""bin/harness init이 이미 쓰던 프로젝트의 스킬·지침 파일을 지키면서 깔거나, 깔 수 없으면 바꾸기 전에 멈추는지 확인한다.

실행: python3 -B tests/test_existing_project.py
시험마다 자기 임시 폴더의 프로젝트를 쓴다. 새 프로젝트의 모양은 installed_project가 고른 설치본을 읽기만 한다
(HERDR_TEST_PROJECT, 없으면 새로 깐다).
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import re
import unittest

import installed_project as installed
from installed_project import ROOT, count, lines, read

setUpModule = installed.setUpModule


class RefusedInstallTest(installed.HarnessCase):
    """기존 프로젝트 보호: 깔 수 없는 프로젝트"""

    def init_with_same_named_skill(self):
        skill = self.write("proj/.agents/skills/writing-project-docs/SKILL.md", "mine\n")
        self.assert_refused("같은 이름의 스킬이 이미 있다: writing-project-docs", "init", self.tmp / "proj")
        return skill

    def test_same_named_skill(self):
        """같은 이름 스킬이면 init 중단"""
        self.init_with_same_named_skill()

    def test_skill_is_kept(self):
        """그 스킬을 덮어쓰지 않음"""
        skill = self.init_with_same_named_skill()
        self.assertEqual(read(skill), "mine\n")

    def test_sync_without_install(self):
        """미설치 폴더 sync 거부"""
        skill = self.init_with_same_named_skill()
        self.assert_refused("하네스가 설치된 프로젝트가 아니다", "sync", self.tmp / "proj")
        self.assertEqual(read(skill), "mine\n")

    def test_single_marker(self):
        """AGENTS.md에 표시가 한 줄만 있으면 스킬을 복사하기 전에 init 중단"""
        agents = self.write("proj/AGENTS.md", "<!-- harness:begin -->\n")
        self.assert_refused("가운데 한 줄만 있다", "init", self.tmp / "proj")
        self.assertFalse((self.tmp / "proj/.agents/skills").exists())
        self.assertEqual(read(agents), "<!-- harness:begin -->\n")


class ExistingGuidesTest(installed.HarnessCase):
    """기존 프로젝트 보호: 지침 파일이 있던 프로젝트"""

    def setUp(self):
        super().setUp()
        self.project = self.tmp / "proj"
        self.agents = self.write("proj/AGENTS.md", "# 기존 규칙\n- 우리 규칙")
        self.claude = self.write("proj/CLAUDE.md", "# 기존 Claude 규칙\n")
        self.write("proj/sub/CLAUDE.md", "r\n")
        self.write("proj/node_modules/x/AGENTS.md", "n\n")
        self.write("proj/package.json", '{"scripts":{"test":"t","dev":"d"}}\n')
        self.adopt = self.project / "docs/status/adopt-instructions.md"
        self.said = self.harness("init", self.project)

    def test_listed_guides(self):
        """기존 지침: 통합 절차 파일에 하네스 전부터 있던 지침만 적음(node_modules 제외)"""
        listed = [line for line in lines(self.adopt) if re.match(r"- `[^`]*`$", line)]
        self.assertEqual(sorted(listed), ["- `AGENTS.md`", "- `CLAUDE.md`", "- `sub/CLAUDE.md`"])
        self.assertNotIn("node_modules", read(self.adopt))

    def test_check_command(self):
        """기존 지침: 검사 명령 후보를 알리고 파일에도 적음"""
        self.assertIn("검사 명령 후보: npm run test", self.said)
        self.assertIn("npm run test", lines(self.adopt))

    def test_where_to_write_check_command(self):
        """기존 지침: 검사 명령 후보는 프로젝트 지침 파일에 적으라고 안내"""
        told = [line for line in self.said.splitlines() if "검사 명령 후보" in line]
        self.assertEqual(len(told), 1, told)
        self.assertIn(".agents/project/instructions.md", told[0])

    def test_new_project_has_nothing_to_adopt(self):
        """새 프로젝트에는 통합 절차 파일이 없음"""
        status = installed.project / "docs/status"
        self.assertTrue((status / "work-plan.md").is_file())
        self.assertFalse((status / "adopt-instructions.md").exists())

    def test_complete_install(self):
        """표시 없는 기존 AGENTS.md: init이 끝까지 설치"""
        self.assertTrue((self.project / ".agents/harness.version").is_file())

    def test_rules_after_existing_text(self):
        """표시 없는 기존 AGENTS.md: 기존 내용을 두고 끝에 하네스 규칙을 넣음"""
        self.assertTrue(read(self.agents).startswith("# 기존 규칙\n- 우리 규칙\n"), read(self.agents)[:80])
        first_rule = next(line for line in lines(ROOT / "core/AGENTS.core.md") if line)
        self.assertIn(first_rule, lines(self.agents))

    def test_claude_file_without_import(self):
        """기존 CLAUDE.md는 그대로 두고 AGENTS.md를 안 불러오면 알림"""
        self.assertEqual(read(self.claude), "# 기존 Claude 규칙\n")
        self.assertIn("CLAUDE.md가 AGENTS.md를 불러오지 않는다", self.said)

    def test_claude_file_with_import(self):
        """CLAUDE.md가 AGENTS.md를 불러오면 알리지 않고, sync해도 규칙 자리는 하나"""
        self.claude.write_text("# 기존 Claude 규칙\n@AGENTS.md\n", encoding="utf-8")
        self.assertNotIn("CLAUDE.md가", self.harness("sync", self.project))
        self.assertEqual(count("harness:begin", self.agents), 1)


if __name__ == "__main__":
    unittest.main()
