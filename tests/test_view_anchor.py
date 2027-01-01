"""설치된 herdr-session이 띄울 세션에 보기 패널의 기준을 넘기고, 부른 세션의 표지를 지우는 것을 --dry-run이 낸 명령 줄로 확인한다.

실행: python3 -B tests/test_view_anchor.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule


class AnchorTest(installed.ViewedCase):
    def command(self, *args, **env):
        """성공해야 하는 --dry-run이 낸 명령 줄"""
        code, out, err = self.told().launch(*args, **env)
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out)
        return out

    def test_here(self):
        """--here는 사용자 패널을 기준으로 넘김"""
        for inherited in {}, {"HERDR_VIEW_ANCHOR": "w2:p1"}:  # 보기 패널을 쓰는 세션에서 부르면 그 세션의 기준을 물려받는다
            self.assertIn("HERDR_VIEW_ANCHOR=w9:p1", self.command("--here", "commander", "codex", HERDR_PANE_ID="w9:p1", **inherited))

    def test_child_session(self):
        """자식 세션에 기준 패널 전달"""
        self.assertIn("HERDR_VIEW_ANCHOR=w9:p1", self.command("worker-1", "codex", HERDR_VIEW_ANCHOR="w9:p1", HERDR_PANE_ID="w0:p0"))

    def test_here_inside_terminal(self):
        """hc 터미널 안의 --here는 기준을 만들지 않음"""
        self.assertNotIn("HERDR_VIEW_ANCHOR", self.command("--here", "commander", "codex", HC_TERMINAL_ID="t5", HERDR_PANE_ID="w0:p0"))

    def test_inherited_marks(self):
        """띄울 때 부모 Claude 세션 표지와 낡은 패널 ID를 지움"""
        self.assertRegex(self.command("worker-1", "claude", CLAUDE_CODE_CHILD_SESSION="1"), "-u CLAUDE_CODE_CHILD_SESSION .*-u HERDR_PANE_ID")

    def test_own_compact_window(self):
        """지운 뒤에도 자기 compact 값은 넘김"""
        self.assertIn("CLAUDE_CODE_AUTO_COMPACT_WINDOW=", self.command("worker-1", "claude"))


if __name__ == "__main__":
    unittest.main()
