"""설치된 명령과 hook이 표준 출력·오류의 읽는 쪽이 먼저 닫혀도(… | head -1) 셸 판처럼 끝나는지 확인한다.

실행: python3 -B tests/test_closed_output.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import os
import signal
import subprocess
import sys
import unittest

import installed_project as installed
from installed_project import ROOT, WAIT_SECONDS, read

setUpModule = installed.setUpModule

BROKEN = -signal.SIGPIPE  # 셸이 141(128+13)로 보는 끝
CLOSED = {"stdout": ">&-", "stderr": "2>&-"}
WRITES_TO_CHILD = """
import subprocess, sys
sys.path.insert(0, sys.argv[1])
import herdr_lib as h
h.shell_stdio()
subprocess.run(["true"], input=b"x" * 4000000)
print("alive")
"""


class ClosedOutputTest(installed.CheckCase):
    """읽는 쪽이 먼저 닫은 출력 파이프. 셸 판(bash)은 닫힌 파이프에 쓰는 자리에서 멈추고 EXIT trap을 돈 뒤 SIGPIPE로 끝난다"""

    def setUp(self):
        super().setUp()
        self.env["SHELL"] = "/bin/zsh"
        self.settings(HERDR_CHECK_CMD='"echo run >>../count.log"', HERDR_CHECK_FILE_CMD='"! grep -n BAD {files}"')
        self.bad = self.project / "bad.txt"
        self.bad.write_text("BAD\n")
        self.bin, self.hooks = self.project / ".agents/bin", self.project / ".agents/hooks"

    def run_with(self, command, given="", cwd=None, env=None, **streams):
        """명령을 그 표준 출력·오류로 돌려 (끝 코드, 넘기지 않은 쪽의 글들을 합친 것)을 낸다"""
        ignored = streams.pop("ignored", False)
        done = subprocess.run([str(word) for word in command], input=given.encode(), cwd=str(cwd or self.repo), env=dict(self.env, **(env or {})),
                              restore_signals=not ignored, timeout=WAIT_SECONDS,
                              **{**dict(stdout=subprocess.PIPE, stderr=subprocess.PIPE), **streams})
        return done.returncode, b"".join(text for text in (done.stdout, done.stderr) if text).decode()

    def pipe_closed(self, stream, *command, ignored=False, **options):
        """읽는 쪽을 닫은 파이프를 그 출력으로 넘긴다. ignored면 셸의 trap "" PIPE 뒤처럼 SIGPIPE를 무시한 채 넘긴다(Python은 무시한 채 시작한다)"""
        reader, writer = os.pipe()
        os.close(reader)
        try:
            return self.run_with(command, ignored=ignored, **options, **{stream: writer})
        finally:
            os.close(writer)

    def number_closed(self, stream, *command, **options):
        """그 출력의 번호가 닫힌 채(>&-) 부른다"""
        return self.run_with(["/bin/bash", "-c", '"$@" ' + CLOSED[stream], "_", *command], **options)

    def read_only(self, *command, **options):
        """표준 오류를 읽기 전용으로 연 채(2</dev/null) 부른다"""
        with open(os.devnull) as null:
            return self.run_with(command, stderr=null, **options)

    def committed(self, name):
        """앞 커밋이 검사를 통과한 뒤 커밋이 하나 더 있는 작업 worktree"""
        work = self.worktree(name)
        code, out, err = self.check(cwd=work)
        self.assertEqual(code, 0, out + err)
        self.commit(work, {name + ".txt": "x\n"})
        return work

    def assert_unlocked(self):
        self.assertTrue(self.handoff.exists())
        self.assertEqual([path.name for path in self.handoff.glob(".worker-1.check*.lockd")], [])

    def report_before(self):
        code, _, err = self.report("[진행] P-00 앞선 보고")
        self.assertEqual(code, 0, err)

    def assert_reported(self, message):
        """Orchestrator에 보내고, 앞선 보고가 있는 보고 기록에 한 줄을 더했다"""
        self.assert_sent("t9", message)
        self.assertEqual([row[8].startswith(message) for row in self.ledger("reports")[1:]], [False, True])

    def test_watch_status(self):
        """닫힌 표준 출력: herdr-watch --status는 끝 코드 141, Traceback 없음"""
        self.handoff.mkdir(parents=True)
        (self.handoff / "watch.log").write_text("a\nb\n")
        self.assertEqual(self.pipe_closed("stdout", self.bin / "herdr-watch", "--status"), (BROKEN, ""))

    def test_report(self):
        """닫힌 표준 출력: herdr-report는 보내고 기록한 뒤 '보냄' 줄에서 141로 끝남"""
        self.report_before()
        self.assertEqual(self.pipe_closed("stdout", self.bin / "herdr-report", "[진행] P-01 닫힌 출력"), (BROKEN, ""))
        self.assert_reported("[진행] P-01 닫힌 출력")

    def test_usage(self):
        """닫힌 표준 오류: herdr-report 사용법 오류도 141, 표준 출력에 Traceback 없음"""
        self.assertEqual(self.pipe_closed("stderr", self.bin / "herdr-report"), (BROKEN, ""))

    def test_check_lock(self):
        """닫힌 표준 오류: herdr-check는 141로 끝나도 검사 잠금을 남기지 않음(EXIT trap 자리를 돎)"""
        self.assertEqual(self.pipe_closed("stderr", self.bin / "herdr-check", cwd=self.committed("pipe")), (BROKEN, ""))
        self.assert_unlocked()

    def test_guard(self):
        """표준 오류가 닫힌 파이프·닫힌 번호(2>&-)·읽기 전용(2</dev/null)이어도 bash-guard는 끝 코드 2로 막고 허용은 0"""
        # Claude Code는 2가 아닌 끝 코드(141 포함)를 오류로 보고 명령을 실행한다. 셸 판은 SIGPIPE 기본이면 141, 무시면 2였다.
        # Python은 시작할 때 SIGPIPE를 무시로 바꿔 원래 상태를 알 수 없어 늘 2로 둔다
        guard = self.hooks / "bash-guard.sh"
        denied, allowed = (json.dumps({"tool_name": "Bash", "tool_input": {"command": command}}) for command in ("echo ====", "ls"))
        self.assertEqual([self.pipe_closed("stderr", guard, given=denied), self.pipe_closed("stderr", guard, given=denied, ignored=True),
                          self.number_closed("stderr", guard, given=denied), self.read_only(guard, given=denied),
                          self.number_closed("stderr", guard, given=allowed)], [(2, "")] * 4 + [(0, "")])

    def test_edit_check(self):
        """표준 오류를 쓰지 못해도 편집 검사 hook은 실패를 끝 코드 2로 돌려줌"""
        edit, given = self.hooks / "check-edit.sh", json.dumps({"tool_name": "Edit", "tool_input": {"file_path": str(self.bad)}})
        self.assertEqual([self.pipe_closed("stderr", edit, given=given), self.number_closed("stderr", edit, given=given),
                          self.read_only(edit, given=given)], [(2, "")] * 3)

    def test_disk_guard(self):
        """디스크 가드: 첫 줄 뒤 표준 오류가 닫혀도 셸 판처럼 끝 코드 5로 끝나고 잠금을 남기지 않음"""
        work = self.committed("disk")
        self.settings(HERDR_MIN_DISK_GB="99999999")
        check = subprocess.Popen([str(self.bin / "herdr-check")], cwd=str(work), env=dict(self.env, XDG_CACHE_HOME=str(self.tmp / "cache-disk")),
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        first = b""
        while not first.endswith(b"\n"):  # 한 글자씩 읽어 첫 줄 뒤에서 닫는다
            letter = check.stderr.read(1)
            if not letter:
                break
            first += letter
        check.stderr.close()
        with check.stdout:
            self.assertEqual((check.wait(timeout=WAIT_SECONDS), check.stdout.read()), (5, b""))
        self.assertRegex(first.decode(), r"^디스크 여유 \d+GB < HERDR_MIN_DISK_GB 99999999GB")
        self.assert_unlocked()

    def test_ignored_signal(self):
        """SIGPIPE를 무시한 채 불려도 닫힌 표준 출력이면 보내고 기록한 뒤 141(Python은 원래 SIGPIPE 상태를 알 수 없다), Traceback 없음"""
        self.report_before()
        self.assertEqual(self.pipe_closed("stdout", self.bin / "herdr-report", "[진행] P-03 SIGPIPE 무시", ignored=True), (BROKEN, ""))
        self.assert_reported("[진행] P-03 SIGPIPE 무시")

    def test_external_command(self):
        """외부 명령 자리(셸 판의 jq 출력)는 표준 출력이 닫혀도 그 출력만 버리고 끝 코드 0"""
        self.assertEqual(self.pipe_closed("stdout", self.hooks / "session-start.sh", given='{"source":"startup"}'), (0, ""))

    # Rust로 만든 env(uutils coreutils)는 닫힌 0·1·2번을 /dev/null로 다시 열고 exec한다. shebang(#!/usr/bin/env python3)을 거치면
    # 닫힌 번호가 Python에 닿지 않으므로, 끝 코드가 그 번호에 달린 아래 호출은 python3로 바로 띄운다

    def test_closed_number(self):
        """표준 출력이 닫힌 채(>&-) [진행]: 보내고 기록한 뒤 셸 판처럼 끝 코드 1"""
        self.report_before()
        code, err = self.number_closed("stdout", sys.executable, self.bin / "herdr-report", "[진행] P-02 닫힌 번호")
        self.assertEqual(code, 1, err)
        self.assertRegex(err, r"\A[^\n]*write error[^\n]*\n\Z")
        self.assert_reported("[진행] P-02 닫힌 번호")

    def test_clean(self):
        """표준 출력이 닫힌 채(>&-) herdr-clean: Traceback 없이 셸 판처럼 끝 코드 1"""
        code, err = self.number_closed("stdout", sys.executable, self.bin / "herdr-clean", "--dry-run", env={"XDG_CACHE_HOME": str(self.tmp / "cache-closed")})
        self.assertEqual(code, 1, err)
        self.assertNotRegex(err, "Traceback|Exception ignored")

    def test_last_line(self):
        """출력이 닫힌 채 부르면 셸 판처럼 마지막 echo의 끝 코드(tell·harness-report·session --dry-run 1, set -e인 view·harness 사용법 1)"""
        calls = {"tell": ("stdout", self.bin / "herdr-tell", "닫힌 번호"),
                 "harness-report": ("stdout", self.bin / "herdr-harness-report", "smoke", "닫힌 번호"),
                 "session": ("stdout", self.bin / "herdr-session", "--dry-run", "worker-2", "claude"),
                 "view": ("stderr", self.bin / "herdr-view"),
                 "harness": ("stderr", ROOT / "bin/harness")}
        done = {name: self.number_closed(stream, sys.executable, *command) for name, (stream, *command) in calls.items()}
        self.assertEqual({name: code for name, (code, _) in done.items()}, dict.fromkeys(calls, 1), done)
        for name, (_, said) in done.items():
            self.assertNotRegex(said, "Traceback|Exception ignored", name)
        self.assertEqual(len(self.sent("t9", "닫힌 번호 (")), 1)
        self.assertEqual(len(list((self.tmp / "home/inbox").rglob("*.md"))), 1)

    def test_child_pipe(self):
        """자식에게 쓰던 파이프가 닫혀도 명령은 죽지 않음"""
        done = subprocess.run([sys.executable, "-B", "-c", WRITES_TO_CHILD, str(self.bin)], env=self.env, timeout=WAIT_SECONDS,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"alive\n", b""))


if __name__ == "__main__":
    unittest.main()
