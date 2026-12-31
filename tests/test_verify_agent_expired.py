"""설치된 herdr-verify·verify-agent.py가 수명이 지난 요청과 끝난 요청을 부르거나 다시 만들 때 줄을 바르게 남기고 닫는지 확인한다.

실행: python3 -B tests/test_verify_agent_expired.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
from pathlib import Path
import unittest
from unittest import mock

import installed_project as installed
from installed_project import read

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule


class ExpiredCase(installed.RequestTableCase):
    def call_denied(self, rid, tool_use_id, reason):
        """그 요청을 부르면 그 까닭으로 거부한다. 까닭은 hook이 낸 JSON 글 그대로에서도 읽힌다(\\u로 바꿔 적지 않는다)"""
        spawn, runs = self.spawn, []
        with mock.patch.object(self, "spawn", lambda *command, **options: runs.append(spawn(*command, **options)) or runs[-1]):
            answer = self.before_agent("herdr-verify " + rid, tool_use_id=tool_use_id)
        self.assertEqual(self.decision(answer), "deny")
        self.assertIn(reason, answer["permissionDecisionReason"])
        (run,) = runs
        self.assertIn(reason, run.out)

    def reopened(self, task, rid, *flags):
        """다시 부르니 수명이 지난 앞 요청 rid를 닫고, 새 검증 worktree에 시작 전인 새 요청을 만들었다. 새 요청의 ID를 낸다"""
        new, out = self.requested(task, *flags)
        self.assertNotEqual(new, rid)
        self.assertIn('prompt "herdr-verify %s"' % new, out)
        self.assertEqual(self.request(rid)["status"], "expired")
        self.assertEqual(self.request(new)["status"], "pending")
        self.assertCountEqual(self.request_ids(task), [rid, new])
        self.assertEqual(read(self.verify_folder(task) / ".herdr-owner"), "agent:%s\n" % new)
        return new


class CalledTest(ExpiredCase):
    def test_expired(self):
        """[S-B] 수명이 지난 시작 전 요청을 부르면 거부하고 줄 없이 닫음(검증 worktree 지움)"""
        rid = self.opened("S-01")
        self.assertTrue(self.verify_worktrees("S-01"))
        self.age(rid, -5)
        self.call_denied(rid, "toolu_s1", "만료된 검증 요청이다")
        self.assertEqual(self.request(rid)["status"], "expired")
        self.assertFalse(Path(self.request(rid)["wt"]).exists())
        self.assertEqual(self.verify_worktrees("S-01"), [])
        self.assertEqual(self.verdicts("S-01"), [])


class DoneTest(ExpiredCase):
    BEFORE = ("S-01",)

    def test_called(self):
        """[S-B] 끝난 요청(done)을 부르면 거부"""
        (rid,) = self.request_ids("V-60")
        req = self.request(rid)
        self.assertEqual((req["task"], req["status"], req["result"]), ("V-60", "done", "PASS"))
        self.call_denied(rid, "toolu_x", "끝난 검증 요청이다(상태 done)")
        self.assertEqual(self.request(rid), req)


class RunningExpiredTest(ExpiredCase):
    """S-02의 검증 에이전트가 판정 없이 요청의 수명을 넘겼다"""
    BEFORE = ("S-01",)

    def setUp(self):
        super().setUp()
        self.rid = self.called("S-02", "toolu_s2")
        self.age(self.rid, -5)

    def test_asked_again(self):
        """[S-E] 수명이 지난 실행 중 요청은 다시 부를 때 ERROR 한 줄로 닫고 새 요청을 만듦"""
        self.reopened("S-02", self.rid)
        self.assertEqual(self.results("S-02"), [("claude-agent", "ERROR")])

    def test_stopped_late(self):
        """[S-D] 수명 상한으로 닫힌 요청의 늦은 종료는 무시(줄 하나 그대로, 새 요청 그대로)"""
        new = self.reopened("S-02", self.rid)
        rows, requests = self.verdicts("S-02"), [self.request(rid) for rid in (self.rid, new)]
        self.assertIsNone(self.agent_stopped(self.rid, "toolu_s2", "판정: PASS"))
        self.assertEqual([row[7] for row in rows], ["ERROR"])
        self.assertEqual(self.verdicts("S-02"), rows)
        self.assertEqual([self.request(rid) for rid in (self.rid, new)], requests)
        self.assertEqual(read(Path(requests[1]["wt"]) / ".herdr-owner"), "agent:%s\n" % new)


class PendingExpiredTest(ExpiredCase):
    BEFORE = ("S-01", "S-02")

    def test_asked_again(self):
        """[S-E] 수명이 지난 시작 전 요청은 다시 부를 때 줄 없이 닫고 새 요청을 만듦"""
        rid = self.opened("S-03")
        self.age(rid, -5)
        self.reopened("S-03", rid)
        self.assertEqual(self.verdicts("S-03"), [])


class NextCallTest(ExpiredCase):
    BEFORE = ("S-01", "S-02", "S-03")

    def test_background_flag(self):
        """[S-E] 수명이 지난 시작 전 요청은 다음 호출(--bg도 전경과 같이)이 줄 없이 닫고 worktree를 거둔 뒤 새 요청(send 0, 남은 프로세스 0), README도 그렇게 적음"""
        rid = self.opened("S-17")
        self.age(rid, -5)
        self.hc_log.write_text("")
        self.reopened("S-17", rid, "--bg")
        self.give(1, lambda: False)
        self.assertEqual(self.verdicts("S-17"), [])
        self.assertEqual(read(self.hc_log), "")
        self.assertEqual(self.background(), [])
        self.assertIn("사용 기한이라 지나도 저절로 닫히지 않고", read(installed.ROOT / "README.md"))


if __name__ == "__main__":
    unittest.main()
