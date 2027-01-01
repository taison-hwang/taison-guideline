"""설치된 herdr-watch --once가 끝난 Orchestrator를 다시 띄우는 때와 그 도구·모델·effort, 다시 띄우지 않는 때를 확인한다.

실행: python3 -B tests/test_watch_restart.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 장부와 설정을 쓰므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule


class RestartTest(installed.WatchedCase):
    def assert_launched(self, moment, model, effort):
        """codex를 그 모델·effort로 한 번 띄웠다"""
        self.assert_ran(moment)
        self.assertRegex(moment.hc, r'(?m)^run .* -m %s .*model_reasoning_effort="%s"' % (model.replace(".", r"\."), effort))

    def test_clear_request(self):
        """재기동하면 이전 Orchestrator의 [CLEAR 요청]을 지움(재기동 메시지를 정리하지 않게)"""
        moment = self.after("holder_lost")
        self.assert_ran(moment)
        self.assertRegex(moment.hc, "(?m)^run ")
        self.assertNotIn(".orchestrator.clear-request", moment.files)

    def test_holder_lost(self):
        """holder_lost로 끝난 Orchestrator를 이전 도구로 재개와 함께 다시 띄움"""
        moment = self.after("holder_lost")
        self.assert_ran(moment)
        self.assertRegex(moment.hc, "(?m)^run --bg --json --outlive-parent --label role=orchestrator .*claude.*"
                                    r"재개 — 이전 Orchestrator\(t50\)가 holder_lost로 끝나")
        self.assertIn("worker-1(t51)", moment.hc)
        self.assertIn("Orchestrator 자동 재기동", moment.files["notify.log"])

    def test_no_second_watcher(self):
        """감시자가 다시 띄운 세션은 감시자를 또 띄우지 않음(환경 HERDR_WATCH=0이 harness.env보다 앞섬)"""
        moment = self.after("holder_lost")
        self.assert_ran(moment)
        self.assertRegex(moment.hc, "(?m)^run ")
        self.assertNotIn("watch/pid", moment.files)

    def test_codex(self):
        """감시자 Codex 재기동은 이전 모델·effort를 보존"""
        self.assert_launched(self.after("codex"), "gpt-6.2-astra", "xhigh")

    def test_limit_over(self):
        """감시자: 한도 때문에 Sol로 뜬 기본값 세션은 한도가 풀리면 Astra/medium으로 다시 띄움"""
        self.assert_launched(self.after("limit over"), "gpt-6.2-astra", "medium")

    def test_limit_reached(self):
        """감시자: Astra 기본값 세션이 한도로 끝나면 Sol/high로 다시 띄움"""
        self.assert_launched(self.after("limit reached"), "gpt-6.2-sol", "high")

    def test_weak_model(self):
        """감시자 하한 미달 모델은 재시도 없이 Commander 보고로 차단"""
        moment = self.after("weak model")
        self.assert_not_launched(moment, "t56")
        self.assertIn("watch/handled.t56", moment.files)
        self.assertRegex(moment.files["pending-decisions.md"], r"\[차단\].*[Tt]erra")

    def test_failed_start(self):
        """Orchestrator 시작 실패는 하향 재기동 없이 Commander에 차단 보고"""
        moment = self.after("failed start")
        self.assert_not_launched(moment, "t57")
        self.assertIn("watch/handled.t57", moment.files)
        self.assertRegex(moment.files["pending-decisions.md"], r"\[차단\].*끝 코드 7")

    def test_once(self):
        """같은 종료는 한 번만 처리"""
        self.assert_not_launched(self.after("failed start again"), "t57")

    def test_killed(self):
        """hc kill은 SIGKILL로 올라가도(reason killed) 다시 띄우지 않음"""
        self.assert_not_launched(self.after("killed"), "t52")

    def test_live(self):
        """살아 있는 세션은 처리 끝으로 표시하지 않음"""
        moment = self.after("live")
        self.assert_not_launched(moment, "t54")
        self.assertNotIn("watch/handled.t54", moment.files)

    def test_too_many(self):
        """한 시간 재기동 상한을 넘으면 띄우지 않고 알림"""
        moment = self.after("too many")
        self.assert_not_launched(moment, "t53")
        self.assertIn("자동 재기동 중단", moment.files["notify.log"])


if __name__ == "__main__":
    unittest.main()
