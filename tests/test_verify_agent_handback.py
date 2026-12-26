"""설치된 verify-agent.py가 최종 보고를 SubagentHandback 호출로 넘기고 끝난 검증 에이전트의 판정을 그 보고의 마지막 줄로 기록하는지 확인한다.

실행: python3 -B tests/test_verify_agent_handback.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
from pathlib import Path
import unittest

import installed_project as installed
from installed_project import read

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule


class HandbackCase(installed.RequestTableCase):
    BEFORE = ("S-01", "S-02", "S-03", "S-17", "S-04", "S-08", "S-20", "S-21", "S-22", "S-23")

    def passed_with(self, task, rid):
        """그 요청의 PASS 한 줄이 남았고 --status가 그 기록을 낸다. 요청을 낸다"""
        req = self.request(rid)
        self.assertEqual((req["status"], req["result"]), ("done", "PASS"))
        self.assertEqual(self.results(task), [("claude-agent", "PASS")])
        self.assertEqual(self.verify("--status", task), (0, "PASS %s %s\n" % (req["sha"], req["record"]), ""))
        return req


class JudgedTest(HandbackCase):
    def test_verdict(self):
        """[S-D] 최종 보고를 SubagentHandback으로 넘겨 last_assistant_message 없이 끝나면 그 message의 마지막 줄로 판정을 기록(--status도 그 판정)"""
        rid = self.called("S-30", "toolu_s30")
        self.assertIsNone(self.agent_handed_back(rid, "toolu_s30", "항목을 확인했다.\n판정: PASS"))
        self.assertIn("항목을 확인했다", read(Path(self.passed_with("S-30", rid)["record"])))


class NoVerdictLineTest(HandbackCase):
    BEFORE = HandbackCase.BEFORE + ("S-30",)

    def closed_as_error(self, task, rid):
        """돌려보내지 않고 ERROR 한 줄로 끝냈고 worktree를 거뒀다. 기록을 낸다"""
        req = self.request(rid)
        self.assertEqual((req["status"], req["result"], req.get("interim_stops")), ("done", "ERROR", None))
        self.assertEqual(self.results(task), [("claude-agent", "ERROR")])
        self.assertEqual(self.verify_worktrees(task), [])
        return read(Path(req["record"]))

    def test_no_verdict_line(self):
        """[S-D] SubagentHandback으로 끝났는데 그 message의 마지막 줄이 판정 줄이 아니면 돌려보내지 않고 바로 ERROR 한 줄(그 앞 글의 판정 줄은 판정이 아님)"""
        waiting = self.called("S-31", "toolu_s31")
        self.assertIsNone(self.agent_handed_back(waiting, "toolu_s31", "WAITING"))
        quoting = self.called("S-32", "toolu_s32")
        self.assertIsNone(self.agent_handed_back(quoting, "toolu_s32", "보고를 마친다.", before="판정: PASS"))
        self.closed_as_error("S-31", waiting)
        self.assertEqual(self.status("S-32"), "NONE")
        self.assertIn("보고를 마친다", self.closed_as_error("S-32", quoting))


class AfterSentBackTest(HandbackCase):
    BEFORE = HandbackCase.BEFORE + ("S-30", "S-31", "S-32")

    def test_verdict(self):
        """[S-L·S-D] 일반 글로 끝낸 판정 줄 없는 멈춤은 돌려보내고, 이어서 SubagentHandback으로 끝내면 그 앞 글이 아니라 Handback message의 판정을 기록"""
        rid = self.called("S-33", "toolu_s33")
        answer = self.agent_stopped(rid, "toolu_s33", "WAITING")
        self.assertEqual(answer and answer["decision"], "block")
        self.assertIsNone(self.agent_handed_back(rid, "toolu_s33", "DONE-AFTER-WAIT\n판정: PASS", before="WAITING"))
        self.assertEqual(self.passed_with("S-33", rid)["interim_stops"], 1)


if __name__ == "__main__":
    unittest.main()
