"""herdr_lib의 셸·jq 흉내 함수가 흉내 내는 도구(tail, [[ ]], jq)와 같은 값을 내는지, 그리고 함께 쓰는 도구의 계약."""

import importlib.machinery
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core/bin"))
import herdr_lib as h  # noqa: E402


class TailBytesTest(unittest.TestCase):
    def test_last_n_lines_keep_their_newlines(self):
        self.assertEqual(h.tail_bytes(b"a\nb\nc\n", 2), b"b\nc\n")

    def test_unterminated_last_piece_counts_as_a_line(self):
        self.assertEqual(h.tail_bytes(b"a\nb", 1), b"b")
        self.assertEqual(h.tail_bytes(b"a\n\nb", 2), b"\nb")

    def test_more_lines_than_the_data_has_gives_all_of_it(self):
        self.assertEqual(h.tail_bytes(b"a\nb", 5), b"a\nb")
        self.assertEqual(h.tail_bytes(b"\n", 3), b"\n")

    def test_zero_lines_or_no_data_gives_nothing(self):
        self.assertEqual(h.tail_bytes(b"a\nb\n", 0), b"")
        self.assertEqual(h.tail_bytes(b"", 3), b"")


class BashCmpTest(unittest.TestCase):
    def test_decimal_integers_compare_as_numbers(self):
        self.assertTrue(h.bash_cmp("3", "lt", "10"))
        self.assertFalse(h.bash_cmp("10", "le", "3"))
        self.assertTrue(h.bash_cmp(5, "gt", "-1"))
        self.assertTrue(h.bash_cmp("7", "ge", 7))
        self.assertTrue(h.bash_cmp(" 7\n", "eq", "+7"))
        self.assertTrue(h.bash_cmp("1", "ne", "2"))

    def test_what_is_not_a_plain_decimal_is_left_to_bash(self):
        self.assertTrue(h.bash_cmp("010", "eq", "8"))
        self.assertTrue(h.bash_cmp("0x10", "gt", "15"))


class JqDumpTest(unittest.TestCase):
    def test_numbers_print_as_read_and_del_is_escaped(self):
        self.assertEqual(h.jq_dump({"n": h.Num("10"), "f": [h.Num("1.5")], "s": "a\x7f"}),
                         '{\n  "n": 10,\n  "f": [\n    1.5\n  ],\n  "s": "a\\u007f"\n}')


class DieBySignalTest(unittest.TestCase):
    """셸은 신호로 죽을 때 EXIT trap을 돈 뒤 그 신호로 죽는다. 부르는 쪽(herdr-timeout, 셸)은 끝 코드가 아니라 신호를 본다."""

    def run_lib(self, body, **kw):
        code = "import os, signal, sys\nsys.dont_write_bytecode = True\nsys.path.insert(0, %r)\nimport herdr_lib as h\n%s" % (
            str(Path(h.__file__).parent), body)
        return subprocess.run([sys.executable, "-B", "-c", code], stdout=subprocess.PIPE, **kw)

    def test_exit_trap_runs_then_the_process_dies_by_the_same_signal(self):
        done = self.run_lib("h.ExitTrap.install()\nh.ExitTrap.set(lambda: os.write(1, b'trap\\n'))\n"
                            "os.kill(os.getpid(), signal.SIGTERM)\nos.write(1, b'after\\n')")
        self.assertEqual((done.returncode, done.stdout), (-signal.SIGTERM, b"trap\n"))

    def test_children_handler_runs_atexit_then_dies_by_the_same_signal(self):
        done = self.run_lib("import atexit\nh.Children.install()\natexit.register(os.write, 1, b'atexit\\n')\n"
                            "os.kill(os.getpid(), signal.SIGHUP)\nos.write(1, b'after\\n')")
        self.assertEqual((done.returncode, done.stdout), (-signal.SIGHUP, b"atexit\n"))

    def test_writing_to_a_closed_pipe_runs_atexit_then_dies_by_sigpipe(self):
        r, w = os.pipe()
        os.close(r)
        try:
            done = self.run_lib("import atexit\nh.shell_stdio()\natexit.register(os.write, 1, b'atexit\\n')\n"
                                "sys.stderr.write('x\\n')\nos.write(1, b'after\\n')", stderr=w)
        finally:
            os.close(w)
        self.assertEqual((done.returncode, done.stdout), (-signal.SIGPIPE, b"atexit\n"))


class PathTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)

    def test_handoff_follows_the_home_of_the_moment(self):
        with mock.patch.dict(os.environ, {"HOME": self.root}):
            self.assertEqual(h.handoff("demo"), self.root + "/.claude/herdr/handoff/demo")

    def test_main_root_is_the_main_checkout_even_from_a_worktree(self):
        main, linked = self.root + "/main", self.root + "/linked"
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", main]
        subprocess.run(["git", "init", "-q", main], check=True)
        subprocess.run(git + ["commit", "-q", "--allow-empty", "-m", "c"], check=True)
        subprocess.run(git + ["worktree", "add", "-q", linked], check=True, stderr=subprocess.DEVNULL)
        os.mkdir(linked + "/sub")
        self.assertEqual([h.main_root(d) for d in (main, linked, linked + "/sub")], [main] * 3)
        with mock.patch.dict(os.environ, {"HERDR_PROJECT": ""}):
            self.assertEqual(h.project_of_bin(linked), "main")
        with mock.patch.dict(os.environ, {"HERDR_PROJECT": "named"}):
            self.assertEqual(h.project_of_bin(linked), "named")

    def test_outside_a_repository_there_is_no_main_root_and_no_project(self):
        with mock.patch.dict(os.environ, {"HERDR_PROJECT": "", "GIT_CEILING_DIRECTORIES": os.path.dirname(self.root)}):
            self.assertIsNone(h.main_root(self.root))
            self.assertEqual(h.project_of_bin(self.root), "")


class ShownRunTest(unittest.TestCase):
    """h.capture·h.call·h.capture_git: 셸의 $(명령)·명령처럼 명령의 stderr를 가리지 않는 판(h.run·h.out·h.git은 2>/dev/null)"""

    def py(self, body):
        """body를 herdr_lib를 가져온 새 프로세스에서 돌려 (끝 코드, stdout, stderr)를 낸다. 명령의 stderr는 그 프로세스의 stderr로 간다"""
        code = "import sys; sys.path.insert(0, %r); import herdr_lib as h\n%s" % (str(Path(h.__file__).parent), body)
        p = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, timeout=30)
        return p.returncode, p.stdout.decode(), p.stderr.decode()

    def test_capture_gives_the_exit_code_and_stdout_without_its_last_newlines_and_lets_stderr_through(self):
        self.assertEqual(self.py("print(h.capture(['sh', '-c', 'echo out; echo; echo; echo err >&2; exit 3']))"),
                         (0, "(3, 'out')\n", "err\n"))

    def test_quiet_capture_hides_stderr_and_a_missing_program(self):
        self.assertEqual(self.py("print(h.capture(['sh', '-c', 'echo err >&2'], quiet_err=True), h.capture(['/no/such'], quiet_err=True))"),
                         (0, "(0, '') (127, '')\n", ""))

    def test_a_missing_program_is_reported_like_the_shell_and_ends_with_127(self):
        self.assertEqual(self.py("print(h.capture(['/no/such']), h.call(['/no/such']))"),
                         (0, "(127, '') 127\n", "/no/such: No such file or directory\n/no/such: No such file or directory\n"))

    def test_a_command_killed_by_a_signal_ends_with_128_plus_the_signal(self):
        self.assertEqual(self.py("print(h.capture(['sh', '-c', 'kill -TERM $$'])[0], h.call(['sh', '-c', 'kill -TERM $$']))"),
                         (0, "143 143\n", ""))

    def test_capture_writes_what_this_process_printed_before_the_command_runs(self):
        self.assertEqual(self.py("sys.stdout.write('first '); h.call(['echo', 'second']); h.capture(['true'])"),
                         (0, "first second\n", ""))

    def test_call_shows_or_hides_the_commands_output_and_can_send_it_elsewhere(self):
        self.assertEqual(self.py("print(h.call(['sh', '-c', 'echo o; echo e >&2; exit 4']))"), (0, "o\n4\n", "e\n"))
        self.assertEqual(self.py("print(h.call(['sh', '-c', 'echo o; echo e >&2'], quiet_err=True, quiet_out=True))"), (0, "0\n", ""))
        self.assertEqual(self.py("h.call(['echo', 'o'], stdout=2)"), (0, "", "o\n"))

    def test_capture_git_gives_the_output_or_none_when_git_fails(self):
        with tempfile.TemporaryDirectory() as d:
            env = "import os; os.chdir(%r); os.environ['GIT_CEILING_DIRECTORIES'] = os.path.dirname(%r)\n" % (d, d)
            rc, out, err = self.py(env + "print(h.capture_git('rev-parse', '--show-toplevel'))")
            self.assertEqual((rc, out), (0, "None\n"))
            self.assertTrue(err.startswith("fatal: "), err)
            self.assertEqual(self.py(env + "print(h.capture_git('rev-parse', '--show-toplevel', quiet_err=True), h.capture_git('--version')[:11])"),
                             (0, "None git version\n", ""))


class FileToolsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def test_write_and_append_keep_bytes_that_are_not_utf8(self):
        path = os.path.join(self.dir, "f")
        raw = b"\xed\x95\x9c \xff\n"
        h.write(path, raw.decode("utf-8", "surrogateescape"))
        h.append(path, raw.decode("utf-8", "surrogateescape"))
        with open(path, "rb") as f:
            self.assertEqual(f.read(), raw * 2)

    def test_rm_removes_what_is_there_and_ignores_the_rest(self):
        there, folder = os.path.join(self.dir, "f"), os.path.join(self.dir, "d")
        h.write(there, "x")
        os.mkdir(folder)
        h.rm(there, os.path.join(self.dir, "none"), folder)
        self.assertEqual(os.listdir(self.dir), ["d"])

    def test_nonempty_is_the_shells_dash_s(self):
        empty, full = os.path.join(self.dir, "e"), os.path.join(self.dir, "f")
        h.write(empty, "")
        h.write(full, "x")
        self.assertEqual([h.nonempty(p) for p in (empty, full, os.path.join(self.dir, "none"))], [False, True, False])


class LedgerTest(unittest.TestCase):
    def test_first_row_of_an_empty_ledger_comes_after_the_head_line(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "received.tsv"), "w").close()
            for folder, name in ((d, "received"), (d, "received"), (d, "sessions")):
                h.ledger_append(folder, name, ["1", "t", "worker-1\udcff"])
            with open(os.path.join(d, "received.tsv"), "rb") as f:
                self.assertEqual(f.read(), b"epoch\ttime\trole\tsession_id\ttag\ttask\tgrade\tverify\n" + b"1\tt\tworker-1\xff\n" * 2)
            with open(os.path.join(d, "sessions.tsv"), "rb") as f:
                self.assertEqual(f.read(), b"epoch\ttime\trole\ttool\tmodel\tsession_id\tsource\ttranscript\tterminal\n1\tt\tworker-1\xff\n")

    def test_ledger_that_cannot_tell_its_position_still_gets_the_head_line_and_the_row(self):
        with tempfile.TemporaryDirectory() as d:
            os.mkfifo(os.path.join(d, "checks.tsv"))
            reader = os.open(os.path.join(d, "checks.tsv"), os.O_RDONLY | os.O_NONBLOCK)
            try:
                h.ledger_append(d, "checks", ["1", "t"])
                self.assertEqual(os.read(reader, 4096), ("\t".join(h.LEDGERS["checks"]) + "\n1\tt\n").encode())
            finally:
                os.close(reader)

    def test_herdr_flow_reads_the_columns_the_ledgers_are_written_with(self):
        # herdr-flow는 herdr_lib를 가져오지 않아 칸 이름을 따로 갖는다
        flow = importlib.machinery.SourceFileLoader("herdr_flow", str(Path(h.__file__).with_name("herdr-flow"))).load_module()
        for name, columns in flow.SCHEMAS.items():
            self.assertEqual(columns, h.LEDGERS[name][:len(columns)], name)

    def test_col_is_awks_field(self):
        self.assertEqual([h.col(["a", "b"], i) for i in (1, 2, 3)], ["a", "b", ""])


class EnvFileZeroTest(unittest.TestCase):
    def zero(self, text):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "harness.env")
            if text is not None:
                with open(path, "wb") as f:
                    f.write(text)
            with mock.patch.object(h, "ENV_FILE", path):
                return h.env_file_zero("HERDR_X")

    def test_only_a_whole_line_that_sets_zero_counts(self):
        for text in (b"HERDR_X=0\n", b"A=1\nHERDR_X='0'\n", b'HERDR_X="0"  \n', b"HERDR_X=0", b"\xff\nHERDR_X=0\r\n"):
            with self.subTest(text=text):
                self.assertIs(self.zero(text), True)
        for text in (b"", b"HERDR_X=1\n", b"HERDR_X=00\n", b"HERDR_X=0 # \xeb\x81\x94\n", b" HERDR_X=0\n", b"export HERDR_X=0\n",
                     b"HERDR_XY=0\n"):
            with self.subTest(text=text):
                self.assertIs(self.zero(text), False)

    def test_missing_file_is_none(self):
        self.assertIsNone(self.zero(None))


class FailOpenTest(unittest.TestCase):
    def ends(self, body):
        code = "import sys; sys.path.insert(0, sys.argv[1]); import herdr_lib as h\ndef main():\n    %s\nh.fail_open(main)" % body
        return subprocess.run([sys.executable, "-B", "-c", code, str(Path(h.__file__).parent)], stderr=subprocess.PIPE).returncode

    def test_ends_with_what_main_returns_and_lets_a_broken_hook_pass(self):
        self.assertEqual([self.ends(body) for body in ("return 2", "return 0", "return None", "raise KeyError('x')", "sys.exit(2)")],
                         [2, 0, 0, 0, 2])


class UserPromptTest(unittest.TestCase):
    def test_what_the_user_typed(self):
        for prompt in ("진행 상황 알려줘", "\n  다음 작업 시작\n", "(참고) 03-01 10:00 에 회의", "보고 형식은 (worker-1 t1 · 12-01 10:00) 이런 꼴이다"):
            with self.subTest(prompt=prompt):
                self.assertTrue(h.is_user_prompt(prompt))

    def test_what_sessions_and_tools_put_in(self):
        for prompt in ("", " \n\t", '<hc from="t1">[완료] A-1</hc>', "<environment_context>…", "[상태 조회] 12분 무입력", "# AGENTS.md\n…",
                       "[완료] A-1 끝 (worker-1 t1 · 12-01 10:00)", "[완료] A-1\n끝 (worker-1 t1 · ctx 40% · 12-01 10:00)\n\n",
                       "배정 바꿔 달라 (commander 2026-12-01 10:00 보냄)", "x" * 500 + " (orchestrator 2026-12-01 10:00 보냄) \n"):
            with self.subTest(prompt=prompt):
                self.assertFalse(h.is_user_prompt(prompt))


if __name__ == "__main__":
    unittest.main()
