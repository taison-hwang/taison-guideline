"""설치된 herdr-session이 Claude 한도 기록을 보고 Orchestrator를 한 단계 아래 모델로 띄우는지와, 같은 절에 있던 worktree·정원 검사를 확인한다.

실행: python3 -B tests/test_claude_limit.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import subprocess
import time
import unittest

import installed_project as installed

setUpModule = installed.setUpModule
FABLE, OPUS = ("claude", "fable", "medium"), ("claude", "opus", "high")


class ClaudeLimitTest(installed.LauncherCase):
    """Claude Orchestrator 기본 Fable/medium, 한도가 차면 Opus/high"""

    def record(self, text):
        self.write("home/.claude/herdr/claude-usage.json", text)

    def used(self, percent, resets_in=3600):
        """상태줄이 남긴 한도 기록. 7일 창은 늘 10%다"""
        now = int(time.time())
        self.record(json.dumps({"saved_at": now, "rate_limits": {
            "five_hour": {"used_percentage": percent, "resets_at": now + resets_in},
            "seven_day": {"used_percentage": 10, "resets_at": now + 3600}}}))

    def test_no_record(self):
        """상태줄 기록이 없으면 Fable/medium"""
        self.assert_agent(*FABLE, "orchestrator", "claude")

    def test_below_limit(self):
        """Claude 한도 40%면 Fable/medium"""
        self.used(40)
        self.assert_agent(*FABLE, "orchestrator", "claude")

    def test_step_down(self):
        """Claude 한도 96%면 Opus/high로 띄우고 알림"""
        self.used(96)
        command, said = self.assert_agent(*OPUS, "orchestrator", "claude")
        self.assertIn("fable 대신 opus/high로 띄운다", said)
        self.assertIn(" HERDR_REQUESTED_MODEL= HERDR_REQUESTED_EFFORT= ", command)

    def test_explicit_model(self):
        """Claude도 명시한 모델은 한도가 차도 바꾸지 않음"""
        self.used(96)
        self.assert_agent(*FABLE, "--model", "fable", "orchestrator", "claude")

    def test_worker(self):
        """Claude 워커는 한도로 바꾸지 않음"""
        self.used(96)
        self.assert_agent("claude", "opus", "medium", "worker-1", "claude")

    def test_reset_window(self):
        """Claude도 재설정이 지난 창은 세지 않음"""
        self.used(99, resets_in=-60)
        self.assert_agent(*FABLE, "orchestrator", "claude")

    def test_broken_record(self):
        """깨진 상태줄 기록은 모름으로 보고 Fable/medium"""
        self.record("not json")
        self.assert_agent(*FABLE, "orchestrator", "claude")


class WorktreeTest(installed.LauncherCase):
    """worktree에서 부른 실행기"""

    def test_project_name(self):
        """worktree에서도 프로젝트 이름 유지"""
        git = ["git", "-C", str(self.project), "-c", "user.email=t@example.invalid", "-c", "user.name=t"]
        for command in (["add", "-A"], ["commit", "-q", "-m", "init"], ["worktree", "add", "-q", "docs/.worktrees/w", "-b", "w"]):
            subprocess.run([*git, *command], check=True)
        command, _ = self.dry_run("worker-1", "claude", program=self.project / "docs/.worktrees/w/.agents/bin/herdr-session")
        self.assertIn(" --label project=demo ", command)
        self.assertIn("HERDR_PROJECT=demo", command.split())


class WorkerLimitTest(installed.LauncherCase):
    """떠 있는 세션이 Commander, Orchestrator, 워커 둘일 때의 정원"""

    def setUp(self):
        super().setUp()
        self.terminals("commander", "orchestrator", "worker-1", "worker-2")

    def test_full(self):
        """워커 상한 초과 거부"""
        self.settings(HERDR_MAX_WORKERS="2")
        self.assert_refused_launch(1, "워커가 이미 2개다", "worker-3", "claude")

    def test_orchestrator_is_not_a_worker(self):
        """Orchestrator는 워커 수에 넣지 않음"""
        self.settings(HERDR_MAX_WORKERS="3")
        done = self.session("worker-3", "claude")
        self.assertEqual((done.returncode, done.stdout), (0, "t99\n"), done.stderr)
        self.assertEqual(len(self.launches()), 1)


if __name__ == "__main__":
    unittest.main()
