"""설치된 session-start hook이 규칙 전제를 점검한 기록에 없는 모델을 하네스 보고함에 한 번 알리는지 확인한다.

실행: python3 -B tests/test_model_review.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 시험마다 가짜 HOME과 보고함을 새로 둔다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import subprocess
import unittest

import installed_project as installed
from installed_project import isolated_env, read

setUpModule = installed.setUpModule


class ModelReviewTest(installed.HarnessCase):
    """규칙 재점검: 점검 기록에 없는 모델"""

    def setUp(self):
        super().setUp()
        self.inbox = self.tmp / "inbox"
        self.env = isolated_env(self.tmp / "home", HERDR_HARNESS_INBOX=self.inbox, HERDR_PROJECT="demo", HERDR_TOOL="claude")
        listed = read(installed.project / ".agents/config/reviewed-models.tsv").splitlines()
        self.reviewed = [line.split("\t")[0] for line in listed[1:] if line and not line.startswith("#")]

    def start(self, model, role="worker-1", session="s1", **env):
        """그 모델의 세션 시작 hook을 부르고, hook이 주입한 글을 낸다"""
        payload = {"session_id": session, "transcript_path": str(self.tmp / "t.jsonl"), "source": "startup", "model": model}
        done = subprocess.run([str(installed.project / ".agents/hooks/session-start.sh")], input=json.dumps(payload),
                              env=dict(self.env, HERDR_ROLE=role, **env), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"]

    def reports(self):
        return sorted(self.inbox.iterdir()) if self.inbox.exists() else []

    def test_unreviewed_model_is_reported_once(self):
        """재점검: 점검 기록에 없는 모델로 세션이 뜨면 보고함에 그 모델을 한 번만 남긴다"""
        self.start("claude-never-reviewed-9")
        (report,) = self.reports()
        first = read(report)
        self.assertIn("- 프로젝트: demo", first)
        self.assertIn("claude-never-reviewed-9", first)
        self.start("claude-never-reviewed-9", role="worker-2", session="s2")
        self.assertEqual(self.reports(), [report])
        self.assertEqual(read(report), first)

    def test_each_unreviewed_model_is_reported(self):
        """재점검: 점검 기록에 없는 모델이 둘이면 따로 남긴다"""
        self.start("claude-never-reviewed-9")
        self.start("gpt-never-reviewed-9", session="s2")
        self.assertEqual(len(self.reports()), 2)

    def test_reviewed_model_is_not_reported(self):
        """재점검: 점검 기록에 있는 모델(날짜가 붙은 이름 포함)과 모델을 모르는 시작은 남기지 않는다"""
        self.assertTrue(self.reviewed, "점검 기록이 비었다")
        self.start(self.reviewed[0])
        self.start(self.reviewed[0] + "-20261101", session="s2")
        self.start("", session="s3")
        self.assertEqual(self.reports(), [])

    def test_role_notes_survive_report(self):
        """재점검: 보고함에 남긴 시작에도 역할 안내는 그대로 주입된다"""
        self.assertEqual(self.start("claude-never-reviewed-9"), self.start(self.reviewed[0], session="s2"))

    def test_failed_report_is_retried(self):
        """재점검: 보고함에 남기지 못한 시작도 역할 안내를 주입하고, 다음 시작에 다시 남긴다"""
        blocked = self.write("not-a-folder", "")
        notes = self.start("claude-never-reviewed-9", HERDR_HARNESS_INBOX=str(blocked))
        self.assertEqual(notes, self.start(self.reviewed[0], session="s2"))
        self.assertEqual(self.reports(), [])
        self.start("claude-never-reviewed-9", session="s3")
        self.assertEqual(len(self.reports()), 1)


if __name__ == "__main__":
    unittest.main()
