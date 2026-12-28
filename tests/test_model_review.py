"""설치된 session-start hook이 규칙 전제를 점검한 기록에 없는 모델을 하네스 보고함에 한 번 알리는지 확인한다.

실행: python3 -B tests/test_model_review.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 시험마다 가짜 HOME과 보고함을 새로 둔다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import os
import subprocess
import unittest

import installed_project as installed
from installed_project import WAIT_SECONDS, isolated_env, read, wait_until

setUpModule = installed.setUpModule


REVIEWED, UNREVIEWED = "claude-opus-5-5", "claude-never-reviewed-9"


class ModelReviewTest(installed.HarnessCase):
    """규칙 재점검: 점검 기록에 없는 모델"""

    def setUp(self):
        super().setUp()
        self.inbox = self.tmp / "inbox"
        self.handoff = self.tmp / "home/.claude/herdr/handoff/demo"
        self.log = self.handoff / "model-review.log"
        self.env = isolated_env(self.tmp / "home", HERDR_HARNESS_INBOX=self.inbox, HERDR_PROJECT="demo", HERDR_TOOL="claude")

    def start(self, model, role="worker-1", session="s1"):
        """그 모델의 세션 시작 hook을 부르고, hook이 주입한 글을 낸다"""
        payload = {"session_id": session, "transcript_path": str(self.tmp / "t.jsonl"), "source": "startup", "model": model}
        done = subprocess.run([str(installed.project / ".agents/hooks/session-start.sh")], input=json.dumps(payload),
                              env=dict(self.env, HERDR_ROLE=role), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8", timeout=WAIT_SECONDS)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"]

    def asked(self):
        """보고를 남기고 표식을 둔 모델들. 떼어 낸 보고가 끝난 뒤에 본다"""
        return sorted(p.name[len(".model-review."):] for p in self.handoff.glob(".model-review.*"))

    def reports(self, finished):
        """떼어 돌린 보고 finished번이 모두 끝나기를 기다려(끝날 때마다 기록에 한 줄을 적는다) 보고함의 파일들을 낸다"""
        if finished:
            wait_until("보고 %d번이 끝남" % finished, lambda: self.log.exists() and len(read(self.log).splitlines()) == finished)
        return sorted(self.inbox.iterdir()) if self.inbox.is_dir() else []

    def test_unreviewed_model_is_reported_once(self):
        """재점검: 점검 기록에 없는 모델로 세션이 뜨면 보고함에 그 모델을 고장이 아닌 알림으로 한 번만 남긴다"""
        self.start(UNREVIEWED)
        (report,) = self.reports(1)
        first = read(report)
        self.assertTrue(first.startswith("# 하네스 알림: model-review\n"), first)
        self.assertIn("- 프로젝트: demo", first)
        self.assertIn(UNREVIEWED, first)
        self.log.unlink()
        self.start(UNREVIEWED, role="worker-2", session="s2")
        self.assertFalse(self.log.exists(), "같은 모델의 보고를 다시 띄웠다")
        self.assertEqual(read(report), first)

    def test_each_unreviewed_model_is_reported(self):
        """재점검: 점검 기록에 없는 모델이 둘이면 따로 남긴다"""
        self.start(UNREVIEWED)
        self.start("gpt-never-reviewed-9", session="s2")
        self.assertEqual(len(self.reports(2)), 2)

    def test_reviewed_model_is_not_reported(self):
        """재점검: 점검한 모델(공급자·날짜·판·창 크기 표기가 붙은 이름 포함)과 모델을 모르거나 이름 꼴이 아닌 시작은 남기지 않는다"""
        names = (REVIEWED, REVIEWED + "-20261101", REVIEWED + "[1m]", "us.anthropic." + REVIEWED + "-20261101-v1:0",
                 "gpt-6.1-sol-2026-11-01", "", "a\x00b", "x" * 300)
        for n, model in enumerate(names):
            self.start(model, session="s%d" % n)
        self.assertFalse(self.log.exists(), "보고를 띄웠다")

    def test_longer_name_is_another_model(self):
        """재점검: 점검한 이름의 앞뒤로 이름이 더 이어지는 다른 모델은 점검한 모델로 치지 않는다"""
        for n, model in enumerate((REVIEWED + "0", "gpt-6.1-sol-mini", "preview-" + REVIEWED)):
            self.start(model, session="s%d" % n)
        self.assertEqual(len(self.reports(3)), 3)
        self.assertEqual(self.asked(), ["claude-opus-5-50", "gpt-6.1-sol-mini", "preview-claude-opus-5-5"])

    def test_role_notes_survive_report(self):
        """재점검: 보고함에 남긴 시작에도 역할 안내는 그대로 주입된다"""
        self.assertEqual(self.start(UNREVIEWED), self.start(REVIEWED, session="s2"))
        self.reports(1)

    def test_unfinished_report_does_not_hold_the_start(self):
        """재점검: 보고가 끝나지 않아도 세션 시작은 역할 안내를 주입하고 끝난다(hook의 시간 제한 안)"""
        self.start(UNREVIEWED)
        (report,) = self.reports(1)
        report.unlink()
        os.mkfifo(report)  # 읽는 쪽이 열릴 때까지, 같은 보고에 시각을 더하려는 보고 명령이 여기서 멈춘다
        (self.handoff / (".model-review." + UNREVIEWED)).unlink()
        try:
            notes = self.start(UNREVIEWED, session="s2")
        finally:
            reader = os.open(report, os.O_RDONLY | os.O_NONBLOCK)
            self.addCleanup(os.close, reader)
        self.assertEqual(notes, self.start(REVIEWED, session="s3"))

        def added():
            try:
                return os.read(reader, 1000)
            except BlockingIOError:
                return b""
        self.assertIn("다시 남", wait_until("멈췄던 보고가 이어짐", added).decode())
        self.reports(2)

    def test_failed_report_is_retried(self):
        """재점검: 보고함에 남기지 못한 모델은 표식을 두지 않고, 다음 시작에 다시 남긴다"""
        self.inbox.write_text("")
        self.assertEqual(self.start(UNREVIEWED), self.start(REVIEWED, session="s2"))
        wait_until("남기지 못한 보고가 끝남", lambda: self.log.exists() and read(self.log))
        self.assertEqual((self.asked(), self.reports(0)), ([], []))
        self.inbox.unlink()
        self.start(UNREVIEWED, session="s3")
        self.assertEqual(len(self.reports(2)), 1)
        self.assertEqual(self.asked(), [UNREVIEWED])


if __name__ == "__main__":
    unittest.main()
