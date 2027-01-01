"""실패 이벤트 없이 오류로 끝난 Agent 호출을, 설치된 herdr-verify가 다시 불릴 때 주 세션 기록에서 알아보고 닫는지 확인한다(표 S-M).

실행: python3 -B tests/test_verify_agent_errored.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
from pathlib import Path
import re
import time
import unittest

import installed_project as installed
from installed_project import read

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule


class ErroredCase(installed.ErroredCallCase):
    def reopened_after_error(self, task, rid):
        """다시 부르면 그 요청을 ERROR 한 줄로 닫고 새 요청을 안내한다. (새 요청의 ID, 알린 글)"""
        code, out, err = self.judge(task)
        self.assertEqual(code, 8, out + err)
        found = re.search(r'subagent_type "herdr-verifier", prompt "herdr-verify (hv\.[A-Za-z0-9._-]+)"', out)
        self.assertTrue(found, out)
        self.assertNotEqual(found.group(1), rid)
        req = self.request(rid)
        self.assertEqual((req["status"], req["result"]), ("done", "ERROR"))
        self.assertEqual(self.results(task), [("claude-agent", "ERROR")])
        return found.group(1), out + err


class LimitReachedTest(ErroredCase):
    def test_kept_open(self):
        """[S-M] 주 세션 기록이 없거나 그 호출의 결과가 오류가 아니면(중간 멈춤 안내, 그 ID가 글자로만 든 다른 호출의 오류) 닫지 않고 같은 요청을 알림"""
        rid = self.agent_running("S-24")
        self.assertFalse(self.main_transcript("S-24").exists())
        without_transcript = self.judge("S-24")
        self.results_unlike_error()
        for code, out, err in without_transcript, self.judge("S-24"):
            self.assertEqual(code, 8, out + err)
            self.assertIn("요청 %s 은 이미 돌고 있다" % rid, out)
        self.assertEqual(self.request(rid)["status"], "running")
        self.assertEqual(self.verdicts("S-24"), [])

    def closed_by_limit(self):
        """그 호출이 사용 한도로 끝난 뒤 다시 불렀다. (앞 요청의 ID, 새 요청의 ID, 알린 글)"""
        rid = self.agent_running("S-24")
        self.assertEqual(self.judge("S-24")[0], 8)
        self.results_unlike_error()
        self.assertEqual(self.judge("S-24")[0], 8)
        self.limit_reached()
        return (rid, *self.reopened_after_error("S-24", rid))

    def test_closed(self):
        """[S-M] 그 호출의 결과가 오류면 다시 부를 때 ERROR 한 줄로 닫고(닫았다고 알림) 새 요청을 만듦"""
        rid, again, said = self.closed_by_limit()
        self.assertRegex(said, r"%s\D.*ERROR로 닫았다" % re.escape(rid))
        req = self.request(rid)
        self.assertIn("Fable limit", read(Path(req["record"])))
        self.assertEqual(read(Path(req["wt"], ".herdr-owner")), "agent:%s\n" % again)
        self.assertEqual(self.status("S-24"), "NONE")

    def test_model_limit_noted(self):
        """[S-M] 그 오류가 모델의 사용 한도면 적어 두어 다음 검증이 아래 모델로 간다"""
        self.agent_running("S-24")
        self.judge("S-24")
        self.results_unlike_error()
        self.judge("S-24")
        self.limit_reached()
        self.judge("S-24")
        self.assertGreater(int(read(self.model_limits() / "fable")), int(time.time()))


class OtherPatchTest(ErroredCase):
    BEFORE = ErroredCase.BEFORE + ("S-24",)

    def test_closed(self):
        """[S-M] 다른 패치로 부를 때도 오류로 끝난 실행 중 요청은 닫고 보류 없이 새 요청(결과 내용이 목록이고 is_error가 없어도 API 오류 문구로 알아봄)"""
        rid = self.agent_running("S-25")
        self.terminated_early()
        self.changed("S-25", "b")
        self.reopened_after_error("S-25", rid)


class NotTextTest(ErroredCase):
    BEFORE = ErroredCase.BEFORE + ("S-24", "S-25")

    def errored_without_text(self):
        """깨진 요청 때문에 herdr-verify가 한 번 멈춘 뒤, 그 호출의 결과가 글 없는 오류로 남았다. 요청 ID를 낸다"""
        rid = self.agent_running("S-26")
        self.judged_beside_broken("S-26")
        self.tool_result("S-26", "toolu_s26", [{"type": "text", "text": None}], is_error=True)
        return rid

    def test_closed(self):
        """[S-M] 오류 결과의 글이 문자열이 아니어도(text null) ERROR 한 줄로 닫고 새 요청을 만듦"""
        self.reopened_after_error("S-26", self.errored_without_text())

    def test_too_many_errors(self):
        """[S-M] 다시 부를 때 닫은 ERROR로 HERDR_VERIFY_MAX_ERRORS에 닿으면 새 요청을 만들지 않고 끝 코드 7"""
        rid = self.errored_without_text()
        worktree = Path(self.request(rid)["wt"])
        self.assertEqual(self.judge("S-26")[0], 8)
        self.assertTrue(worktree.exists())
        again = self.only_request("S-26", rid)
        self.called_in_session("S-26", again, "toolu_s26b")
        self.tool_result("S-26", "toolu_s26b", "HTTP 429", is_error=True)
        code, out, err = self.judge("S-26")
        self.assertEqual(code, 7, out + err)
        self.assertIn("검증 도구 오류 반복", out + err)
        self.assertEqual(self.results("S-26"), [("claude-agent", "ERROR")] * 2)
        self.assertEqual(set(self.request_ids("S-26")), {rid, again})
        self.assertFalse(worktree.exists())


class SurrogateTest(ErroredCase):
    BEFORE = ErroredCase.BEFORE + ("S-24", "S-25", "S-26")

    def test_closed(self):
        """[S-M] 오류 결과의 글에 UTF-8로 쓸 수 없는 문자(단독 대리 문자)가 있어도 ERROR 한 줄로 닫고 새 요청을 만듦"""
        rid = self.agent_running("S-27")
        self.open_check_disturbed("S-27")
        self.noted("S-27", installed.SURROGATE_RESULT)
        self.reopened_after_error("S-27", rid)
        self.assertIn("quota", read(Path(self.request(rid)["record"])))
        self.assertNotRegex(read(self.request_file(rid)), r"\\u[dD][89abAB]")  # jq가 읽지 못하는 요청 파일


if __name__ == "__main__":
    unittest.main()
