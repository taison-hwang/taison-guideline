"""설치된 herdr-verify·verify-agent.py·herdr-clean이 수명이 지난 요청, 이미 도는 요청, 앞 판이 남긴 증거를 바르게 다루는지 확인한다.

실행: python3 -B tests/test_verify_agent_age.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
from pathlib import Path
import unittest

import installed_project as installed
from installed_project import read

setUpModule = installed.setUpModule


class ClaudeCase(installed.FellBackCase):
    """검증 도구를 claude로 바꿨다"""

    def setUp(self):
        super().setUp()
        self.settings(HERDR_VERIFIER_TOOL="claude")


class CleanTest(ClaudeCase):
    REPORTED = True

    def test_expired(self):
        """[S-J] 수명이 지난(부르지 않은) 요청은 herdr-clean이 줄 없이 닫고 검증 worktree를 거둠"""
        self.commit(self.work, {"ag11b.txt": "ag11b\n"})
        rid, _ = self.requested("V-74")
        self.assertTrue(self.verify_worktrees("V-74"))
        self.expire(rid)
        code, out, err = self.call("bin/herdr-clean", cwd=self.work)
        self.assertEqual((code, err), (0, ""), out)
        self.assertEqual(self.request(rid)["status"], "expired")
        self.assertEqual(self.verdicts("V-74"), [])
        self.assertEqual(self.verify_worktrees("V-74"), [])
        self.assertRegex(out, r"(?m)^지움: verify/demo/worker-13-V-74 \(\d+MB\)$")
        self.assertNotIn("쓰는 중이라 둔다(내장 Agent 검증 요청): verify/demo/worker-13-V-74\n", out)
        self.assertIn("쓰는 중이라 둔다(내장 Agent 검증 요청): verify/demo/worker-13-V-64\n", out)


class LateTest(ClaudeCase):
    EARLIER = ("V-64", "V-65", "V-77", "V-74")

    def test_verdict(self):
        """[S-D] 요청 수명을 넘겨 끝난 판정은 채택하지 않고 ERROR"""
        self.commit(self.work, {"ag13.txt": "ag13\n"})
        rid, _ = self.requested("V-73")
        self.agent_called(rid, "toolu_73")
        self.expire(rid)
        self.assertIsNone(self.agent_stopped(rid, "toolu_73", "판정: PASS"))
        self.assertEqual([[row[9], row[7]] for row in self.verdicts("V-73")], [["claude-agent", "ERROR"]])
        self.assertEqual(self.status("V-73"), "NONE")
        self.assertIn("요청 수명", read(Path(self.request(rid)["record"])))


class EarlierEvidenceTest(ClaudeCase):
    EARLIER = ("V-64", "V-65", "V-77", "V-74", "V-73")

    def evidence(self, req, task):
        """그 기록이 그 작업의 PASS라는 증거인지 hook에 물은 (끝 코드, 낸 글)"""
        run = self.spawn("python3", self.project / ".agents/hooks/verify-agent.py", "check", req["record"], "PASS", task, req["patch"], cwd=self.work)
        return run.finish(), run.out + run.err

    def test_key_value(self):
        """앞 판의 증거 형식(공백 든 경로 포함)도 조회되고, 다른 작업으로는 맞지 않음"""
        self.assertEqual(self.request_ids("V-60"), [self.passed_before], "두 번 불러 받은 요청이 하나다")
        req = self.request(self.passed_before)
        record = Path(req["record"])
        *body, last = read(record).splitlines()
        ev = json.loads(last.split(" ", 1)[1])
        self.assertIn(" ", ev["transcript"])
        body.append("herdr-agent-evidence: request={request} agent={agent} tool_use_id={tool_use_id} result={result} "
                    "prompt_sha256={prompt_sha256} transcript={transcript}".format(**ev))
        record.write_text("\n".join(body) + "\n", encoding="utf-8")
        self.assertEqual(self.verify("--status", "--sha", req["sha"], "V-60"), (0, "PASS %s %s\n" % (req["sha"], record), ""))
        self.assertEqual(self.evidence(req, "V-60"), (0, ""))
        self.assertEqual(self.evidence(req, "V-69"), (1, ""))


class RunningTest(ClaudeCase):
    EARLIER = ("V-64", "V-65", "V-77", "V-74", "V-73")

    def test_asked_again(self):
        """[S-G] 돌고 있는 요청을 앞에서 다시 부르면 다시 부르라고 하지 않고 --status를 안내"""
        self.commit(self.work, {"ag16.txt": "ag16\n"})
        rid, _ = self.requested("V-76")
        self.agent_called(rid, "toolu_76")
        req = self.request(rid)
        code, out, err = self.judge("V-76")
        self.assertEqual((code, err), (8, ""), out)
        self.assertIn("Agent를 다시 부르지 않는다", out)
        self.assertIn("herdr-verify --status V-76 로 판정을 본다", out)
        self.assertNotIn("subagent_type", out)
        self.assertEqual(self.request(rid), req)


if __name__ == "__main__":
    unittest.main()
