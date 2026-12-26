"""설치된 herdr-verify·verify-agent.py가 다른 패치로 다시 부를 때 시작 전 요청은 바꾸고 도는 요청은 그대로 두는지 확인한다.

실행: python3 -B tests/test_verify_agent_new_patch.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
from pathlib import Path
import re
import unittest

import installed_project as installed
from installed_project import read

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule


class NewPatchTest(installed.RequestTableCase):
    """S-04의 요청이 시작되기 전에 패치가 바뀌었다"""
    BEFORE = ("S-01", "S-02", "S-03", "S-17")

    def setUp(self):
        super().setUp()
        self.first = self.opened("S-04")
        self.second = self.opened("S-04", again="b")

    def called_then_changed(self):
        """새 요청의 에이전트가 도는 사이 패치가 또 바뀌어 다시 부른 (새 커밋, 끝 코드, 낸 글)"""
        self.agent_called(self.second, "toolu_s4b")
        self.running = self.request(self.second)
        self.assertEqual(self.running["status"], "running")
        self.progress = Path(self.running["wt"]) / "progress.txt"
        self.progress.write_text("진행\n", encoding="utf-8")
        head = self.changed("S-04", "c")
        code, out, err = self.judge("S-04")
        self.assertEqual(err, "", out)
        return head, code, out

    def test_pending(self):
        """[S-F] 다른 패치로 다시 부르면 시작 전 요청은 줄 없이 superseded, 새 요청을 만듦"""
        self.assertNotEqual(self.second, self.first)
        self.assertCountEqual(self.request_ids("S-04"), [self.first, self.second])
        old, new = self.request(self.first), self.request(self.second)
        self.assertEqual((old["status"], new["status"]), ("superseded", "pending"))
        self.assertNotEqual(old["patch"], new["patch"])
        self.assertEqual(self.verdicts("S-04"), [])
        self.assertEqual(self.decision(self.before_agent("herdr-verify " + self.first, tool_use_id="toolu_s4")), "deny")
        self.assertEqual(self.request(self.first), old)

    def test_running(self):
        """[S-F] 다른 패치가 실행 중이면 닫지 않고 보류(rc 7, 새 요청·줄 없음, 진행 파일 그대로)"""
        head, code, out = self.called_then_changed()
        self.assertEqual(code, 7, out)
        self.assertTrue(out.startswith("[판정] S-04 검증 보류 %s — " % head[:12]), out)
        self.assertIn("(요청 %s)이 돌고 있어" % self.second, out)
        self.assertEqual(self.request(self.second), self.running)
        self.assertEqual(read(self.progress), "진행\n")
        self.assertEqual(self.verdicts("S-04"), [])
        self.assertCountEqual(self.request_ids("S-04"), [self.first, self.second])

    def test_judged(self):
        """[S-F] 그 에이전트가 끝나면 그 패치의 판정이 남고, 보류 안내의 명령으로 그 판정을 봄"""
        _, code, out = self.called_then_changed()
        self.assertEqual(code, 7, out)
        self.assertIsNone(self.agent_stopped(self.second, "toolu_s4b", "지적\n판정: ISSUES"))
        self.assertEqual(self.results("S-04"), [("claude-agent", "ISSUES")])
        (command,) = re.findall(r"herdr-verify --status --sha [0-9a-f]+ S-04", out)
        run = self.spawn(*command.split(), cwd=self.work, PATH="%s:%s" % (self.project / ".agents/bin", self.env["PATH"]))
        self.assertEqual((run.finish(), run.out, run.err), (0, "ISSUES %s %s\n" % (self.running["sha"], self.running["record"]), ""))


if __name__ == "__main__":
    unittest.main()
