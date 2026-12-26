"""설치된 herdr-clean이 도는 내장 Agent 검증 요청의 worktree를 두고, 수명이 지나면 닫고 거두는지 확인한다.

실행: python3 -B tests/test_verify_agent_reclaim.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
from pathlib import Path
import unittest

import installed_project as installed

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule


class ReclaimTest(installed.RequestTableCase):
    """S-08의 검증 에이전트가 돌고 있다"""
    BEFORE = ("S-01", "S-02", "S-03", "S-17", "S-04")
    PLACE = "verify/demo/worker-13-S-08"

    def setUp(self):
        super().setUp()
        self.rid = self.called("S-08", "toolu_s8")
        self.running = self.request(self.rid)

    def clean(self, *args):
        """herdr-clean이 낸 줄들과 표준 오류"""
        code, out, err = self.call("bin/herdr-clean", *args, cwd=self.work)
        self.assertEqual(code, 0, out + err)
        return out.splitlines(), err

    def assert_running(self):
        """요청은 그대로 돌고 있고 그 worktree도 있다"""
        self.assertEqual(self.running["status"], "running")
        self.assertEqual(self.request(self.rid), self.running)
        self.assertTrue(Path(self.running["wt"]).is_dir())
        self.assertEqual(self.verdicts("S-08"), [])

    def test_alive(self):
        """[S-J] 수명 안의 실행 중 요청은 herdr-clean이 두고"""
        said, err = self.clean()
        self.assertEqual(err, "")
        self.assertIn("쓰는 중이라 둔다(내장 Agent 검증 요청): " + self.PLACE, said)
        self.assert_running()

    def test_hook_failed(self):
        """[S-J] 요청 상태를 묻지 못하면(hook 실패) herdr-clean은 검증 worktree를 지우지 않고 알림"""
        self.clean()
        hook = self.project / ".agents/hooks/verify-agent.py"
        off = hook.rename(self.tmp / "va.off")
        said, _ = self.clean()
        off.rename(hook)
        self.assertIn("요청 상태를 확인하지 못해 둔다(verify-agent.py reclaim 끝 코드 2): " + self.PLACE, said)
        self.assert_running()

    def test_settings_changed(self):
        """[S-E] 실행 중인 요청은 설정이 바뀌어도 모델을 바꾸지 않음"""
        self.clean()
        self.settings(HERDR_VERIFIER_MODEL="opus")
        code, out, err = self.judge("S-08")
        self.settings(HERDR_VERIFIER_MODEL="")
        self.assertEqual((code, err), (8, ""), out)
        self.assertIn("요청 %s 은 이미 돌고 있다" % self.rid, out)
        self.assertEqual(self.running["model"], "fable")
        self.assert_running()

    def test_expired(self):
        """[S-J] --dry-run은 바꾸지 않고, 수명이 지난 실행 중 요청은 ERROR 한 줄로 닫고 거두며 거둔 크기를 보고"""
        self.clean()
        (Path(self.running["wt"]) / "big.bin").write_bytes(bytes(2 * 1048576))
        self.age(self.rid, -5)
        self.running = self.request(self.rid)
        gone = "지움: %s (2MB)" % self.PLACE
        said, err = self.clean("--dry-run")
        self.assertEqual(err, "")
        self.assertIn(gone, said)
        self.assert_running()
        said, err = self.clean()
        self.assertEqual(err, "")
        self.assertIn(gone, said)
        self.assertEqual(self.request(self.rid)["status"], "expired")
        self.assertEqual(self.verify_worktrees("S-08"), [])
        self.assertEqual(self.results("S-08"), [("claude-agent", "ERROR")])


if __name__ == "__main__":
    unittest.main()
