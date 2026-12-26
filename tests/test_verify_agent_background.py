"""설치된 herdr-verify·herdr-report가 뒤에서 돌던 검증이 내장 Agent로 넘어가거나 열린 요청을 만나면 Agent 호출문을 내지 않고 보류하는지 확인한다.

실행: python3 -B tests/test_verify_agent_background.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed
from installed_project import read

setUpModule = installed.setUpModule


class BackgroundCase(installed.FellBackCase):
    def settled(self, task, text):
        """이 세션이 그 글을 30초 안에 받고, 2초 더 지난 때 그 검증이 거둬져 있다. 받은 글은 그 하나고 요청도 호출문도 없다. 그 글을 낸다"""
        self.within_sent("t13", text)
        self.give(2, lambda: False)
        self.assert_no_request(task)
        self.by_then(not self.verify_worktrees(task), "검증 worktree를 거둠: %s" % self.verify_worktrees(task))
        self.by_then(not self.verifying(), "뒤에서 돌던 검증이 끝남")
        self.background_done()
        self.assert_no_request(task)
        (told,) = self.sent("t13")
        return told

    def assert_no_request(self, task):
        """그 작업의 요청을 만들지 않았고, 부르라는 글도 [완료]도 보내지 않았다"""
        self.assertEqual(self.request_ids(task), [])
        self.assert_not_sent("herdr-verify hv.")
        self.assertEqual(self.sent("t9", "[완료]"), [])


class OpenRequestTest(BackgroundCase):
    """codex 실패로 넘어간 V-77의 시작 전 요청이 열려 있다"""

    def setUp(self):
        super().setUp()
        self.commit(self.work, {"ag17.txt": "ag17\n"})
        self.rid, _ = self.fell_back("V-77")
        self.req = self.request(self.rid)
        self.hc_log.write_text("")

    def test_background_flag(self):
        """[S-G] codex 실패로 넘어간 요청이 열려 있으면 --bg도 전경과 같이 그 요청을 안내(끝 코드 8, 뒤로 떼지 않음, codex 다시 안 띄움, send 0)"""
        refused = self.refused()
        code, out, err = self.judge("V-77", "--bg", PATH=self.refusing)
        self.assertEqual(code, 8, out + err)
        self.assertIn("요청 %s\n" % self.rid, out)
        self.assertIn('prompt "herdr-verify %s"' % self.rid, out)
        self.give(1, lambda: False)
        self.assertEqual(self.refused(), refused)
        self.assertEqual(read(self.hc_log), "")
        self.assertEqual(self.background(), [])
        self.assertEqual(self.request(self.rid), self.req)

    def test_met_in_background(self):
        """[S-G] 뒤 실행(--bg로 뗀 것·관문이 띄운 것)이 열린 요청을 만나면 Agent 호출문 없이 보류(끝 코드 7, --bg는 그 보류를 알림), 요청은 그대로"""
        head = self.commit(self.work, {"ag21.txt": "ag21\n"})
        rid, _ = self.fell_back("V-81")
        req, before, held = self.request(rid), self.verifications(), "[판정] V-81 검증 보류 %s — " % head[:12]
        for env in {"HERDR_VERIFY_NOTIFY": "1"}, {}:
            code, out, err = self.judge("V-81", "--sha", head, HERDR_VERIFY_DETACHED="1", **env)
            self.assertEqual(code, 7, out + err)
            self.assertTrue(out.startswith(held), out)
            self.assertNotIn("subagent_type", out + err)
        (told,) = self.sent("t13")
        self.assertTrue(told.startswith(held), told)
        self.assert_not_sent("herdr-verify hv.")
        self.assertEqual(self.request(rid), req)
        self.assertEqual(self.request_ids("V-81"), [rid])
        self.assertEqual(self.verifications(), before)

    def test_probe(self):
        """--probe는 다른 작업의 요청 폴더가 있어도 원문 없는 작업에 other(끝 코드 0)"""
        self.assertIn(self.rid, self.request_ids())
        self.assertEqual(self.verify("--probe", "V-NOASSIGN"), (0, "other\n", ""))


class ReportedTest(BackgroundCase):
    REPORTED = True

    def test_gate(self):
        """[관문] 검사와 함께 뒤에서 돈 검증이 codex 실패로 넘어가면 요청을 만들지 않고 보류(Agent 호출문·요청 없음, [완료] 미송신, 검증 worktree 거둠)"""
        head, refused = self.assigned("V-78", {"ag18.txt": "ag18\n"}), self.refused()
        self.hc_log.write_text("")
        self.reported("--bg", "[완료] V-78 x", PATH=self.refusing)
        told = self.settled("V-78", "[판정] V-78")
        self.assertTrue(told.startswith("[판정] V-78 없음 %s — [완료]를 보내지 않았다" % head[:12]), told)
        self.assertEqual(self.refused(), refused + 1)
        self.assertEqual(self.verdicts("V-78"), [])


class FirstBackgroundTest(BackgroundCase):
    def test_held(self):
        """[관문] 첫 --bg 검증이 codex 실패로 보류(끝 코드 7)되면 요청을 만들지 않고 검증 worktree도 남기지 않음"""
        head, refused = self.commit(self.work, {"ag19.txt": "ag19\n"}), self.refused()
        self.hc_log.write_text("")
        code, out, err = self.judge("V-79", "--bg", PATH=self.refusing)
        self.assertEqual(code, 0, out + err)
        told = self.settled("V-79", "[판정] V-79 검증 보류")
        self.assertTrue(told.startswith("[판정] V-79 검증 보류 %s — " % head[:12]), told)
        self.assertEqual(self.refused(), refused + 1)
        self.assertEqual(self.verdicts("V-79"), [])


if __name__ == "__main__":
    unittest.main()
