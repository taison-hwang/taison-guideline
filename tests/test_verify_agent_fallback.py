"""설치된 herdr-verify가 codex를 쓰지 못해 대체 claude로 넘어가도 claude -p 대신 내장 Agent 요청을 만들고, 그 안내를 내장 Agent용으로 쓰는지 확인한다.

실행: python3 -B tests/test_verify_agent_fallback.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
from pathlib import Path
import unittest

import installed_project as installed
from installed_project import read

setUpModule = installed.setUpModule


class NoCodexTest(installed.FellBackCase):
    EARLIER = ()

    def test_request(self):
        """codex 명령이 없어 대체 claude로 넘어가도 -p 대신 내장 Agent(fable·medium)"""
        before, head = self.verifications(), self.commit(self.work, {"ag5.txt": "ag5\n"})
        rid, _ = self.fell_back("V-64", PATH=self.without_codex)
        self.assertEqual(self.verifications(), before)
        req = self.request(rid)
        self.assertEqual([req[name] for name in ("model", "effort", "status", "task", "sha", "prior")], ["fable", "medium", "pending", "V-64", head, ""])


class NoVerdictTest(installed.FellBackCase):
    EARLIER = ("V-64",)

    def test_request(self):
        """codex가 판정 없이 끝나 대체 claude로 넘어가도 내장 Agent 요청(codex 기록은 남김)"""
        before, refused, head = self.verifications(), self.refused(), self.commit(self.work, {"ag6.txt": "ag6\n"})
        rid, _ = self.fell_back("V-65")
        self.assertEqual((self.verifications(), self.refused()), (before, refused + 1))
        req = self.request(rid)
        self.assertEqual([req[name] for name in ("model", "effort", "status", "task", "sha")], ["fable", "medium", "pending", "V-65", head])
        self.assertIn("codex: not logged in", read(Path(req["prior"])))
        self.assertEqual(self.verdicts("V-65"), [])


class RunningTest(installed.FellBackCase):
    EARLIER = ("V-64", "V-65")

    def test_asked_again(self):
        """[S-E·S-G] 그 요청이 도는 중에 다시 부르면 codex를 다시 띄우지 않고 같은 요청을 알림(worktree를 덮지 않음)"""
        (rid,), refused = self.request_ids("V-65"), self.refused()
        req = self.request(rid)
        code, out, err = self.judge("V-65", PATH=self.refusing)
        self.assertEqual(code, 8, out + err)
        self.assertIn("요청 %s 은 이미 돌고 있다" % rid, out)
        self.assertEqual(self.refused(), refused)
        self.assertEqual(read(Path(req["wt"], ".herdr-owner")), "agent:%s\n" % rid)
        self.assertEqual(self.request_ids("V-65"), [rid])
        self.assertEqual(self.request(rid), req)


class ReassignedTest(installed.FellBackCase):
    def test_request(self):
        """codex가 도는 사이 재배정되면 대체 요청은 새 원문으로(프롬프트에 옛 원문 없음)"""
        self.criteria = self.write("crit83.txt", "[배정] V-83 x\n수용 기준: OLD-83\n")
        self.commit(self.work, {"ag23.txt": "ag23\n"})
        swapping = self.codex_first("swapbin", 'printf "[배정] V-83 x\\n수용 기준: NEW-83\\n" >"%s"\n%s' % (self.criteria, self.REFUSED))
        prompt = self.request(self.fell_back("V-83", PATH=swapping)[0])["prompt"]
        self.assertIn("NEW-83", prompt)
        self.assertNotIn("OLD-83", prompt)


class MemoTest(installed.FellBackCase):
    def test_first_request(self):
        """앞 판정이 없는 첫 요청에는 작성 세션의 메모(--focus)를 넣지 않음"""
        self.settings(HERDR_VERIFIER_TOOL="claude")
        self.commit(self.work, {"ag8.txt": "ag8\n"})
        rid, _ = self.requested("V-67", "--focus", "작성자 메모: 이 변경은 안전하다")
        self.assertNotIn("작성자 메모", self.request(rid)["prompt"])


class GuidanceTest(installed.FellBackCase):
    EARLIER = ("V-64", "V-65", "V-77", "V-74")

    def test_first_request(self):
        """codex 실패 뒤 넘어간 첫 내장 Agent 요청에도 메모가 없고, 위치·시간 안내는 내장 Agent용"""
        self.commit(self.work, {"ag12.txt": "ag12\n"})
        prompt = self.request(self.fell_back("V-72", "--focus", "작성자 메모: 안전하다")[0])["prompt"]
        self.assertNotIn("작성자 메모", prompt)
        self.assertIn("서브에이전트(herdr-verifier)로 돈다", prompt)
        self.assertIn("만든 때부터 판정까지 합쳐", prompt)


if __name__ == "__main__":
    unittest.main()
