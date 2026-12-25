"""설치된 verify-agent.py가 검증 에이전트가 끝난 뒤(SubagentStop) 판정을 기록하고, herdr-verify가 증거가 맞는 판정만 믿는지 확인한다.

실행: python3 -B tests/test_verify_agent_verdicts.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
from pathlib import Path
import time
import unittest

import installed_project as installed
from installed_project import read

setUpModule = installed.setUpModule


class RecordedTest(installed.AgentCase):
    """V-60의 검증 에이전트가 돌고 있고, 장부에는 누가 실행 흔적 없이 써 넣은 V-60의 PASS 줄이 있다"""

    def setUp(self):
        super().setUp()
        self.head = self.commit(self.work, {"ag1.txt": "ag1\n"})
        self.rid, _ = self.requested("V-60")
        self.agent_called(self.rid, "toolu_60")
        self.req = self.request(self.rid)
        self.forged = self.handoff / "verify/V-60-forged.md"
        self.forged.write_text("판정: PASS\n", encoding="utf-8")
        self.forge("claude-agent")

    def forge(self, tool):
        """그 도구가 이 패치에 PASS를 냈다는 줄을 장부에 직접 쓴다"""
        row = (int(time.time()), "now", "worker-13", "V-60", self.req["base"], self.head, self.req["patch"], "PASS", self.forged, tool, "fable", "high", 1)
        with open(str(self.handoff / "verdicts.tsv"), "a", encoding="utf-8") as table:
            table.write("\t".join(map(str, row)) + "\n")

    def stopped(self):
        """검증 에이전트가 기록을 쓰고 PASS로 끝났다"""
        Path(self.req["out_file"]).write_text("판정: PASS\n\n- 저장 뒤 다시 읽힘: 확인\n", encoding="utf-8")
        self.assertIsNone(self.agent_stopped(self.rid, "toolu_60", "항목을 확인했다.\n판정: PASS"))

    def passed_with(self, record):
        """--status가 그 기록의 PASS 한 줄을 낸다"""
        self.assertEqual(self.verify("--status", "V-60"), (0, "PASS %s %s\n" % (self.head, record), ""))

    def evidence(self, task):
        """그 작업의 PASS라는 증거가 기록에 맞는지 hook에 물은 (끝 코드, 낸 글)"""
        run = self.spawn("python3", self.project / ".agents/hooks/verify-agent.py", "check", self.req["record"], "PASS", task, self.req["patch"], cwd=self.work)
        return run.finish(), run.out + run.err

    def test_forged(self):
        """[S-K] 실행 흔적 없이 쓴 claude-agent PASS 줄은 판정이 아님"""
        self.assertEqual(self.status("V-60"), "NONE")
        self.forge("codex")  # 도구 칸만 다르면 판정으로 읽히는 줄이다
        self.passed_with(self.forged)

    def test_recorded(self):
        """[S-D] SubagentStop: 하네스가 에이전트 출력으로 기록과 verdicts.tsv 줄(claude-agent, 실제 모델·effort)을 만들고 검증 worktree를 지움"""
        self.stopped()
        forged, row = self.verdicts("V-60")
        self.assertEqual(forged[8], str(self.forged))
        self.assertEqual(row[4:12], [self.req["base"], self.head, self.req["patch"], "PASS", self.req["record"], "claude-agent", "claude-fable-5-2", "medium"])
        self.passed_with(self.req["record"])
        self.assertFalse(Path(self.req["wt"]).exists())
        self.assertEqual(self.request(self.rid)["status"], "done")
        self.assertIn("저장 뒤 다시 읽힘", read(Path(self.req["record"])))

    def test_other_transcript(self):
        """[S-K] 서브에이전트 기록이 요청과 맞지 않으면 그 PASS는 판정이 아님"""
        self.stopped()
        path = self.transcript(self.rid)
        kept = read(path)
        path.write_text('{"type":"user","message":{"content":"다른 프롬프트"}}\n' + kept.splitlines(True)[-1], encoding="utf-8")
        self.assertEqual(self.status("V-60"), "NONE")
        path.write_text(kept, encoding="utf-8")
        self.passed_with(self.req["record"])

    def test_evidence(self):
        """증거는 그 작업·패치의 요청에서 나온 판정에만 맞음(다른 작업으로 옮긴 기록은 아님)"""
        self.stopped()
        self.assertEqual(self.evidence("V-60"), (0, ""))
        self.assertEqual(self.evidence("V-69"), (1, ""))


class NoVerdictLineTest(installed.AgentCase):
    """V-60의 PASS 뒤에 V-61과 V-59의 검증 에이전트가 판정 줄 없이 끝났다. V-59를 부른 커밋에서 본다"""

    def setUp(self):
        super().setUp()
        _, self.silent, self.quoting = self.agents_before()

    def closed_as_error(self, rid):
        """그 요청은 ERROR로 닫혔고, 기록에 판정 줄이 없었다고 적혔다"""
        req = self.request(rid)
        self.assertEqual((req["status"], req["result"]), ("done", "ERROR"))
        self.assertIn("판정 줄을 남기지 않았다", read(Path(req["record"])))

    def results(self, task):
        """그 작업의 (도구, 판정)들"""
        return [(row[9], row[7]) for row in self.verdicts(task)]

    def test_quoted_verdict(self):
        """[S-L] 마지막 줄이 판정 줄이 아닌 설명(인용한 판정)은 판정이 아니고, 돌려보낸 뒤에도 그러면 ERROR"""
        self.assertEqual(self.results("V-59"), [("claude-agent", "ERROR")])
        self.assertEqual(self.status("V-59"), "NONE")
        self.closed_as_error(self.quoting)

    def test_silent(self):
        """[S-L] 두 번 돌려보낸 뒤에도 판정 줄 없이 멈춘 검증 에이전트는 ERROR 한 줄(판정·횟수에 넣지 않음)"""
        self.assertEqual(self.results("V-61"), [("codex", "PASS"), ("claude-agent", "ERROR")])
        self.assertEqual(self.status("V-61"), "NONE")
        self.assertEqual(self.verify("--status", "--sha", self.request(self.silent)["sha"], "V-61"), (0, "NONE\n", ""))
        self.closed_as_error(self.silent)

    def test_other_prompt(self):
        """[S-D] 검증 에이전트가 받은 프롬프트가 준비된 것과 다르면 PASS를 써도 ERROR"""
        rid, _ = self.requested("V-61")
        self.assertNotEqual(rid, self.silent)
        self.agent_called(rid, "toolu_61c")
        self.assertIsNone(self.agent_stopped(rid, "toolu_61c", "판정: PASS", "작성자가 바꾼 프롬프트"))
        self.assertEqual(self.results("V-61"), [("codex", "PASS"), ("claude-agent", "ERROR"), ("claude-agent", "ERROR")])
        self.assertEqual(self.status("V-61"), "NONE")
        self.assertIn("프롬프트가 준비된 것과 다르다", read(Path(self.request(rid)["record"])))


if __name__ == "__main__":
    unittest.main()
