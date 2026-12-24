"""설치된 herdr-report가 [완료] 앞에서 독립 검증(herdr-verify)을 띄우고 그 판정대로 보내거나 막는지 확인한다.

실행: python3 -B tests/test_verify_gate.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed
from installed_project import git, next_second, read

setUpModule = installed.setUpModule


class FirstReportTest(installed.VerifyCase):
    """아무 기록도 없는 프로젝트의 첫 [완료]"""

    def setUp(self):
        super().setUp()
        self.head = self.assigned("V-01", {"b.txt": "b\n"})
        self.base = git(self.repo, "rev-parse", "main").strip()

    def passed(self):
        """검사와 독립 검증을 모두 통과해 [완료]가 간 상태"""
        self.reported("[완료] V-01 x")
        self.within_sent("t9", "[완료] V-01 x")

    def test_starts_in_background(self):
        """판정이 없으면 [완료]를 보내지 않고 검사와 독립 검증을 뒤에서"""
        self.reported("[완료] V-01 x")
        progress = self.just_started()
        self.assertTrue(progress.startswith("[진행] V-01 커밋 %s 검사·독립 검증 중(뒤에서)" % self.head[:12]), progress)

    def test_passed(self):
        """둘 다 PASS면 검사와 판정을 붙여 [완료]를 보냄"""
        self.passed()
        self.background_done()
        self.assertEqual(len(self.sent("t9", "[완료]")), 1)  # 판정을 붙이지 않은 [완료]가 먼저 가지 않았다
        self.assert_sent("t9", "[완료] V-01 x · 검사 PASS %s · 독립 검증 PASS %s %s" % (self.head, self.head[:12], self.record("V-01", self.head)))

    def test_tool(self):
        """검증 도구·모델·effort는 HERDR_VERIFIER_*"""
        self.passed()
        self.assertRegex(read(self.agent / "agent.log"), r'\Aexec [^\n]*-m gpt-x -c model_reasoning_effort="high"[^\n]*\n\Z')

    def test_own_worktree(self):
        """검증은 작성자 worktree가 아닌 그 SHA의 검증 전용 worktree에서"""
        self.passed()
        folder = self.verify_folder("V-01")
        self.assertEqual(read(self.agent / "agent.pwd"), "%s\n" % folder)
        self.assertFalse(folder.exists())
        self.assertIn("%s (커밋 %s 에 고정한" % (folder, self.head), self.prompt())

    def test_assignment(self):
        """검증자에게 [배정] 원문을 넘기고 작성자 worktree 경로는 지움"""
        self.passed()
        prompt = self.prompt()
        self.assertIn("수용 기준: 저장 뒤 다시 읽힌다", prompt)
        self.assertIn("독립 검증: 저장 뒤 다시 읽기", prompt)
        self.assertIn("작성자 worktree: 쓰지 않는다", prompt)
        self.assertNotIn(str(self.work), prompt)

    def test_no_project_guides(self):
        """프로젝트 지침 파일이 없으면 프롬프트에 그 줄이 없음"""
        self.passed()
        self.assertIn("[배정] 원문", self.prompt())
        self.assertNotIn("프로젝트 검증 지침", self.prompt())
        self.assertNotIn("프로젝트 공통 지침", self.prompt())

    def test_range(self):
        """범위는 기본 브랜치와 갈라진 곳부터 그 SHA까지"""
        self.commit(self.repo, {"later.txt": "main\n"})
        self.passed()
        self.assertIn("git diff %s %s " % (self.base, self.head), self.prompt())

    def test_not_this_session(self):
        """검증 세션은 이 세션의 역할·주소를 물려받지 않음(hook을 타지 않음)"""
        self.env["CLAUDECODE"] = "1"
        self.passed()
        self.assertEqual(read(self.agent / "agent.env"), "")

    def test_ledger(self):
        """판정을 verdicts.tsv에 남기고 패치로 조회"""
        self.passed()
        (row,) = self.verdicts("V-01")
        self.assertEqual([row[2], *row[4:6], *row[7:12]],
                         [self.ROLE, self.base, self.head, "PASS", self.record("V-01", self.head), "codex", "gpt-x", "high"])
        self.assertEqual(self.verify("--status", "V-01"), (0, "PASS %s %s\n" % (self.head, self.record("V-01", self.head)), ""))

    def test_rebased(self):
        """패치가 같으면 다시 검증하지 않고 판정을 붙임"""
        self.passed()
        self.commit(self.repo, {"m.txt": "m\n"})
        git(self.work, "rebase", "-q", "main")
        rebased = git(self.work, "rev-parse", "HEAD").strip()
        self.assertNotEqual(rebased, self.head)
        self.reported("[완료] V-01 rebase")
        self.assert_sent("t9", "[완료] V-01 rebase · 독립 검증 PASS %s %s · 검사 PASS %s" % (self.head[:12], self.record("V-01", self.head), rebased))
        self.assertEqual(self.verifications(), 1)


class IssuesTest(installed.VerifyCase):
    """차단 지적(ISSUES)을 받은 작업. 앞서 끝낸 다른 작업의 기록이 있다"""

    def setUp(self):
        super().setUp()
        self.earlier_work()
        self.head = self.assigned("V-03", {"c.txt": "c\n"})

    def judged(self):
        """ISSUES를 막 받은 상태. 뒤 실행은 아직 끝나지 않았을 수 있다"""
        self.answer("ISSUES")
        self.reported("--bg", "[완료] V-03 x")
        self.within_sent("t9", "V-03 커밋 %s 독립 검증 ISSUES" % self.head[:12])

    def fixed(self):
        """지적을 고쳐 커밋하고 다시 보내 [완료]가 간 SHA"""
        self.judged()
        head = self.commit(self.work, {"c.txt": "c\nc2\n"})
        self.answer("PASS")
        self.reported("--bg", "[완료] V-03 고침")
        self.within_sent("t9", "[완료] V-03 고침")
        self.background_done()
        return head

    def over_the_limit(self):
        """두 번 판정받아 횟수가 차고, 다른 작업도 배정받아 판정받은 뒤 다시 고친 상태"""
        self.settings(HERDR_VERIFY_MAX_ROUNDS="2")
        self.fixed()
        next_second()
        self.other_work("V-20", {"k.txt": "k\n"})
        self.commit(self.work, {"c.txt": "c\nc2\nc3\n"})

    def test_project_guides(self):
        """프로젝트 지침(instructions.md·verifier.md)은 검증받는 저장소의 메인 체크아웃 파일을 넘기고 실행기 쪽 사본은 넘기지 않음"""
        for folder in self.repo, self.project:
            for name in "verifier.md", "instructions.md":
                (folder / ".agents/project").mkdir(parents=True, exist_ok=True)
                (folder / ".agents/project" / name).write_text("- %s\n" % folder, encoding="utf-8")
        self.judged()
        for title, name in ("프로젝트 검증 지침", "verifier.md"), ("프로젝트 공통 지침", "instructions.md"):
            (line,) = [line for line in self.prompt().splitlines() if title in line]
            self.assertIn("%s/.agents/project/%s " % (self.repo, name), line)
        self.assertNotIn("%s/.agents/project/" % self.project, self.prompt())

    def test_issues(self):
        """ISSUES면 [완료]를 보내지 않고 작성 세션에 [판정]과 기록"""
        self.judged()
        self.told_in(0, "[판정] V-03")
        self.background_done()
        (told,) = self.sent("t13")
        self.assertTrue(told.startswith("[판정] V-03 ISSUES %s %s " % (self.head[:12], self.record("V-03", self.head))), told)
        self.assert_sent("t9", "[진행] V-03 커밋 %s 독립 검증 ISSUES, 작성 세션이 고치는 중" % self.head[:12])
        self.assertEqual(self.sent("t9", "[완료] V-03"), [])

    def test_sent_again(self):
        """ISSUES 받은 패치는 다시 보내도 막음"""
        self.judged()
        self.hc_log.write_text("")
        code, out, err = self.report("[완료] V-03 x", cwd=self.work)
        self.by_then("이미 뒤에서 돌고 있어" not in out, "판정을 알린 뒤 실행이 끝남")
        self.assertEqual(code, 1, out + err)
        self.assertIn("독립 검증 ISSUES였다", err)
        self.background_done()
        self.assert_not_sent("V-03")

    def test_only_the_fix(self):
        """고친 커밋은 앞 기록을 받아 지적 항목과 고친 부분만 다시 봄"""
        head = self.fixed()
        self.assertIn("[다시 검증] 같은 작업의 앞 판정은 ISSUES(%s)" % self.head[:12], self.prompt())
        self.assertIn("git diff %s %s\n" % (self.head, head), self.prompt())
        self.assertIn("앞 판정 기록(%s)" % self.record("V-03", self.head), self.prompt())
        self.assertIn("\n판정: ISSUES\n", self.prompt())

    def test_passed_after_fix(self):
        """다시 받은 PASS로 [완료]"""
        head = self.fixed()
        self.assert_sent("t9", "[완료] V-03 고침 · 검사 PASS %s · 독립 검증 PASS %s %s" % (head, head[:12], self.record("V-03", head, 2)))

    def test_too_many_rounds(self):
        """같은 [배정]의 검증 횟수를 넘으면 거부하고 [차단]을 안내"""
        self.over_the_limit()
        before = self.verifications()
        code, out, err = self.verify("V-03")
        self.assertEqual(code, 5, out + err)
        self.assertIn("검증 횟수 초과(2/2)", out)
        self.assertIn("[차단]", out)
        self.assertEqual(self.verifications(), before)

    def test_new_assignment(self):
        """새 [배정]은 횟수를 새로 셈"""
        self.over_the_limit()
        next_second()
        self.assign("V-03", self.work)
        code, out, err = self.verify("V-03")
        self.assertEqual(code, 0, out + err)
        self.assertIn("· 1회째", out)

    def test_failed_check(self):
        """검사 FAIL이어도 검증은 끝까지 돌아 판정을 남기고 작성 세션에만 알림"""
        head = self.assigned("V-04", {"broken.txt": ""})
        self.answer("SLOW")
        self.reported("--bg", "[완료] V-04 x")
        self.within_sent("t9", "V-04 커밋 %s 검사 FAIL" % head[:12])
        self.within_sent("t13", "[판정] V-04")
        self.background_done()
        self.assertEqual([row[7] for row in self.verdicts("V-04")], ["PASS"])
        self.assertEqual(len(self.sent("t13", "[판정] V-04 PASS %s %s" % (head, self.record("V-04", head)))), 1)
        self.assertEqual([text.split(" · ")[0].split(", ")[0][:len("[진행] V-04 커밋 ") + 12 + len(" 검사")] for text in self.sent("t9", "V-04")],
                         ["[진행] V-04 커밋 %s 검사" % head[:12]] * 2)  # 시작과 검사 FAIL뿐이다


if __name__ == "__main__":
    unittest.main()
