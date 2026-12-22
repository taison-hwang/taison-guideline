"""설치된 session-start hook·herdr-report가 남기는 장부와, herdr-usage가 그 장부와 대화 기록으로 내는 집계를 확인한다.

실행: python3 -B tests/test_usage_ledger.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 시험마다 가짜 HOME에 장부를 새로 만든다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import os
import subprocess
import unittest

import installed_project as installed
from installed_project import fake_hc, isolated_env, lines, read

setUpModule = installed.setUpModule


def claude_line(time, response, model, sent, output, write_5m, write_1h, cache_read):
    usage = {"input_tokens": sent, "output_tokens": output, "cache_creation_input_tokens": write_5m + write_1h,
             "cache_creation": {"ephemeral_5m_input_tokens": write_5m, "ephemeral_1h_input_tokens": write_1h},
             "cache_read_input_tokens": cache_read}
    return {"type": "assistant", "timestamp": time, "sessionId": "s-claude",
            "message": {"id": response, "model": model, "usage": usage}}


def codex_line(time, response, sent, cached, output):
    usage = {"input_tokens": sent, "cached_input_tokens": cached, "cache_write_input_tokens": 0, "output_tokens": output,
             "reasoning_output_tokens": 0, "total_tokens": 0}
    return {"timestamp": time, "type": "token_usage_record", "payload": {"session_id": "cx1", "response_id": response, "usage": usage}}


# 응답 하나가 content block마다 같은 usage를 되풀이해 적는다(m1 두 줄)
CLAUDE = (
    claude_line("2026-11-09T01:00:00.000Z", "m1", "claude-opus-5-5", 10, 100, 0, 1000, 5000),
    claude_line("2026-11-09T01:00:00.000Z", "m1", "claude-opus-5-5", 10, 100, 0, 1000, 5000),
    {"type": "user", "timestamp": "2026-11-09T01:05:00.000Z", "message": {"content": "x"}},
    claude_line("2026-11-09T03:00:00.000Z", "m2", "claude-opus-5-5", 1, 50, 0, 0, 2000),
)
SUBAGENT = (claude_line("2026-11-09T01:30:00.000Z", "m3", "claude-sonnet-5-5", 2, 20, 300, 0, 100),)
# usage 레코드에는 모델이 없어 turn_context에서 읽는다
CODEX = (
    {"timestamp": "2026-11-09T01:00:00.000Z", "type": "session_meta", "payload": {"id": "cx1", "cwd": "/x"}},
    {"timestamp": "2026-11-09T01:00:01.000Z", "type": "turn_context", "payload": {"model": "gpt-6.1-sol"}},
    codex_line("2026-11-09T01:10:00.000Z", "r1", 1000, 800, 30),
    codex_line("2026-11-09T01:10:00.000Z", "r1", 1000, 800, 30),
    codex_line("2026-11-09T02:00:00.000Z", "r2", 500, 400, 10),
)
REPORT_HEADER = "epoch\ttime\trole\tsession_id\ttag\ttask\tsha"


class LedgerCase(installed.HarnessCase):
    """사용량 기록과 집계"""

    def setUp(self):
        super().setUp()
        self.env = isolated_env(self.tmp / "home", TZ="UTC")
        self.env.pop("CODEX_HOME", None)
        self.handoff = self.tmp / "home/.claude/herdr/handoff/demo"
        self.transcript = self.jsonl("cl/s-claude.jsonl", CLAUDE)
        self.jsonl("cl/s-claude/subagents/agent-a.jsonl", SUBAGENT)
        self.jsonl("home/.codex/sessions/2026/11/09/rollout-2026-11-09T10-00-00-cx1.jsonl", CODEX)
        self.first = self.start("worker-1", "claude", "s-claude", self.transcript, "startup")
        self.start("worker-1", "claude", "s-claude", self.transcript, "compact")
        self.start("verifier-1", "codex", "cx1", None, "startup", terminal="")
        self.start("orchestrator", "claude", "s-gone", self.tmp / "none.jsonl", "startup")

    def jsonl(self, name, records):
        return self.write(name, "".join(json.dumps(record) + "\n" for record in records))

    def run_tool(self, name, *args, cwd=None, stdin="", **env):
        return subprocess.run([str(installed.project / ".agents" / name), *args], cwd=str(cwd or self.tmp), input=stdin,
                              env=dict(self.env, **env), stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")

    def hook(self, payload, **env):
        return self.run_tool("hooks/session-start.sh", stdin=json.dumps(payload), HERDR_PROJECT="demo", **env)

    def start(self, role, tool, session, transcript, source, terminal="t5"):
        payload = {"session_id": session, "transcript_path": transcript and str(transcript), "source": source, "model": "m"}
        return self.hook(payload, HERDR_ROLE=role, HERDR_TOOL=tool, HC_TERMINAL_ID=terminal)

    def ledger(self, name):
        """장부의 머리글과, 줄마다의 칸들"""
        header, *rows = read(self.handoff / name).splitlines()
        return header, [row.split("\t") for row in rows]


class LedgerTest(LedgerCase):
    """세션 시작과 보고가 남기는 장부"""

    def sessions(self, session):
        """그 세션의 줄마다 시각 두 칸을 뺀 칸들"""
        return [row[2:] for row in self.ledger("sessions.tsv")[1] if row[5] == session]

    def report(self):
        """커밋 안 된 파일이 있는 메인 체크아웃에서 [완료]를 보내고, 가짜 hc가 받은 줄들을 낸다"""
        log = self.write("hc.log", "")
        fake_hc(self.tmp / "stub", log)
        repo = self.tmp / "repo"
        git = ["git", "-C", str(repo), "-c", "user.email=t@example.invalid", "-c", "user.name=t"]
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "init"], check=True)
        self.write("repo/bad.txt", "BAD\n")
        done = self.run_tool("bin/herdr-report", "[완료] A-07 요약", cwd=repo, HERDR_ROLE="worker-1", HERDR_PROJECT="demo",
                             PATH="%s:%s" % (self.tmp / "stub", os.environ["PATH"]))
        self.assertEqual(done.returncode, 0, done.stderr)
        return lines(log)

    def test_hook_output(self):
        """장부를 남겨도 hook 출력은 JSON"""
        self.assertEqual((self.first.returncode, self.first.stderr), (0, ""))
        output = json.loads(self.first.stdout)["hookSpecificOutput"]
        self.assertIn("worker-1", output["additionalContext"])

    def test_session_header(self):
        """세션 장부 머리글(터미널 칸은 끝에)"""
        self.assertEqual(self.ledger("sessions.tsv")[0], "epoch\ttime\trole\ttool\tmodel\tsession_id\tsource\ttranscript\tterminal")

    def test_terminal_column(self):
        """세션 장부의 끝 칸은 그 세션이 도는 터미널(HC_TERMINAL_ID), hc 밖에서 뜬 세션은 빈 칸"""
        self.assertIn(["worker-1", "claude", "m", "s-claude", "compact", str(self.transcript), "t5"], self.sessions("s-claude"))
        self.assertEqual(self.sessions("cx1"), [["verifier-1", "codex", "m", "cx1", "startup", "", ""]])

    def test_row_per_start(self):
        """세션 시작·compact마다 장부에 한 줄"""
        self.assertEqual([row[:5] for row in self.sessions("s-claude")],
                         [["worker-1", "claude", "m", "s-claude", source] for source in ("startup", "compact")])

    def test_without_session_id(self):
        """session_id가 없으면 장부에 남기지 않음"""
        before = self.ledger("sessions.tsv")
        done = self.hook({"source": "startup"}, HERDR_ROLE="worker-2")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("worker-2", json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self.ledger("sessions.tsv"), before)

    def test_current_session(self):
        """역할의 현재 세션 기록"""
        self.assertEqual(read(self.handoff / ".worker-1.session"), "s-claude\n")

    def test_report_row(self):
        """보고마다 작업 경계 기록"""
        sent = self.report()
        self.assertEqual(sum(line.startswith("send t9 [완료] A-07 요약") for line in sent), 1, sent)
        self.assertEqual([row[2:6] for row in self.ledger("reports.tsv")[1]], [["worker-1", "s-claude", "완료", "A-07"]])

    def test_report_header(self):
        """작업 경계 머리글"""
        self.report()
        self.assertTrue(self.ledger("reports.tsv")[0].startswith(REPORT_HEADER))


class UsageTest(LedgerCase):
    """herdr-usage의 집계. worker-1이 2026-11-09T02:00Z에 A-01을 보고한 것으로 경계를 고정한다"""

    def setUp(self):
        super().setUp()
        self.write("home/.claude/herdr/handoff/demo/reports.tsv",
                   REPORT_HEADER + "\n1794189600\tx\tworker-1\ts-claude\t완료\tA-01\t\n")

    def usage(self, *args):
        """성공해야 하는 집계의 출력 줄들"""
        done = self.run_tool("bin/herdr-usage", "--project", "demo", *args)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout.splitlines()

    def rows(self, by, *args):
        """묶음 키(여럿이면 튜플) → 응답, 입력, 캐시 쓰기, 캐시 읽기, 출력, 비용"""
        _, _, *rows = [line.split("\t") for line in self.usage("--tsv", "--by", by, *args)]
        width = len(by.split(","))
        return {row[0] if width == 1 else tuple(row[:width]): row[width:] for row in rows}

    def assert_fails(self, reason, *args):
        done = self.run_tool("bin/herdr-usage", *args)
        self.assertEqual((done.returncode, done.stdout), (1, ""), done.stderr)
        self.assertIn(reason, done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_claude_responses(self):
        """Claude는 message.id로 중복 제거하고 서브에이전트를 포함"""
        self.assertEqual(self.rows("role")["worker-1"][:5], ["3", "13", "1300", "7100", "170"])

    def test_cost(self):
        """단가표로 API 단가 환산"""
        self.assertEqual(self.rows("role")["worker-1"][5], "0.013408")

    def test_codex_responses(self):
        """Codex는 response_id로 중복 제거하고 캐시 읽기를 입력에서 분리"""
        self.assertEqual(self.rows("role")["verifier-1"][:5], ["2", "300", "0", "1200", "40"])

    def test_model_without_price(self):
        """단가 없는 모델은 비용을 비움"""
        self.assertEqual(self.rows("role")["verifier-1"][5], "")

    def test_before_report(self):
        """보고 시각까지의 사용량은 그 작업"""
        self.assertEqual(self.rows("task")["A-01"][0], "2")

    def test_after_report(self):
        """보고 뒤 사용량은 보고 없음"""
        self.assertEqual(self.rows("task")["(보고 없음)"][0], "3")

    def test_subagent_model(self):
        """서브에이전트 모델을 따로 셈"""
        self.assertEqual(self.rows("model")["claude-sonnet-5-5"][0], "1")

    def test_codex_model(self):
        """Codex 모델은 turn_context에서"""
        self.assertEqual(self.rows("model")["gpt-6.1-sol"][0], "2")

    def test_since(self):
        """--since 이전 사용량 제외"""
        self.assertEqual(self.rows("role", "--since", "2026-11-09T02:30")["worker-1"][0], "1")

    def test_by_day(self):
        """일자별"""
        self.assertEqual({day: row[0] for day, row in self.rows("day").items()}, {"2026-11-09": "5"})

    def test_by_role_and_model(self):
        """여러 기준으로 묶기"""
        self.assertEqual(self.rows("role,model")["worker-1", "claude-opus-5-5"][0], "2")

    def test_missing_transcript(self):
        """기록 없는 세션을 알림"""
        self.assertIn("기록 없음 1개: orchestrator", self.usage()[0])

    def test_total(self):
        """표에 합계"""
        self.assertEqual([line.split()[1:2] for line in self.usage() if line.startswith("합계")], [["5"]])

    def test_without_ledger(self):
        """장부가 없으면 실패"""
        self.assert_fails("세션 장부가 없다", "--project", "nothing")

    def test_unknown_key(self):
        """알 수 없는 묶기 기준 거부"""
        self.assert_fails("알 수 없는 묶기 기준: color", "--project", "demo", "--by", "color")

    def test_tsv_notice(self):
        """TSV 첫 줄에 비용 고지 주석"""
        self.assertRegex(self.usage("--tsv")[0], "^# .*API 단가로 환산.*구독.*단가 없는 모델: gpt-6.1-sol")

    def test_tsv_header(self):
        """TSV 머리글은 고지 다음 줄"""
        self.assertTrue(self.usage("--tsv")[1].startswith("role\tmodel\tresponses"))


class ToolVariableTest(installed.LauncherCase):
    """장부의 도구 칸이 읽는 환경 변수"""

    def test_tool_variable(self):
        """실행기가 도구를 세션에 알림"""
        self.assertIn("HERDR_TOOL=claude", self.dry_run("worker-1", "claude")[0].split())


if __name__ == "__main__":
    unittest.main()
