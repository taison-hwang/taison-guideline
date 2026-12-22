"""설치된 herdr-report가 경량 작업을 바뀐 파일만 검사해 보내고, 경량 기준을 넘으면 전체 검사로 돌리는지 확인한다.

실행: python3 -B tests/test_light_work.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed
from installed_project import git, lines, wait_until

setUpModule = installed.setUpModule


class LightWorkTest(installed.CheckCase):
    """경량 작업. 전체 검사는 작업 트리의 윗폴더에 full.log를 남기고 t.txt가 있으면 실패한다. 빠른 검사는 BAD가 든 파일에서 실패한다"""
    ROLE, TERMINAL = "worker-5", "t55"
    CACHE = "cache"

    def setUp(self):
        super().setUp()
        self.settings(HERDR_CHECK_CMD='"echo full >>../full.log; test ! -e t.txt"', HERDR_CHECK_FILE_CMD='"! grep -n BAD {files}"',
                      HERDR_LIGHT_MAX_LINES="5", HERDR_LIGHT_DENY_PATHS='"secret/*"')
        self.full_log = self.repo.parent / "full.log"
        for task in "L-01", "L-02", "L-03":
            self.turn("start", '<hc from="t1">[배정] %s 등급: 경량 — 문구' % task)
        self.turn("start", "[배정] L-09 — 계산 로직")

    def done(self, task, work, files):
        """그 파일을 커밋해 [완료]를 보내고 SHA를 낸다"""
        head = self.commit(work, files)
        code, _, err = self.report("[완료] %s x" % task, cwd=work)
        self.assertEqual(code, 0, err)
        return head

    def refused(self):
        """바뀐 파일 검사가 실패해 [완료]가 막힌 L-01의 (worktree, SHA, 까닭)"""
        work = self.worktree("l1")
        head = self.commit(work, {"b.txt": "BAD\n"})
        code, _, err = self.report("[완료] L-01 x", cwd=work)
        self.assertEqual(code, 1)
        return work, head, err

    def light_pass(self):
        """막힌 뒤 고쳐 바뀐 파일 검사만 거친 L-01의 worktree와 SHA"""
        work, _, _ = self.refused()
        return work, self.done("L-01", work, {"b.txt": None, "t.txt": "ok\n"})

    def test_settings(self):
        """harness.env에 경량 설정 칸"""
        names = [line.split("=")[0] for line in lines(installed.project / ".agents/harness.env")]
        self.assertIn("HERDR_LIGHT_MAX_LINES", names)
        self.assertIn("HERDR_LIGHT_DENY_PATHS", names)

    def test_grade(self):
        """[배정]의 등급을 기록(없으면 일반)"""
        self.assertEqual([[row[2], *row[4:7]] for row in self.ledger("received")[1:]],
                         [["worker-5", "배정", task, "경량"] for task in ("L-01", "L-02", "L-03")] + [["worker-5", "배정", "L-09", "일반"]])

    def test_bad_file(self):
        """경량 [완료]: 바뀐 파일 검사가 실패하면 막음"""
        work, head, err = self.refused()
        self.assertIn("경량 검사가 실패해", err)
        self.assert_not_sent("L-01")
        self.assertEqual(self.check_state(cwd=work), "FAIL " + head)

    def test_changed_files_only(self):
        """경량 [완료]: 바뀐 파일만 검사하고 가벼운 검사 PASS를 붙임"""
        work, head = self.light_pass()
        self.assert_sent("t9", "[완료] L-01 x · 가벼운 검사 PASS %s(경량)" % head)
        self.assertFalse(self.full_log.exists())
        self.assertEqual(self.check_state(cwd=work), "LIGHT " + head)

    def test_recorded_as_light(self):
        """경량 검사도 흐름 기록에 LIGHT로 남김"""
        _, head = self.light_pass()
        self.assertEqual([row[4:6] for row in self.ledger("checks")[2:]], [[head, "LIGHT"]])

    def test_too_many_lines(self):
        """경량이라도 바뀐 줄이 상한을 넘으면 전체 검사"""
        head = self.done("L-02", self.worktree("l2"), {"big.txt": "x\n" * 10})
        self.assert_sent("t9", "[완료] L-02 x · 경량 기준 초과(바뀐 줄 10줄 > HERDR_LIGHT_MAX_LINES 5) · 검사 PASS " + head)
        self.assertTrue(self.full_log.exists())

    def test_denied_path(self):
        """경량이라도 금지 경로를 바꾸면 전체 검사"""
        head = self.done("L-03", self.worktree("l3"), {"secret/k.txt": "k\n"})
        self.assert_sent("t9", "[완료] L-03 x · 경량 기준 초과(경량 금지 경로 secret/k.txt(secret/*)) · 검사 PASS " + head)
        self.assertTrue(self.full_log.exists())

    def test_normal_work(self):
        """일반 작업은 작아도 전체 검사"""
        head = self.done("L-09", self.worktree("l9"), {"n.txt": "n\n"})
        self.assert_sent("t9", "[완료] L-09 x · 검사 PASS " + head)
        self.assert_not_sent("가벼운")
        self.assertTrue(self.full_log.exists())

    def merge(self):
        """L-01을 기본 브랜치에 넣고 [병합완료]를 보낸다. 가장 늦은 검사 기록은 다른 커밋의 전체 검사 PASS다. 병합한 SHA를 낸다"""
        _, head = self.light_pass()
        self.done("L-09", self.worktree("l9"), {"n.txt": "n\n"})
        git(self.repo, "merge", "-q", "--ff-only", "l1")
        code, _, err = self.report("[병합완료] L-01 %s x" % head[:12])
        self.assertEqual(code, 0, err)
        return head

    def test_merged(self):
        """경량 [병합완료]는 전체 검사를 기다리지 않고 보냄"""
        head = self.merge()
        self.assert_sent("t9", "[병합완료] L-01 %s x · 가벼운 검사 PASS %s(경량) · 전체 검사는 뒤에서" % (head[:12], head))

    def test_failure_after_merge(self):
        """병합 뒤 전체 검사가 실패하면 Orchestrator에 알림"""
        notice = "[진행] L-01 병합 뒤 전체 검사 FAIL " + self.merge()[:12]
        wait_until("병합 뒤 전체 검사의 결과를 알림", lambda: self.sent("t9", "L-01 병합 뒤 전체 검사 FAIL"))
        self.background_done()
        self.assertEqual([text.startswith(notice) for text in self.sent("t9", "병합 뒤 전체 검사")], [True])

    def test_light_is_not_a_full_pass(self):
        """경량 기록은 전체 검사 PASS가 아님(전체 검사를 부르면 돈다)"""
        work, _ = self.light_pass()
        code, _, err = self.check(cwd=work)
        self.assertEqual(code, 1, err)
        self.assertTrue(self.full_log.exists())


if __name__ == "__main__":
    unittest.main()
