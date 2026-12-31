"""설치된 herdr-usage --errors가 여러 세션에서 되풀이된 도구 오류를 모양으로 묶어 세는지 확인한다.

실행: python3 -B tests/test_usage_errors.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다).
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import installed_project as installed

setUpModule = installed.setUpModule
SESSIONS = (
    ("e1", "worker-1", "Exit code 1\n(eval):1: == not found"),
    ("e2", "worker-2", "Exit code 1\n(eval):3: === not found"),
    ("e3", "verifier-1", "Exit code 1\n(eval):12: == not found"),
    ("e4", "worker-1", "Exit code 2\nls: /tmp/abc123: No such file or directory"),
)


def transcript(error):
    """오류 하나와 성공 하나가 든 Claude 대화 기록"""
    calls = [{"type": "tool_use", "id": i, "name": "Bash", "input": {"command": c}} for i, c in (("t1", "x"), ("t2", "y"))]
    results = [{"type": "tool_result", "tool_use_id": "t1", "is_error": True, "content": error},
               {"type": "tool_result", "tool_use_id": "t2", "is_error": False, "content": "fine"}]
    events = [{"type": "assistant", "timestamp": "2026-11-10T01:00:00Z", "message": {"content": calls}},
              {"type": "user", "timestamp": "2026-11-10T01:00:01Z", "message": {"content": results}}]
    return "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events)


class RepeatedErrorTest(unittest.TestCase):
    """되풀이 오류 세기"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        handoff = self.home / ".claude/herdr/handoff/errdemo"
        handoff.mkdir(parents=True)
        rows = ["epoch\ttime\trole\ttool\tmodel\tsession_id\tsource\ttranscript"]
        for sid, role, error in SESSIONS:
            path = self.home / (sid + ".jsonl")
            path.write_text(transcript(error), encoding="utf-8")
            rows.append("1\tx\t%s\tclaude\tm\t%s\tstartup\t%s" % (role, sid, path))
        (handoff / "sessions.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")

    def errors(self, *args):
        """머리글을 뺀 줄의 칸들"""
        done = subprocess.run([str(installed.project / ".agents/bin/herdr-usage"), "--project", "errdemo", "--tsv", "--errors", *args],
                              env=dict(os.environ, HOME=str(self.home)), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8")
        self.assertEqual(done.returncode, 0, done.stderr)
        header, *rows = done.stdout.splitlines()
        self.assertEqual(header, "sessions\terrors\troles\tshape")
        return [row.split("\t") for row in rows]

    def test_shape_repeated_in_three_sessions(self):
        """세션 3개 이상 되풀이한 오류 모양만 냄(숫자·경로를 묶음)"""
        rows = self.errors()
        self.assertEqual([row[:3] for row in rows], [["3", "3", "verifier-1,worker-1,worker-2"]])
        self.assertIn("not found", rows[0][3])

    def test_minimum_sessions(self):
        """기준 세션 수를 바꿀 수 있음"""
        self.assertEqual(len(self.errors("1")), 2)

    def test_orchestrator_is_told(self):
        """Orchestrator는 완료 선언 때 되풀이 오류를 봄"""
        reference = installed.project / ".agents/skills/running-herdr-autopilot/references/orchestrator-finish.md"
        self.assertIn("herdr-usage --errors --since", reference.read_text(encoding="utf-8"))

    def test_since(self):
        """--since 뒤의 오류만"""
        self.assertEqual(self.errors("1", "--since", "2026-11-11"), [])


if __name__ == "__main__":
    unittest.main()
