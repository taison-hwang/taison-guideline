"""설치된 herdr-check가 앞 PASS를 이어받는 때와 이어받지 않는 때, 검사 기록과 시간 제한을 확인한다.

실행: python3 -B tests/test_check_inherit.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import re
import unittest

import installed_project as installed
from installed_project import git, lines, read

setUpModule = installed.setUpModule


class InheritTest(installed.CheckCase):
    """검사 결과 이어받기. 검사 명령은 돈 횟수를 count.log에 남기고, 문서(docs/*, *.md)만 바뀌면 건너뛴다"""
    ROLE = "worker-7"

    def setUp(self):
        super().setUp()
        self.settings(HERDR_CHECK_CMD='"echo run >>count.log"', HERDR_CHECK_SKIP_PATHS='"docs/* *.md"')
        self.base = self.commit(self.repo, {".gitignore": "count.log\n", "a.txt": "a\n"})
        self.pass_check()

    def pass_check(self):
        """지금 HEAD가 검사를 통과한다"""
        code, _, err = self.check()
        self.assertEqual(code, 0, err)
        self.assertRegex(self.check_state(), "^PASS ")

    def runs_of_check(self):
        return read(self.repo / "count.log").count("run\n")

    def inherit(self):
        """문서만 바꿔 앞 PASS를 이어받은 커밋을 만들고 (SHA, 그 기록)을 낸다"""
        head = self.commit(self.repo, {"docs/x.md": "d\n", "README.md": "r\n"})
        return head, self.check_state()

    def pass_code(self):
        """이어받은 커밋 위에서 코드를 바꿔 통과한다"""
        self.inherit()
        self.commit(self.repo, {"b.txt": "b\n"})
        self.pass_check()

    def test_header(self):
        """검사 기록 머리글"""
        self.assertEqual(self.ledger("checks")[0][:7], ["epoch", "time", "role", "session_id", "sha", "result", "seconds"])

    def test_each_check_is_recorded(self):
        """검사마다 기록"""
        self.assertEqual([[row[2], *row[4:6]] for row in self.ledger("checks")[1:]], [["worker-7", self.base, "PASS"]])

    def test_inherits(self):
        """건너뛸 경로만 바뀌면 PASS를 이어받음"""
        head, state = self.inherit()
        self.assertEqual(state, "PASS %s 이어받음 %s" % (head, self.base[:12]))

    def test_inherited_is_not_run_again(self):
        """이어받으면 검사를 다시 돌리지 않음"""
        self.inherit()
        code, _, err = self.check()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.runs_of_check(), 1)

    def test_inherit_is_recorded(self):
        """이어받음도 검사 기록에 남김"""
        head, _ = self.inherit()
        self.check()
        self.assertEqual([row[4] for row in self.ledger("checks") if row[5] == "INHERIT"], [head])

    def test_code_change(self):
        """코드가 바뀌면 이어받지 않음"""
        self.inherit()
        self.commit(self.repo, {"b.txt": "b\n"})
        self.assertEqual(self.check_state(), "NONE")

    def test_code_moved_to_skipped_path(self):
        """코드를 건너뛸 경로로 옮겨도 이어받지 않음"""
        self.pass_code()
        git(self.repo, "mv", "b.txt", "docs/b.txt")
        self.commit(self.repo, {})
        self.assertEqual(self.check_state(), "NONE")

    def test_uncommitted_change(self):
        """커밋 안 된 변경이 있으면 이어받지 않음"""
        self.pass_code()
        self.commit(self.repo, {"docs/w.md": "w\n"})
        uncommitted = self.repo / "docs/z.md"
        uncommitted.write_text("z\n")
        self.assertEqual(self.check_state(), "NONE")
        uncommitted.unlink()
        self.assertRegex(self.check_state(), "^PASS .* 이어받음 ")

    def test_no_skipped_paths(self):
        """건너뛸 경로가 비면 이어받지 않음"""
        self.pass_code()
        self.settings(HERDR_CHECK_SKIP_PATHS="")
        self.commit(self.repo, {"docs/y.md": "y\n"})
        self.assertEqual(self.check_state(), "NONE")
        self.settings(HERDR_CHECK_SKIP_PATHS='"docs/* *.md"')
        self.assertRegex(self.check_state(), "^PASS .* 이어받음 ")

    def test_default_timeout(self):
        """검사 시간 제한 기본값은 넉넉하게"""
        self.assertIn("HERDR_CHECK_TIMEOUT=3600", lines(installed.project / ".agents/harness.env"))
        self.assertRegex(read(installed.project / ".agents/bin/herdr-check"), r'HERDR_CHECK_TIMEOUT(=|": ")3600')

    def test_timeout_tells_longest_pass(self):
        """시간 초과면 지난 PASS 중 가장 긴 검사 시간을 알림"""
        with open(str(self.handoff / "checks.tsv"), "a", encoding="utf-8") as ledger:
            for result, seconds in ("PASS", 70), ("PASS", 8), ("FAIL", 900):
                ledger.write("1794189600\tx\tworker-7\t\t%s\t%s\t%d\t0\n" % ("0" * 40, result, seconds))
        self.settings(HERDR_CHECK_CMD='"sleep 3"', HERDR_CHECK_TIMEOUT="1")
        head = self.commit(self.repo, {"t.txt": "t\n"})
        code, _, err = self.check()
        self.assertEqual(code, 1, err)
        self.assertTrue(re.search("시간 초과.*지난 PASS 중 가장 긴 검사: 70s", err), err)
        self.assertEqual(self.check_state(), "FAIL " + head)


if __name__ == "__main__":
    unittest.main()
