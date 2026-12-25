"""설치된 herdr-report가 내장 Agent로 검증하는 작업의 [완료]를 판정 없이는 거절하고, herdr-verify가 받은 판정을 바르게 알리는지 확인한다.

실행: python3 -B tests/test_verify_agent_gate.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed
from installed_project import read

setUpModule = installed.setUpModule


class ReportCase(installed.AgentCase):
    """이 역할의 다른 작업들이 앞서 내장 Agent로 받은 판정·ERROR와 그 요청, 그 뒤에 보낸 [완료]의 검사 기록이 남아 있다"""

    def setUp(self):
        super().setUp()
        self.agents_before()
        self.agent_misled("V-61", "toolu_61c")
        self.checked = self.ledger("checks")

    def passed_before(self):
        """V-62가 앞서 배정받아 내장 Agent의 PASS를 받고 뒤에서 [완료]를 보냈다"""
        self.assigned("V-62", {"ag3.txt": "ag3\n"})
        self.finished()
        self.checked = self.ledger("checks")

    def finished(self):
        """V-62가 내장 Agent의 PASS를 받고 --bg로 보낸 [완료]가 검사를 거쳐 전해졌다. 요청 ID를 낸다"""
        rid = self.agent_judged("V-62", "toolu_62", "판정: PASS")
        self.reported("--bg", "[완료] V-62 x")
        self.within_sent("t9", "[완료] V-62 x")
        self.background_done()
        return rid

    def issues_found(self):
        """V-63이 배정받아 커밋한 패치가 내장 Agent의 ISSUES를 받았다. (그 커밋, 기록 경로)를 낸다"""
        head = self.assigned("V-63", {"ag4.txt": "ag4\n"})
        rid = self.agent_judged("V-63", "toolu_63", "지적: 저장 뒤 다시 읽히지 않는다\n판정: ISSUES")
        return head, self.request(rid)["record"]

    def moved_record(self):
        """V-63의 같은 판정이 공백 든 경로의 기록으로 한 줄 더 적혔다. 그 경로를 낸다"""
        spaced = self.write("rec dir/V-63 기록.md", "")
        row = self.verdicts("V-63")[-1]
        row[8:10] = str(spaced), "codex"
        with open(str(self.handoff / "verdicts.tsv"), "a", encoding="utf-8") as table:
            table.write("\t".join(row) + "\n")
        return spaced

    def assert_refused_twice(self, task, code, text):
        """[완료]를 전경과 --bg로 보내면 둘 다 그 끝 코드로 끝나며 그 글로 까닭을 알린다"""
        for flags in (), ("--bg",):
            done, out, err = self.report(*flags, "[완료] %s x" % task, cwd=self.work)
            self.assertEqual(done, code, out + err)
            self.assertIn(text, out + err)

    def assert_nothing_started(self, task, head):
        """1초 뒤 보낸 것도, 뒤에 남은 프로세스와 그 커밋의 실행 기록도, 그 작업의 요청도 없다"""
        self.give(1, lambda: False)
        self.assertEqual(read(self.hc_log), "")
        self.assertEqual(self.background(), [])
        self.assertEqual(list(self.handoff.glob(".*%s*" % head[:12])), [])
        self.assertEqual(self.ledger("checks"), self.checked)
        self.assertEqual(self.request_ids(task), [])


class NoVerdictTest(ReportCase):
    """배정받아 커밋한 V-62의 이 패치는 판정이 없다"""

    def setUp(self):
        super().setUp()
        self.head = self.assigned("V-62", {"ag3.txt": "ag3\n"})
        self.before = self.verifications()
        self.hc_log.write_text("")

    def test_refused(self):
        """[관문] 판정 없는 [완료]는 전경·--bg 모두 검사·검증을 시작하지 않고 herdr-verify 안내와 끝 코드 3(send 0, 남은 프로세스·요청 0)"""
        self.assert_refused_twice("V-62", 3, "herdr-verify V-62")
        self.assert_nothing_started("V-62", self.head)
        self.assertEqual(self.verifications(), self.before)

    def test_passed(self):
        """[관문] 판정 PASS 뒤 다시 보내면 검사를 거쳐 판정을 붙인 [완료]를 보냄(검증 요청 send 0)"""
        self.assert_refused_twice("V-62", 3, "herdr-verify V-62")
        rid = self.finished()
        self.assert_not_sent("검증 요청")
        self.assertEqual(self.verifications(), self.before)
        self.assertEqual(len(self.sent("t9", "[완료]")), 1)
        self.assert_sent("t9", "[완료] V-62 x · 독립 검증 PASS %s %s · 검사 PASS %s" % (self.head[:12], self.request(rid)["record"], self.head))


class IssuesTest(ReportCase):
    """배정받아 커밋한 V-63의 이 패치는 ISSUES를 받았다"""

    def setUp(self):
        super().setUp()
        self.passed_before()
        self.head, self.record_path = self.issues_found()
        self.hc_log.write_text("")

    def judged_in_background(self):
        """--bg로 떼어 놓은 자식이 그 커밋을 검증하러 왔다가 이미 있는 ISSUES로 끝났다. 이 세션이 받은 글 하나를 낸다"""
        self.hc_log.write_text("")
        code, out, err = self.verify("--sha", self.head, "V-63", HERDR_VERIFY_DETACHED="1", HERDR_VERIFY_NOTIFY="1")
        self.assertEqual(code, 1, out + err)
        (told,) = self.sent("t13")
        return told

    def test_refused(self):
        """[관문] ISSUES 판정 뒤에는 판정·기록을 안내하고 [완료]를 보내지 않음(전경·--bg)"""
        self.assert_refused_twice("V-63", 1, "독립 검증 ISSUES였다(기록 %s)" % self.record_path)
        self.assert_not_sent("[완료] V-63")

    def test_told(self):
        """[S-K] 뒤 실행(--bg 자식)이 잠금을 쥔 뒤 이미 기록된 판정을 만나면 그 판정을 이 세션에 알림"""
        told = self.judged_in_background()
        self.assertTrue(told.startswith("[판정] V-63 ISSUES %s %s — " % (self.head[:12], self.record_path)), told)

    def test_spaces_in_path(self):
        """[S-K] 기록 경로에 공백이 있어도 알림의 기록 경로가 --status의 경로 전체와 같음"""
        spaced = self.moved_record()
        told = self.judged_in_background()
        self.assertEqual(self.verify("--status", "V-63"), (0, "ISSUES %s %s\n" % (self.head, spaced), ""))
        self.assertTrue(told.startswith("[판정] V-63 ISSUES %s %s — " % (self.head[:12], spaced)), told)


class LightWorkTest(ReportCase):
    def test_refused(self):
        """[관문] 경량 배정도 판정이 없으면 경량 검사보다 먼저 거절(전경·--bg 끝 코드 3, 경량 검사 미실행, send 0)"""
        self.passed_before()
        self.issues_found()
        self.moved_record()
        self.work, checked = self.worktree("v80"), self.tmp / "light.log"
        self.take("V-80 등급: 경량 — 문구\n수용 기준: x\nworktree: %s\n독립 검증: x" % self.work)
        self.settings(HERDR_CHECK_FILE_CMD='"echo light >>%s"' % checked)
        head = self.commit(self.work, {"l80.txt": "l80\n"})
        self.hc_log.write_text("")
        self.assert_refused_twice("V-80", 3, "herdr-verify V-80")
        self.assertFalse(checked.exists())
        self.assert_nothing_started("V-80", head)


if __name__ == "__main__":
    unittest.main()
