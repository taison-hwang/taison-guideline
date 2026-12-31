"""설치된 herdr-usage --audit가 지난 대화 기록에서 역할 경계 위반을 role-guard hook의 규칙으로 세는지 확인한다.

실행: python3 -B tests/test_role_audit.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). hook 폴더에 남는 것을 보므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import unittest

import installed_project as installed
from installed_project import fake_hc, read

setUpModule = installed.setUpModule


def tool_use(time, name, **given):
    return {"type": "assistant", "timestamp": time, "cwd": "/r",
            "message": {"content": [{"type": "tool_use", "id": "x", "name": name, "input": given}]}}


ORCHESTRATOR = (
    tool_use("2026-11-10T01:00:00Z", "Edit", file_path="/r/src/a.go"),
    tool_use("2026-11-10T01:01:00Z", "Edit", file_path="/r/docs/status/status-board.md"),
    tool_use("2026-11-10T01:02:00Z", "Bash", command="go test ./..."),
    tool_use("2026-11-10T01:03:00Z", "Bash", command='hc send t1 "go test 하고 [완료]"'),
    tool_use("2026-11-10T01:04:00Z", "Read", file_path="/r/src/a.go"),
    tool_use("2026-11-12T01:00:00Z", "Bash", command="git merge --ff-only b"),
)
WORKER = (tool_use("2026-11-10T02:00:00Z", "Bash", command="make check"),)
CODEX_CALLS = r'''text(await tools.exec_command({cmd:"cargo test --all","max_output_tokens":100}));
text(await tools.apply_patch("*** Begin Patch\n*** Update File: /r/src/b.rs\n@@\n-a\n+b\n*** End Patch\n"));
text(await tools.exec_command({cmd:"git log --oneline -3"}));'''
CODEX = (
    {"type": "turn_context", "payload": {"cwd": "/r", "model": "m"}},
    {"type": "response_item", "timestamp": "2026-11-10T03:00:00Z",
     "payload": {"type": "custom_tool_call", "name": "exec", "input": CODEX_CALLS}},
)
HEADER = "epoch\ttime\trole\ttool\tmodel\tsession_id\tsource\ttranscript\n"
MERGED = ["2026-11-12T01:00:00+00:00", "o1", "git"]


class RoleAuditTest(installed.CheckCase):
    """역할 경계 측정. 장부에는 Claude Orchestrator(o1), 워커(w1), 기록 경로가 없는 Codex Orchestrator(cx-audit)가 있다"""

    def setUp(self):
        super().setUp()
        for name in "CODEX_HOME", "PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX":
            self.env.pop(name, None)
        rows = [("orchestrator", "claude", "o1", self.jsonl("audit/o1.jsonl", ORCHESTRATOR)),
                ("worker-1", "claude", "w1", self.jsonl("audit/w1.jsonl", WORKER)), ("orchestrator", "codex", "cx-audit", "")]
        self.jsonl("home/.codex/sessions/2026/11/10/rollout-2026-11-10T03-00-00-cx-audit.jsonl", CODEX)
        self.write("home/.claude/herdr/handoff/auditdemo/sessions.tsv",
                   HEADER + "".join("1\tx\t%s\t%s\tm\t%s\tstartup\t%s\n" % row for row in rows))

    def jsonl(self, name, records):
        return self.write(name, "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records))

    def audit(self, *args):
        code, out, err = self.call("bin/herdr-usage", "--project", "auditdemo", "--audit", *args)
        self.assertEqual((code, err), (0, ""), out)
        return out

    def found(self, *args):
        """찾은 위반마다의 [시각, 세션, 종류, 내용]"""
        header, *rows = self.audit(*args, "--tsv").splitlines()
        self.assertEqual(header, "time\tsession\tkind\tdetail")
        return [row.split("\t") for row in rows]

    def assert_no_bytecode(self, folder):
        for project in self.project, installed.project:
            self.assertFalse((project / ".agents" / folder / "__pycache__").exists(), project)
        apple = self.tmp / "home/Library/Caches/com.apple.python"  # macOS의 /usr/bin/python3는 __pycache__ 대신 이 아래에 쓴다
        self.assertEqual([path for path in apple.rglob("*.pyc") if ".agents/%s/" % folder in str(path)], [])

    def test_same_rules_as_the_hook(self):
        """측정: Claude·Codex Orchestrator 기록에서 위반을 hook 규칙으로 센다(워커·메시지 안 명령·상태판 제외)"""
        self.assertEqual([row[:3] for row in self.found()],
                         [["2026-11-10T01:00:00+00:00", "o1", "edit"], ["2026-11-10T01:02:00+00:00", "o1", "check"],
                          ["2026-11-10T03:00:00+00:00", "cx-audit", "check"], ["2026-11-10T03:00:00+00:00", "cx-audit", "edit"], MERGED])

    def test_code_reads(self):
        """측정: 코드 직접 읽기는 참고로 따로 센다"""
        self.assertIn("코드 파일 직접 읽기: 1번 · 세션 1개", self.audit())

    def test_since(self):
        """측정: --since 뒤만"""
        self.assertEqual([row[:3] for row in self.found("--since", "2026-11-11")], [MERGED])

    def test_no_bytecode_in_hooks(self):
        """측정은 hook 디렉터리에 __pycache__를 남기지 않음"""
        self.found()
        self.assert_no_bytecode("hooks")

    def test_no_bytecode_in_bin(self):
        """hook·명령을 돌린 뒤에도 .agents/bin에 __pycache__가 없음(herdr_lib를 가져다 쓰는 쪽이 바이트코드를 쓰지 않음)"""
        fake_hc(self.tmp / "stub", self.hc_log, "hc-commander")
        self.settings(HERDR_MERGE_MODE="user", HERDR_CHECK_CMD='"echo run >>../check.log"', HERDR_VERIFY_CODE="1", HERDR_NOTIFY_CMD="true")
        self.turn("start", "[배정] M-01 — 작업")
        work = self.worktree("mm1")
        self.commit(work, {"a.txt": "a\n"})
        self.assertEqual(self.report("[병합대기] M-01 mm1 x", cwd=work)[0], 1)  # 독립 검증의 판정을 herdr-verify에 묻는다
        self.settings(HERDR_VERIFY_CODE="0")
        self.assertEqual(self.report("[병합대기] M-01 mm1 x", cwd=work)[0], 0)  # 뒤에서 검사하고 보낸다
        self.background_done()
        self.assertEqual(len(self.sent("t9", "[병합대기] M-01")), 1)
        for name in "herdr", "notify-send":
            self.write("stub/" + name, "#!/bin/sh\nexit 0\n").chmod(0o755)
        self.assertEqual(self.report("[병합대기] M-01 mm1", HERDR_ROLE="orchestrator", HERDR_TESTING=0, HERDR_NOTIFY=1)[0], 0)
        self.assertIn("\therdr desktop cmd\t", read(self.handoff / "notify.log"))
        guarded = {"tool_name": "Bash", "cwd": str(self.project), "tool_input": {"command": "git commit -q -m s"}}
        self.assertEqual(self.hook("role-guard.py", guarded, HERDR_ROLE="orchestrator")[0], 2)
        self.found()
        self.assert_no_bytecode("bin")

    def test_other_role(self):
        """측정: 다른 역할도 잴 수 있음"""
        self.assertEqual(self.found("worker-1"), [["2026-11-10T02:00:00+00:00", "w1", "check", "make check"]])

    def test_when_to_measure(self):
        """Orchestrator는 완료 선언 때 역할 경계를 잰다"""
        self.assertIn("herdr-usage --audit --since", read(installed.project / ".agents/skills/running-herdr-autopilot/references/orchestrator-finish.md"))


if __name__ == "__main__":
    unittest.main()
