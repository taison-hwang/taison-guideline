"""설치된 verify-agent.py가 도구를 부르기 전(PreToolUse) 맞는 검증 Agent 호출만 접수하고, 판정을 직접 쓰는 호출을 막는지 확인한다.

실행: python3 -B tests/test_verify_agent_calls.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed

setUpModule = installed.setUpModule


class CallCase(installed.AgentCase):
    """V-60의 시작 전 요청이 있다"""

    def setUp(self):
        super().setUp()
        self.commit(self.work, {"ag1.txt": "ag1\n"})
        self.rid, _ = self.requested("V-60")


class AgentCallTest(CallCase):
    def test_wrong_calls(self):
        """[S-C] hook: 프롬프트 덧붙임·다른 에이전트 종류·서브에이전트 안·모르는 요청은 거부(요청은 그대로)"""
        req, right = self.request(self.rid), "herdr-verify " + self.rid
        self.assertEqual([self.decision(answer) for answer in (
            self.before_agent(right + " 참고: 작성자는 안전하다고 본다"),
            self.before_agent(right, "general-purpose"),
            self.before_tool("Agent", {"prompt": right, "subagent_type": "herdr-verifier"}, agent_id="x"),
            self.before_agent("herdr-verify hv.nope"))], ["deny"] * 4)
        self.assertEqual(self.request(self.rid), req)
        self.assertEqual(req["status"], "pending")

    def test_right_call(self):
        """[S-B] hook: 맞는 호출은 prompt·model·effort를 준비된 값으로 바꿔 넣고 요청을 시작으로"""
        answer = self.before_agent("herdr-verify " + self.rid, tool_use_id="toolu_60")
        self.assertEqual(self.decision(answer), "allow")
        given, req = answer["updatedInput"], self.request(self.rid)
        self.assertEqual(given["prompt"], req["prompt"])
        self.assertEqual([given[name] for name in ("model", "effort", "subagent_type")], ["fable", "medium", "herdr-verifier"])
        self.assertEqual((req["status"], req["tool_use_id"]), ("running", "toolu_60"))

    def test_started(self):
        """[S-B] hook: 이미 시작한 요청은 다시 부르지 못하고, 이유는 판정을 기다리라는 것(요청은 running 그대로)"""
        self.agent_called(self.rid, "toolu_60")
        req = self.request(self.rid)
        answer = self.before_agent("herdr-verify " + self.rid, tool_use_id="toolu_61")
        self.assertEqual(self.decision(answer), "deny")
        self.assertIn("판정을 기다린다", answer["permissionDecisionReason"])
        self.assertEqual(self.request(self.rid), req)
        self.assertEqual(req["status"], "running")


class GuardTest(CallCase):
    """V-60의 검증 에이전트가 돌고 있다"""

    def setUp(self):
        super().setUp()
        self.agent_called(self.rid, "toolu_60")
        self.table = self.handoff / "verdicts.tsv"

    def bash(self, command):
        """주 세션이 그 셸 명령을 부르기 전 hook의 결정"""
        return self.decision(self.before_tool("Bash", {"command": command}))

    def write_to(self, path, **who):
        """who(없으면 주 세션)가 그 파일을 쓰기 전 hook의 결정"""
        return self.decision(self.before_tool("Write", {"file_path": str(path), "content": "x"}, **who))

    def test_hook_called(self):
        """hook: 주 세션이 검증 hook을 직접 불러 판정을 만들지 못함(hook 파일을 다루는 다른 명령은 막지 않음)"""
        self.assertEqual(self.bash("python3 %s/.agents/hooks/verify-agent.py stop <forged.json" % self.project), "deny")
        self.assertEqual(self.bash("bash tests/smoke.sh; git add core/hooks/verify-agent.py"), "none")

    def test_writers(self):
        """hook: 주 세션·다른 서브에이전트는 verdicts.tsv·검증 기록을 쓰지 못하고(읽기는 됨), 검증 에이전트만 검증 worktree에 기록을 씀"""
        record = self.request(self.rid)["out_file"]
        self.assertEqual({
            "주 세션이 장부를 씀": self.write_to(self.table),
            "주 세션이 셸로 장부를 씀": self.bash("printf x >> %s" % self.table),
            "주 세션이 장부를 읽음": self.bash("cat %s" % self.table),
            "검증 에이전트가 기록을 씀": self.write_to(record, agent_id="a1", agent_type="herdr-verifier"),
            "주 세션이 기록을 씀": self.write_to(record),
            "다른 서브에이전트가 기록을 씀": self.write_to(record, agent_id="e1", agent_type="Explore"),
        }, {
            "주 세션이 장부를 씀": "deny",
            "주 세션이 셸로 장부를 씀": "deny",
            "주 세션이 장부를 읽음": "none",
            "검증 에이전트가 기록을 씀": "none",
            "주 세션이 기록을 씀": "deny",
            "다른 서브에이전트가 기록을 씀": "deny",
        })

    def test_quoted(self):
        """hook: 따옴표 안의 >·heredoc 본문의 파일 이름은 쓰기로 보지 않고, 실제 쓰기(리다이렉트·bash -c·tee·sed -i)는 막음(root-auth 보고)"""
        self.assertEqual([self.bash(command) for command in (
            'cd ~/.claude/herdr/handoff/demo && echo "e=${CLAUDE_EFFORT:-<unset>}"; cat verdicts.tsv 2>/dev/null; ls -la verify agent-verify | head -60',
            "herdr-harness-report verify-agent.py 'x' <<'EOF'\n막힌 명령: cat verdicts.tsv 2>/dev/null, echo > verdicts.tsv\nEOF",
            "bash -c 'echo x > %s'" % self.table,
            "tee -a %s </dev/null" % self.table,
            "cat > %s <<'EOF'\nx\nEOF" % self.table,
            "echo '<x>' | grep -c . ; sed -i '' 's/a/b/' %s" % self.table)], ["none", "none", "deny", "deny", "deny", "deny"])


if __name__ == "__main__":
    unittest.main()
