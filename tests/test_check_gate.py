"""설치된 herdr-report가 [완료]·[병합완료]를 보내기 전에 거치는 검사 관문을 확인한다.

실행: python3 -B tests/test_check_gate.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed
from installed_project import git, read, wait_until

setUpModule = installed.setUpModule


class GateTest(installed.CheckCase):
    """검사 관문. 검사는 돈 것을 작업 트리의 count.log에 남기고 fail.flag가 있는 커밋에서 실패한다. work는 repo의 작업 worktree다.
    뒤 상태를 만드는 passed → failed → fixed → merged는 앞 단계를 차례로 거친다(한 작업의 앞 기록이 남아 있게)"""

    def setUp(self):
        super().setUp()
        for task in "A-02", "A-04", "A-06":
            self.turn("start", "[배정] %s — 작업" % task)
        self.commit(self.repo, {".gitignore": "count.log\n"})
        self.settings(HERDR_CHECK_CMD='"echo run >>count.log; test ! -e fail.flag"')
        self.work = self.worktree("wt")

    def done(self, message, cwd=None):
        """성공해야 하는 보고의 (표준 출력, 표준 오류)"""
        code, out, err = self.report(message, cwd=cwd or self.work)
        self.assertEqual(code, 0, err)
        return out, err

    def refused(self, code, reason, message, cwd=None):
        """까닭을 알리고 그 끝 코드로 막으며, 그 작업의 보고를 어디로도 보내지 않는다"""
        found, _, err = self.report(message, cwd=cwd or self.work)
        self.assertEqual(found, code, err)
        self.assertIn(reason, err)
        self.assert_not_sent(message.split()[1])

    def runs_of_check(self, folder=None):
        count = (folder or self.work) / "count.log"
        return len(read(count).splitlines()) if count.exists() else 0

    def passed(self):
        """검사를 통과해 A-04를 보고한 커밋"""
        head = self.commit(self.work, {"a2.txt": "a\n"})
        self.done("[완료] A-04 x")
        return head

    def failed(self):
        """그 위에서 검사가 실패해 A-05가 막힌 커밋"""
        self.passed()
        head = self.commit(self.work, {"fail.flag": ""})
        self.refused(1, "검사가 실패해 [완료]를 보내지 않았다", "[완료] A-05 x")
        return head

    def fixed(self):
        """고쳐서 검사를 돌리고 A-06을 보고한 커밋. count.log에는 고친 뒤 돈 검사만 있다"""
        self.failed()
        head = self.commit(self.work, {"fail.flag": None})
        (self.work / "count.log").unlink()
        self.assertEqual(self.check(cwd=self.work)[0], 0)
        self.done("[완료] A-06 x")
        return head

    def merged(self):
        """메인 체크아웃에 빨리 감기로 넣고 [병합완료]를 보낸 커밋. 메인 체크아웃에는 커밋 안 된 파일이 있다"""
        head = self.fixed()
        git(self.repo, "merge", "-q", "--ff-only", "wt")
        (self.work / "count.log").unlink()
        (self.repo / "a.txt").write_text("x\n")
        self.done("[병합완료] A-06 %s x" % head[:12], self.repo)
        return head

    def test_no_command(self):
        """검사 명령이 없으면 막지 않고 미설정 표시"""
        self.settings(HERDR_CHECK_CMD="")
        self.done("[완료] A-02 x")
        self.assert_sent("t9", "[완료] A-02 x · 검사 미설정")

    def test_no_record(self):
        """기록이 없으면 오류 없이 NONE"""
        self.assertEqual(self.check_state(HERDR_ROLE="never-checked"), "NONE")

    def test_uncommitted_change(self):
        """worktree에 커밋 안 된 변경이 있으면 [완료]를 막음"""
        (self.work / "a.txt").write_text("x\n")
        self.refused(1, "커밋 안 된 변경이 있어 [완료]를 보내지 않았다", "[완료] A-03 x")
        self.assertEqual(self.runs_of_check(), 0)

    def test_progress(self):
        """[진행]은 커밋 안 된 변경이 있어도 보냄"""
        (self.work / "a.txt").write_text("x\n")
        self.done("[진행] A-03 x")
        self.assert_sent("t9", "[진행] A-03 x")

    def test_pass(self):
        """검사 통과하면 SHA를 붙여 보냄"""
        head = self.passed()
        self.assert_sent("t9", "[완료] A-04 x · 검사 PASS " + head)
        self.assertEqual(self.runs_of_check(), 1)

    def test_pass_of_commit(self):
        """검사 통과 기록을 SHA로 조회"""
        head = self.passed()
        self.assertEqual(self.check_state("--status-of", head, cwd=self.work), "PASS " + head)

    def test_no_record_of_commit(self):
        """기록이 없는 SHA는 NONE"""
        self.passed()
        before = git(self.work, "rev-parse", "HEAD~1").strip()
        self.assertEqual(self.check_state("--status-of", before, cwd=self.work), "NONE")

    def test_failure(self):
        """검사 실패하면 [완료]를 막음"""
        self.failed()

    def test_failure_is_recorded(self):
        """실패 기록"""
        head = self.failed()
        self.assertEqual(self.check_state(cwd=self.work), "FAIL " + head)

    def test_passed_commit_is_reported(self):
        """같은 HEAD에서 통과한 기록이 있으면 다시 돌리지 않음"""
        head = self.fixed()
        self.assertEqual(self.runs_of_check(), 1)
        self.assert_sent("t9", "[완료] A-06 x · 검사 PASS " + head)

    def test_passed_commit_is_checked(self):
        """이미 통과한 커밋은 herdr-check를 다시 불러도 돌지 않음"""
        self.fixed()
        self.assertEqual(self.check(cwd=self.work)[0], 0)
        self.assertEqual(self.runs_of_check(), 1)

    def test_orchestrator(self):
        """Orchestrator의 [완료]는 관문을 거치지 않음"""
        self.fixed()
        for folder in self.repo, self.work:
            (folder / "dirty.txt").write_text("")
        self.hc_log.write_text("")
        code, _, err = self.report("[완료] x", cwd=self.work, HERDR_ROLE="orchestrator")
        self.assertEqual(code, 0, err)
        self.assertEqual((self.runs_of_check(), self.runs_of_check(self.repo)), (1, 0))
        self.assert_not_sent("[완료]")  # Commander가 없어 파일에 남는다. 관문을 거쳤으면 뒤에 검사 표시가 붙는다
        self.assertRegex(read(self.handoff / "pending-decisions.md"), r"\A- \S+ \S+ \[완료\] x \(orchestrator [^\n]*\n\Z")

    def test_unmerged_commit(self):
        """[병합완료]는 기본 브랜치에 없는 SHA를 거부"""
        head = self.fixed()
        self.hc_log.write_text("")
        self.refused(1, "이 메인 체크아웃의 HEAD(%s)에 없다" % git(self.repo, "rev-parse", "main")[:12],
                     "[병합완료] A-06 %s x" % head[:12], self.repo)

    def test_merged_without_commit(self):
        """[병합완료]는 SHA가 없으면 거부"""
        self.fixed()
        self.hc_log.write_text("")
        self.refused(2, "[병합완료] <작업 ID> <병합한 SHA> <요약>", "[병합완료] A-06 x", self.repo)

    def test_merged(self):
        """[병합완료]는 그 SHA의 PASS 기록을 붙여 바로 보냄(검사를 다시 돌리지 않음)"""
        head = self.merged()
        self.assert_sent("t9", "[병합완료] A-06 %s x · 검사 PASS %s" % (head[:12], head))
        self.background_done()
        self.assertEqual((self.runs_of_check(self.repo), self.runs_of_check()), (0, 0))

    def test_merged_is_recorded(self):
        """[병합완료]를 보고 기록에 남김"""
        head = self.merged()
        self.assertEqual(self.ledger("reports")[-1][4:7], ["병합완료", "A-06", head])

    def main_checkout(self):
        """섞인 변경이 있는 메인 체크아웃에서 커밋된 HEAD를 보고한다. (SHA, 표준 출력과 오류)를 낸다"""
        self.merged()
        head = self.commit(self.repo, {"m.txt": "m\n"})
        (self.repo / "stray.txt").write_text("y\n")
        self.hc_log.write_text("")
        return head, "".join(self.done("[완료] A-07 x", self.repo))

    def test_main_checkout(self):
        """메인 체크아웃의 [완료]는 그 자리에서 검사하지 않음"""
        head, said = self.main_checkout()
        self.assertTrue(self.sent("t9")[0].startswith("[진행] A-07 커밋 %s 검사 중(뒤에서)" % head[:12]), read(self.hc_log))
        self.assertIn("커밋된 HEAD %s만 본다" % head[:12], said)
        self.background_done()
        self.assertEqual(self.runs_of_check(self.repo), 0)

    def test_main_checkout_in_background(self):
        """메인 체크아웃의 [완료]는 커밋된 HEAD를 뒤에서 검사해 보냄"""
        head, _ = self.main_checkout()
        wait_until("뒤 검사의 [완료]", lambda: self.sent("t9", "A-07 x · 검사 PASS"))
        self.background_done()
        self.assert_sent("t9", "[완료] A-07 x · 검사 PASS " + head)


if __name__ == "__main__":
    unittest.main()
