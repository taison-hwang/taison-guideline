"""설치된 herdr-verify가 내장 Agent 검증을 쓸 수 없으면(에이전트 정의·hook 없음) claude -p로 돌아가지 않고 보류하는지 확인한다.

실행: python3 -B tests/test_verify_agent_unavailable.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import unittest

import installed_project as installed
from installed_project import read

setUpModule = installed.setUpModule


class UnavailableTest(installed.FellBackCase):
    def setUp(self):
        super().setUp()
        self.hook = self.project / ".agents/hooks/verify-agent.py"
        self.definition = self.project / ".claude/agents/herdr-verifier.md"

    def held(self, task, *reasons, **env):
        """보류로 끝난다(끝 코드 7, 그 까닭). 검증 도구를 띄우지 않고, 판정·ERROR 줄도 요청도 검증 worktree도 남기지 않는다"""
        before, requests = self.verifications(), self.request_ids()
        code, out, err = self.judge(task, **env)
        self.assertEqual(code, 7, out + err)
        self.assertIn("[판정] %s 검증 보류" % task, out)
        for reason in reasons:
            self.assertIn(reason, out)
        self.assertEqual(self.verifications(), before)
        self.assertEqual(self.request_ids(), requests)
        self.assertEqual(self.verdicts(task), [])
        self.assertEqual(self.verify_worktrees(task), [])

    def held_without_definition(self):
        """claude로 검증하는 V-66이 에이전트 정의가 없어 보류됐다. 정의는 되돌린다"""
        self.settings(HERDR_VERIFIER_TOOL="claude")
        self.commit(self.work, {"ag7.txt": "ag7\n"})
        kept = self.definition.rename(self.tmp / "hv.md")
        self.held("V-66", "herdr-verifier", "검증 에이전트 정의(.claude/agents/herdr-verifier.md)가 없다")
        kept.rename(self.definition)

    def test_hook_after_codex(self):
        """codex 실패 뒤 hook을 쓸 수 없어 보류(끝 코드 7)해도 검증 worktree를 남기지 않음"""
        self.commit(self.work, {"ag22.txt": "ag22\n"})
        self.hook.chmod(0o644)
        refused = self.refused()
        self.held("V-82", "실행 권한", PATH=self.refusing)
        self.assertEqual(self.refused(), refused + 1)

    def test_no_definition(self):
        """검증 에이전트 정의가 없으면 -p로 돌아가지 않고 보류(끝 코드 7, 횟수·ERROR 없음)"""
        self.held_without_definition()

    def test_no_hook(self):
        """검증 hook이 없으면 -p로 돌아가지 않고 보류"""
        self.held_without_definition()
        path = self.project / ".claude/settings.json"
        settings = json.loads(read(path))
        del settings["hooks"]["SubagentStop"]
        path.write_text(json.dumps(settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self.held("V-66", "검증 관리 hook")

    def test_not_executable(self):
        """검증 hook에 실행 권한이 없으면 보류(요청을 만들지 않음)"""
        self.settings(HERDR_VERIFIER_TOOL="claude")
        self.commit(self.work, {"ag9.txt": "ag9\n"})
        self.hook.chmod(0o644)
        self.held("V-68", "실행 권한")


if __name__ == "__main__":
    unittest.main()
