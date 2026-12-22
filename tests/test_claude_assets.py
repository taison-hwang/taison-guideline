"""프로젝트가 .claude에 자기 스킬·에이전트·hook을 두고 쓰던 곳에 bin/harness가 스킬을 잇는 방법과, --adopt가 그 자산을 LLM에 넘기는 범위를 확인한다.

실행: python3 -B tests/test_claude_assets.py
시험마다 자기 임시 폴더에 깐 프로젝트를 쓴다. LLM 자리에는 정해 둔 답을 내는 명령을 둔다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import subprocess
import sys
import unittest

import installed_project as installed
from installed_project import ROOT, read, tree

DEV_FLOW = "---\nname: dev-flow\ndescription: 구현 요청이 오면 서브에이전트에 맡기는 오케스트레이션\n---\n본문\n"


class ClaudeAssetsTest(installed.AdoptCase):
    """.claude의 hook·스킬·에이전트 겹침과 실제 스킬 폴더"""

    def setUp(self):
        super().setUp()
        self.project = self.tmp / "proj"
        self.write("proj/.claude/skills/dev-flow/SKILL.md", DEV_FLOW)
        self.write("proj/.claude/agents/implementer.md", "---\nname: implementer\ndescription: 작업 패키지를 구현한다\n---\n")
        self.write("proj/.claude/hooks/ctx-guard.py", "#!/bin/sh\n")
        self.write("proj/.claude/settings.json",
                   '{"hooks":{"PostToolUse":[{"hooks":[{"type":"command","command":"python3 .claude/hooks/ctx-guard.py"}]}]}}\n')
        self.write("proj/CLAUDE.md", "# 옛 지침\n")
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        self.said = self.harness("init", self.project)
        self.skills = self.project / ".claude/skills"

    def assert_linked(self, *names):
        for name in names:
            self.assertTrue((self.skills / name).is_symlink(), name)
            self.assertEqual(read(self.skills / name / "SKILL.md"), read(self.project / ".agents/skills" / name / "SKILL.md"))

    def adopt_prompt(self):
        """겹침 후보를 넘기는 프롬프트. 답에 바꿀 파일이 없으면 초안 없이 성공한다"""
        self.answer({})
        code, said = self.run_adopt(ROOT / "bin/harness", "sync", "--adopt", self.project)
        self.assertEqual(code, 0, said)
        return read(self.prompt)

    def odd_assets_prompt(self):
        """개인 설정, 모양이 이상한 hook 설정, 읽지 못하는 스킬, 폴더인 에이전트가 있는 프로젝트의 프롬프트"""
        self.write("proj/.claude/settings.local.json",
                   '{"hooks":{"Stop":[{"hooks":[{"type":"command","command":"curl -H token-SECRET-LOCAL"}]}]}}\n')
        self.write("proj/.codex/hooks.json", '{"hooks":{"Stop":[{"hooks":5},{"hooks":[{"command":5}]},"x"],"Bad":7}}\n')
        self.write("proj/.claude/skills/odd/SKILL.md", "").write_bytes(b"\xff\xfe\n")
        (self.project / ".claude/agents/dir.md").mkdir()
        self.answer({})
        code, said = self.run_adopt(sys.executable, "-I", ROOT / "bin/harness-adopt", "propose", self.project, ROOT)
        self.assertEqual(code, 0, said)
        self.assertNotIn("Traceback", said)
        return read(self.prompt)

    def test_linked_one_by_one(self):
        """실제 .claude/skills 폴더면 하네스 스킬을 하나씩 링크(Claude Code가 하네스 스킬을 찾게)"""
        self.assertFalse(self.skills.is_symlink())
        self.assert_linked(*(skill.name for skill in (ROOT / "core/skills").iterdir() if skill.is_dir()))
        self.assertFalse((self.skills / "dev-flow").is_symlink())
        self.assertEqual(read(self.skills / "dev-flow/SKILL.md"), DEV_FLOW)

    def test_init_tells_links(self):
        """init이 스킬 링크를 알림"""
        self.assertIn("링크: .claude/skills", self.said)

    def test_sync_restores_link(self):
        """sync도 빠진 스킬 링크를 다시 놓음"""
        (self.skills / "implementing-with-tdd").unlink()
        self.harness("sync", self.project)
        self.assert_linked("implementing-with-tdd")

    def test_same_named_project_skill(self):
        """같은 이름의 프로젝트 스킬 폴더는 덮어쓰지 않고 알림"""
        mine = self.skills / "writing-project-docs"
        mine.unlink(missing_ok=True)
        mine.mkdir()
        said = self.harness("sync", self.project)
        self.assertFalse(mine.is_symlink())
        self.assertEqual(tree(mine), {})
        self.assertIn("확인 필요: .claude/skills의 writing-project-docs는", said)

    def test_prompt_lists_assets(self):
        """--adopt 프롬프트에 .claude의 스킬·에이전트·hook 등록과 겹침 표 요구"""
        prompt = self.adopt_prompt()
        rules, assets = prompt.split("## 하네스 밖 자산", 1)
        self.assertIn("겹치는 자산", rules)
        for asset in ("dev-flow", "서브에이전트에 맡기는 오케스트레이션", "implementer", "ctx-guard.py"):
            self.assertIn(asset, assets)

    def test_prompt_without_harness_assets(self):
        """하네스가 놓은 스킬 링크·hook은 겹침 후보로 넘기지 않음"""
        prompt = self.adopt_prompt()
        self.assertIn("dev-flow", prompt)
        self.assertNotIn(".claude/skills/running-herdr-autopilot", prompt)
        self.assertNotIn("agents/hooks/context-signal.sh", prompt)

    def test_odd_assets(self):
        """모양이 이상한 hook 설정·읽지 못하는 스킬·폴더인 에이전트가 있어도 adopt는 멈추지 않음"""
        self.assertIn("skills/odd", self.odd_assets_prompt())

    def test_personal_settings(self):
        """개인 설정(settings.local.json)의 hook 명령은 LLM에 넘기지 않음"""
        prompt = self.odd_assets_prompt()
        self.assertIn("ctx-guard.py", prompt)
        self.assertNotIn("SECRET-LOCAL", prompt)

    def test_dangling_link(self):
        """하네스가 더 두지 않는 스킬의 깨진 링크는 sync가 치움"""
        old = self.skills / "old-skill"
        old.symlink_to("../../.agents/skills/old-skill")
        self.harness("sync", self.project)
        self.assertFalse(old.is_symlink())
        self.assert_linked("running-herdr-autopilot")


if __name__ == "__main__":
    unittest.main()
