"""설치된 herdr-report가 경량 작업에서 독립 검증을 받을 때와 받지 않을 때를 가르는지 확인한다(HERDR_VERIFY_CODE=1).

실행: python3 -B tests/test_verify_light_work.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed

setUpModule = installed.setUpModule

NOT_CHECKED = "가벼운 검사 미설정(경량, HERDR_CHECK_FILE_CMD 없음)"


class LightWorkTest(installed.VerifyCase):
    def setUp(self):
        super().setUp()
        self.earlier_work()
        self.settings(HERDR_VERIFY_CODE="1")

    def light(self, task, files, verify=""):
        """경량으로 배정받은 작업의 커밋"""
        self.work = self.worktree(task.replace("-", "").lower())
        self.turn("start", '<hc from="t1">[배정] %s 등급: 경량 — 문구\n수용 기준: 문구가 바뀐다%s' % (task, verify))
        return self.commit(self.work, files)

    def with_line(self, task, files):
        """`독립 검증:` 줄이 있는 경량 작업의 커밋"""
        return self.light(task, files, "\n독립 검증: 문구")

    def assert_verified_first(self, task, head):
        """보고하면 [완료]를 보내지 않고 검사와 독립 검증을 뒤에서 돌린다"""
        self.reported("[완료] %s x" % task)
        progress = self.just_started()
        self.assertTrue(progress.startswith("[진행] %s 커밋 %s 검사·독립 검증 중(뒤에서)" % (task, head[:12])), progress)
        self.within_started(0)

    def assert_sent_at_once(self, task):
        """보고하면 검증 없이 곧바로 [완료]가 간다"""
        self.reported("[완료] %s x" % task)
        self.assert_sent("t9", "[완료] %s x · %s" % (task, NOT_CHECKED))
        self.background_done()
        self.assert_not_sent("독립 검증")
        self.assertEqual(self.verifications(), 0)

    def test_verify_line(self):
        """독립 검증 줄이 있는 경량은 코드를 바꾸면 판정 없이 [완료]를 보내지 않음"""
        self.assert_verified_first("V-20", self.with_line("V-20", {"k.txt": "k\n"}))

    def test_verify_line_passed(self):
        """뒤에서 받은 판정을 붙여 [완료]를 보냄"""
        head = self.with_line("V-20", {"k.txt": "k\n"})
        self.reported("[완료] V-20 x")
        self.within_sent("t9", "[완료] V-20 x")
        self.background_done()
        self.assertEqual(len(self.sent("t9", "[완료]")), 1)  # 판정을 붙이지 않은 [완료]가 먼저 가지 않았다
        self.assert_sent("t9", "[완료] V-20 x · 검사 PASS %s · 독립 검증 PASS %s %s" % (head, head[:12], self.record("V-20", head)))

    def test_verified_before(self):
        """판정을 미리 받은 경량은 가벼운 검사와 판정을 붙여 곧바로 보냄"""
        head = self.with_line("V-21", {"l.txt": "l\n"})
        code, out, err = self.verify("V-21")
        self.assertEqual(code, 0, out + err)
        self.hc_log.write_text("")
        self.reported("[완료] V-21 x")
        self.assert_sent("t9", "[완료] V-21 x · %s · 독립 검증 PASS %s %s" % (NOT_CHECKED, head[:12], self.record("V-21", head)))

    def test_document(self):
        """문서만 바꾼 경량은 검증 없이 곧바로 보냄"""
        self.light("V-22", {"docs/n.md": "n\n"})
        self.assert_sent_at_once("V-22")

    def test_small_code(self):
        """경량 기준 안의 경량은 코드를 바꿔도 자동 검증 없이 곧바로 보냄"""
        self.light("V-23", {"v23.txt": "v23\n"})
        self.assert_sent_at_once("V-23")

    def test_denied_path(self):
        """경량 기준을 넘은 경량은 코드 변경이면 판정을 받음"""
        self.settings(HERDR_LIGHT_DENY_PATHS='"secret/*"')
        self.assert_verified_first("V-24", self.light("V-24", {"secret/s.txt": "s\n"}))

    def test_too_many_lines(self):
        """바뀐 줄이 경량 상한을 넘은 경량은 코드 변경이면 판정을 받음"""
        self.settings(HERDR_LIGHT_MAX_LINES="1")
        self.assert_verified_first("V-28", self.light("V-28", {"v28.txt": "a\nb\n"}))


if __name__ == "__main__":
    unittest.main()
