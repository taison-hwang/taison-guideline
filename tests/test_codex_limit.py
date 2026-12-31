"""설치된 herdr-session이 Codex 한도 기록을 보고 Orchestrator를 한 단계 아래 모델로 띄우는지, sync가 그 대체를 막는 설정을 알리는지 확인한다.

실행: python3 -B tests/test_codex_limit.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import time
import unittest

import installed_project as installed
from installed_project import isolated_env, read, set_setting

setUpModule = installed.setUpModule
ASTRA, SOL = ("codex", "gpt-6.2-astra", "medium"), ("codex", "gpt-6.2-sol", "high")


class CodexLimitTest(installed.LauncherCase):
    """Codex Orchestrator 기본 Astra, 한도가 차면 Sol/high"""

    def used(self, percent, resets_in=3600):
        """codex가 마지막으로 남긴 한도 기록. 크레딧 잔액은 0이다"""
        limits = {"limit_id": "codex", "primary": {"used_percent": percent, "window_minutes": 10080, "resets_at": int(time.time()) + resets_in},
                  "secondary": None, "credits": {"has_credits": False, "balance": "0"}}
        event = {"type": "event_msg", "payload": {"type": "token_count", "rate_limits": limits}}
        self.write("codex/sessions/2026/12/03/rollout-o.jsonl", json.dumps(event, separators=(",", ":")) + "\n")

    def test_no_record(self):
        """한도 기록이 없으면 Astra/medium"""
        self.assert_agent(*ASTRA, "orchestrator", "codex")

    def test_below_limit(self):
        """한도 30%(크레딧 잔액 0이어도)는 Astra/medium"""
        self.used(30)
        self.assert_agent(*ASTRA, "orchestrator", "codex")

    def test_step_down(self):
        """한도 96%면 Sol/high로 띄우고 알림"""
        self.used(96)
        self.assertIn("gpt-6.2-sol/high로 띄운다", self.assert_agent(*SOL, "orchestrator", "codex")[1])

    def test_requested_stays_empty(self):
        """Sol로 바꿔도 요청 기록은 기본값(비움)으로 남겨 재기동 때 다시 고름"""
        self.used(96)
        self.assertIn(" HERDR_REQUESTED_MODEL= HERDR_REQUESTED_EFFORT= ", self.assert_agent(*SOL, "orchestrator", "codex")[0])

    def test_explicit_model(self):
        """명시한 모델은 한도가 차도 바꾸지 않음"""
        self.used(96)
        command, _ = self.assert_agent(*ASTRA, "--model", "gpt-6.2-astra", "orchestrator", "codex")
        self.assertIn(" HERDR_REQUESTED_MODEL=gpt-6.2-astra ", command)

    def test_claude_orchestrator(self):
        """Claude Orchestrator는 codex 한도와 무관"""
        self.used(96)
        self.assert_agent("claude", "fable", "medium", "orchestrator", "claude")

    def test_worker(self):
        """워커는 codex 한도로 바꾸지 않음"""
        self.used(96)
        self.assert_agent("codex", "gpt-6.1-sol", "high", "worker-1", "codex")

    def test_reset_window(self):
        """재설정이 지난 한도는 세지 않음"""
        self.used(99, resets_in=-60)
        self.assert_agent(*ASTRA, "orchestrator", "codex")

    def test_configured_limit(self):
        """harness.env의 HERDR_ORCHESTRATOR_LIMIT_PCT를 기준으로 씀"""
        self.used(30)
        self.settings(HERDR_ORCHESTRATOR_LIMIT_PCT="25")
        self.assert_agent(*SOL, "orchestrator", "codex")

    def test_empty_limit(self):
        """한도 기준을 비우면 95%로 봄(30%면 Astra)"""
        self.settings(HERDR_ORCHESTRATOR_LIMIT_PCT="")
        self.used(30)
        self.assert_agent(*ASTRA, "orchestrator", "codex")
        self.used(95)
        self.assert_agent(*SOL, "orchestrator", "codex")

    def test_effort_only(self):
        """effort만 정했으면 한도가 차도 그 effort로 Sol"""
        self.used(96)
        self.settings(HERDR_ORCHESTRATOR_EFFORT="xhigh")
        command, _ = self.assert_agent("codex", "gpt-6.2-sol", "xhigh", "orchestrator", "codex")
        self.assertIn(" HERDR_REQUESTED_MODEL= HERDR_REQUESTED_EFFORT=xhigh ", command)

    def test_configured_model(self):
        """harness.env에 적은 모델은 한도가 차도 그대로"""
        self.used(96)
        self.settings(HERDR_ORCHESTRATOR_TOOL="codex", HERDR_ORCHESTRATOR_MODEL="gpt-6.2-astra")
        self.assert_agent(*ASTRA, "orchestrator")

    def test_verifier_reads_the_same_record(self):
        """herdr-verify도 같은 한도 읽기를 씀"""
        verify = read(installed.project / ".agents/bin/herdr-verify")
        self.assertIn("h.codex_used_pct()", verify)
        self.assertNotRegex(verify, "(?m)^def codex_used_pct")


class SyncNoticeTest(installed.HarnessCase):
    """harness sync: 한도 대체를 막는 설정"""
    NOTICE = "HERDR_ORCHESTRATOR_MODEL을 적어 두어"

    def harness(self, *args, **options):
        return super().harness(*args, env=isolated_env(self.tmp / "home"), **options)

    def test_empty_model(self):
        """모델을 비운 설치는 sync가 한도 대체 알림을 내지 않음"""
        self.assertNotIn(self.NOTICE, self.harness("sync", self.installed()))

    def test_configured_model(self):
        """옛 설치처럼 모델을 적어 두면 sync가 한도 대체를 쓰지 않는다고 알림"""
        folder = self.installed()
        set_setting(folder, "HERDR_ORCHESTRATOR_MODEL", "fable")
        self.assertIn(self.NOTICE, self.harness("sync", folder))


if __name__ == "__main__":
    unittest.main()
