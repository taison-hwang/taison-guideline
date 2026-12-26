"""설치된 verify-agent.py가 판정 줄 없이 멈춘 검증 에이전트를 상한까지 돌려보내고, 그 뒤나 이어 갈 수 없는 멈춤은 ERROR로 닫는지 확인한다.

실행: python3 -B tests/test_verify_agent_sent_back.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
from pathlib import Path
import unittest

import installed_project as installed
from installed_project import read

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule


class SentBackCase(installed.RequestTableCase):
    BEFORE = ("S-01", "S-02", "S-03", "S-17", "S-04", "S-08")

    def sent_back(self, rid, tool_use_id, message, stops):
        """그 글로 멈춘 에이전트를 돌려보냈다. 요청은 stops번째 멈춤을 적은 채 돌고 있고 worktree도 있으며 줄은 없다. 돌려보낸 까닭을 낸다"""
        before = self.request(rid)
        answer = self.agent_stopped(rid, tool_use_id, message)
        self.assertEqual(answer and answer["decision"], "block")
        req = self.request(rid)
        self.assertEqual((req["status"], req["interim_stops"], req["interim_message"]), ("running", stops, message))
        self.assertEqual({k: v for k, v in req.items() if not k.startswith("interim_")}, {k: v for k, v in before.items() if not k.startswith("interim_")})
        self.assertEqual(read(Path(req["wt"]) / ".herdr-owner"), "agent:%s\n" % rid)
        self.assertEqual(self.verdicts(req["task"]), [])
        return answer["reason"]

    def closed_as_error(self, task, rid, *texts):
        """그 요청은 ERROR 한 줄로 끝났고 worktree를 거뒀으며, 기록에 그 글들이 있다"""
        req = self.request(rid)
        self.assertEqual((req["status"], req["result"]), ("done", "ERROR"))
        self.assertEqual(self.results(task), [("claude-agent", "ERROR")])
        self.assertEqual(self.verify_worktrees(task), [])
        for text in texts:
            self.assertIn(text, read(Path(req["record"])))


class FirstStopTest(SentBackCase):
    def setUp(self):
        super().setUp()
        self.rid = self.called("S-20", "toolu_s20")

    def waiting(self):
        return self.sent_back(self.rid, "toolu_s20", "I'll wait for the queued job notification.", 1)

    def test_first(self):
        """[S-L] 판정 줄 없는 첫 멈춤은 닫지 않고 돌려보냄(block, 이유에 전경 대기·판정: BLOCKED. running·worktree 그대로, 줄 없음)"""
        reason = self.waiting()
        self.assertIn("전경에서", reason)
        self.assertIn("판정: BLOCKED", reason)
        self.assertEqual(self.status("S-20"), "NONE")

    def test_then_judged(self):
        """[S-L·S-D] 돌려보낸 뒤 판정 줄로 끝나면 그 판정을 기록(중간 멈춤 뒤의 PASS를 버리지 않음)"""
        self.waiting()
        self.assertIsNone(self.agent_stopped(self.rid, "toolu_s20", "대기열 실행이 끝나 확인했다.\n판정: PASS"))
        req = self.request(self.rid)
        self.assertEqual((req["status"], req["result"]), ("done", "PASS"))
        self.assertEqual(self.results("S-20"), [("claude-agent", "PASS")])
        self.assertEqual(self.verify("--status", "S-20"), (0, "PASS %s %s\n" % (req["sha"], req["record"]), ""))
        self.assertEqual(self.verify_worktrees("S-20"), [])


class LimitTest(SentBackCase):
    BEFORE = SentBackCase.BEFORE + ("S-20",)

    def setUp(self):
        super().setUp()
        self.rid = self.called("S-21", "toolu_s21")

    def stopped_twice(self):
        self.sent_back(self.rid, "toolu_s21", "대기열을 기다린다.", 1)
        self.sent_back(self.rid, "toolu_s21", "아직 기다린다.", 2)

    def test_up_to_limit(self):
        """[S-L] 상한(2번)까지는 돌려보내고 닫지 않음"""
        self.stopped_twice()

    def test_over_limit(self):
        """[S-L] 상한을 넘겨 판정 줄 없이 멈추면 돌려보내지 않고 ERROR 한 줄로 닫음(worktree 지움)"""
        self.stopped_twice()
        self.assertIsNone(self.agent_stopped(self.rid, "toolu_s21", "아직도 기다린다."))
        self.closed_as_error("S-21", self.rid, "판정 줄을 남기지 않았다", "아직도 기다린다")


class NotSentBackTest(SentBackCase):
    BEFORE = SentBackCase.BEFORE + ("S-20", "S-21")

    def test_misled_or_expired(self):
        """[S-L] 받은 프롬프트가 다르거나 수명이 지난 요청은 판정 줄 없이 멈춰도 돌려보내지 않고 바로 ERROR"""
        misled = self.called("S-22", "toolu_s22")
        self.assertIsNone(self.agent_stopped(misled, "toolu_s22", "대기열을 기다린다.", "작성자가 바꾼 프롬프트"))
        expired = self.called("S-23", "toolu_s23")
        self.age(expired, -5)
        self.assertIsNone(self.agent_stopped(expired, "toolu_s23", "대기열을 기다린다."))
        self.closed_as_error("S-22", misled, "프롬프트가 준비된 것과 다르다")
        self.closed_as_error("S-23", expired, "판정 줄을 남기지 않았다")


if __name__ == "__main__":
    unittest.main()
