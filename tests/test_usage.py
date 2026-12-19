"""herdr-usage가 사람·기계에게 내는 출력: 사용량 표·TSV, 되풀이 오류, 역할 경계 측정, 거부하는 인자."""

import calendar
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest


USAGE = str(Path(__file__).resolve().parents[1] / "core/bin/herdr-usage")


def epoch(iso):
    return calendar.timegm(time.strptime(iso, "%Y-%m-%dT%H:%M:%SZ"))


def assistant(ts, mid, model, usage, content=()):
    return {"type": "assistant", "timestamp": ts, "cwd": "/r", "message": {"id": mid, "model": model, "usage": usage, "content": list(content)}}


def tool_use(tid, name, tool_input):
    return {"type": "tool_use", "id": tid, "name": name, "input": tool_input}


def tool_error(ts, tid, body):
    return {"type": "user", "timestamp": ts, "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "is_error": True, "content": body}]}}


class UsageCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.handoff = self.home / ".claude/herdr/handoff/p"
        self.handoff.mkdir(parents=True)
        self.cl = self.home / "cl"
        (self.cl / "o1/subagents").mkdir(parents=True)
        self.prices = self.home / "prices.tsv"
        self.prices.write_text("model\tinput\tcache_write_5m\tcache_write_1h\tcache_read\toutput\n"
                               "# 설명 줄\n"
                               "claude-opus\t10\t12\t20\t1\t50\n", encoding="utf-8")
        self.write_ledgers()
        self.write_transcripts()

    def jsonl(self, path, rows):
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")

    def write_ledgers(self):
        rows = [
            ("1", "orchestrator", "claude", "o1", "startup", str(self.cl / "o1.jsonl")),
            ("2", "worker-1", "claude", "w1", "startup", str(self.cl / "w1.jsonl")),
            ("3", "worker-2", "codex", "cx1", "startup", ""),
            ("4", "worker-3", "claude", "gone", "startup", str(self.cl / "none.jsonl")),
            ("5", "worker-1", "claude", "w1", "compact", str(self.cl / "w1.jsonl")),
        ]
        (self.handoff / "sessions.tsv").write_text(
            "epoch\ttime\trole\ttool\tmodel\tsession_id\tsource\ttranscript\tterminal\n"
            + "".join("%s\tx\t%s\t%s\tm\t%s\t%s\t%s\tt%s\n" % (e, role, tool, sid, source, path, e) for e, role, tool, sid, source, path in rows),
            encoding="utf-8")
        (self.handoff / "reports.tsv").write_text(
            "epoch\ttime\trole\tsession_id\ttag\ttask\tsha\n"
            "%d\tx\torchestrator\to1\t완료\tA-01\tabc\n" % epoch("2026-11-09T02:00:00Z"), encoding="utf-8")

    def write_transcripts(self):
        usage = {"input_tokens": 10, "output_tokens": 100, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 5000}
        self.jsonl(self.cl / "o1.jsonl", [
            assistant("2026-11-09T01:00:00Z", "m1", "claude-opus-5-5", usage, [tool_use("u1", "Edit", {"file_path": "/r/src/a.go"})]),
            assistant("2026-11-09T01:00:00Z", "m1", "claude-opus-5-5", usage, [tool_use("u2", "Bash", {"command": "go test ./..."})]),
            tool_error("2026-11-09T01:00:05Z", "u2", "Exit code 1\n(eval):1: == not found"),
            assistant("2026-11-09T03:00:00Z", "m2", "claude-opus-5-5",
                      {"input_tokens": 1, "output_tokens": 50, "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 200},
                       "cache_read_input_tokens": 2000},
                      [tool_use("u3", "Read", {"file_path": "/r/src/a.go"}), tool_use("u4", "Bash", {"command": "git merge --ff-only b"})]),
        ])
        self.jsonl(self.cl / "o1/subagents/a.jsonl", [
            assistant("2026-11-09T01:30:00Z", "m3", "claude-sonnet-5-5",
                      {"input_tokens": 2, "output_tokens": 20, "cache_creation_input_tokens": 300, "cache_read_input_tokens": 100}),
        ])
        self.jsonl(self.cl / "w1.jsonl", [
            assistant("2026-11-10T00:30:00Z", "m4", "claude-opus-5-5", {"input_tokens": 5, "output_tokens": 5},
                      [tool_use("u1", "Bash", {"command": "make check"})]),
            tool_error("2026-11-10T00:30:05Z", "u1", "Exit code 1\n(eval):12: === not found"),
        ])
        cx = self.home / ".codex/sessions/2026/11/09"
        cx.mkdir(parents=True)

        def record(ts, rid, total, cached, out):
            return {"timestamp": ts, "type": "token_usage_record",
                    "payload": {"response_id": rid, "usage": {"input_tokens": total, "cached_input_tokens": cached, "output_tokens": out}}}
        self.jsonl(cx / "rollout-2026-11-09T10-00-00-cx1.jsonl", [
            {"timestamp": "2026-11-09T01:00:01Z", "type": "turn_context", "payload": {"model": "gpt-6.1-sol", "cwd": "/r"}},
            record("2026-11-09T01:10:00Z", "r1", 1000, 800, 30),
            record("2026-11-09T01:10:00Z", "r1", 1000, 800, 30),
            record("2026-11-09T02:00:00Z", "r2", 500, 400, 10),
            {"timestamp": "2026-11-09T02:10:00Z", "type": "response_item",
             "payload": {"type": "function_call", "name": "exec_command", "arguments": json.dumps({"cmd": "npx vitest run"})}},
        ])

    def run_usage(self, *args, project="p"):
        env = dict(os.environ, HOME=str(self.home), TZ="UTC")
        for k in ("HERDR_PROJECT", "CODEX_HOME", "HERDR_ROLE"):
            env.pop(k, None)
        return subprocess.run(["python3", "-B", USAGE, "--project", project, "--prices", str(self.prices), *args],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)

    def out(self, *args):
        p = self.run_usage(*args)
        self.assertEqual((p.returncode, p.stderr), (0, ""), args)
        return p.stdout


class TableTest(UsageCase):
    def test_표는_역할과_모델로_묶어_합계가_큰_순으로_내고_끝에_합계_줄을_둔다(self):
        self.assertEqual(self.out(), "\n".join([
            "프로젝트 p · 세션 4개 중 기록 있음 3개 · 기록 없음 1개: worker-3(gone)",
            "role          model              응답   입력  캐시 쓰기  캐시 읽기   출력      합계  비용(USD)",
            "orchestrator  claude-opus-5-5     2   11  1,200  7,000  150   8,361     0.03",
            "worker-2      gpt-6.1-sol         2  300      0  1,200   40   1,540        -",
            "orchestrator  claude-sonnet-5-5   1    2    300    100   20     422        -",
            "worker-1      claude-opus-5-5     1    5      0      0    5      10     0.00",
            "합계                                6  318  1,500  8,300  215  10,333    0.03?",
            "비용은 단가표 모델만 API 단가로 환산한 값이다. '-'는 단가 없음, '?'는 단가 없는 모델이 섞여 그 몫이 빠진 값. 구독 사용이면 실제 청구액이 아니다.",
            "",
        ]))

    def test_since를_주면_그_뒤의_사용만_세고_기간을_알린다(self):
        self.assertEqual(self.out("--since", "2026-11-10T00:00:00Z", "--by", "session").split("\n")[1:4], [
            "기간: 2026-11-10T00:00+00:00 이후",
            "session  응답  입력  캐시 쓰기  캐시 읽기  출력  합계  비용(USD)",
            "w1        1   5      0      0   5  10     0.00",
        ])

    def test_TSV는_고지_주석과_머리글_뒤에_묶음마다_한_줄을_내고_단가_없는_모델이_섞인_줄은_비용을_비운다(self):
        lines = self.out("--tsv", "--by", "task,day,tool").split("\n")
        self.assertEqual(lines[0], "# 비용(cost_usd)은 단가표 모델만 API 단가로 환산한 추정값이다. 구독 사용이면 실제 청구액이 아니다. "
                         "단가표: %s. 단가 없는 모델: claude-sonnet-5-5, gpt-6.1-sol (그 몫은 cost_usd에 없고, 단가 없는 모델만 있는 줄은 빈칸)" % self.prices)
        self.assertEqual(lines[1:], [
            "task\tday\ttool\tresponses\tinput\tcache_write\tcache_read\toutput\tcost_usd",
            "A-01\t2026-11-09\tclaude\t2\t12\t1300\t5100\t120\t",
            "(보고 없음)\t2026-11-09\tclaude\t1\t1\t200\t2000\t50\t0.008510",
            "(보고 없음)\t2026-11-09\tcodex\t2\t300\t0\t1200\t40\t",
            "(보고 없음)\t2026-11-10\tclaude\t1\t5\t0\t0\t5\t0.000300",
            "",
        ])


class ErrorsTest(UsageCase):
    def test_되풀이_오류는_모양으로_묶어_세션_수가_기준_이상인_것만_내고_세지_않은_세션을_알린다(self):
        self.assertEqual(self.out("--errors", "2"), "\n".join([
            "세션 2개 이상에서 되풀이된 도구 오류: 1가지",
            "  세션 2개 · 2번 · orchestrator,worker-1",
            "    Bash: (eval):N: == not found",
            "세지 않은 세션: Codex 1개(형식 미지원), 기록 없음 1개",
            "막을 수단(구조·타입·린트·테스트·hook)을 찾아 작업으로 배정한다. 규칙 문구를 더하는 것은 마지막 수단이다.",
            "",
        ]))

    def test_오류_TSV는_since_뒤의_것만_낸다(self):
        self.assertEqual(self.out("--errors", "1", "--tsv", "--since", "2026-11-10T00:00:00Z"),
                         "sessions\terrors\troles\tshape\n1\t1\tworker-1\tBash: (eval):N: == not found\n")


class AuditTest(UsageCase):
    def test_역할_경계는_그_역할의_Claude와_Codex_기록에서_종류별로_센다(self):
        lines = self.out("--audit").split("\n")
        self.assertEqual(lines[0], "orchestrator 역할 경계 측정: 세션 1개 · 도구 호출 4번")
        self.assertEqual([x for x in lines if x.startswith("  ") and not x.startswith("    ")], [
            "  범위 밖 편집(코드·문서): 1번 · 세션 1개",
            "  검사·테스트·빌드 실행: 1번 · 세션 1개",
            "  병합·이력 변경: 1번 · 세션 1개",
            "  (참고) 코드 파일 직접 읽기: 1번 · 세션 1개 — 막지 않는다. 판단에 코드 확인이 필요하면 검색 서브에이전트를 쓴다",
        ])
        self.assertEqual([x[:19] for x in lines if x.startswith("    ")],
                         ["    11-09 01:00 o1 ", "    11-09 01:00 o1 ", "    11-09 03:00 o1 "])
        self.assertEqual(lines[-2], "위반은 role-guard hook이 막는다(HERDR_ROLE_GUARD=0이면 끔). hook 설치 전 기록이면 설치 뒤 기간(--since)으로 다시 잰다.")

    def test_다른_역할과_Codex_기록도_재고_TSV는_시각순이다(self):
        rows = [x.split("\t")[:3] for x in self.out("--audit", "worker-2", "--tsv").split("\n")[1:-1]]
        self.assertEqual(rows, [["2026-11-09T02:10:00+00:00", "cx1", "check"]])
        rows = [x.split("\t")[:3] for x in self.out("--audit", "--tsv").split("\n")[1:-1]]
        self.assertEqual(rows, [["2026-11-09T01:00:00+00:00", "o1", "edit"], ["2026-11-09T01:00:00+00:00", "o1", "check"],
                                ["2026-11-09T03:00:00+00:00", "o1", "git"]])


class RejectTest(UsageCase):
    def test_모르는_묶기_기준과_읽지_못하는_since와_없는_장부는_1로_거부한다(self):
        p = self.run_usage("--by", "role,color")
        self.assertEqual((p.returncode, p.stdout, p.stderr),
                         (1, "", "알 수 없는 묶기 기준: color. 쓸 수 있는 것: role, tool, model, task, day, session\n"))
        p = self.run_usage("--since", "어제")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (1, "", "--since 형식을 읽지 못했다: 어제\n"))
        p = self.run_usage(project="nothing")
        self.assertEqual((p.returncode, p.stdout), (1, ""))
        self.assertTrue(p.stderr.startswith("세션 장부가 없다: %s/.claude/herdr/handoff/nothing/sessions.tsv\n" % self.home), p.stderr)


if __name__ == "__main__":
    unittest.main()
