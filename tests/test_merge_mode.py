"""설치된 herdr-report와 role-guard hook이 병합 방식(HERDR_MERGE_MODE: auto·approve·user)이 받지 않는 병합 보고와 지시를 막는지 확인한다.

실행: python3 -B tests/test_merge_mode.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import shutil
import time
import unittest

import installed_project as installed
from installed_project import ROOT, fake_hc, git, lines, read, wait_until

setUpModule = installed.setUpModule

LIGHT = '<hc from="t1">[배정] %s 등급: 경량 — 문구\n수용 기준: 문구가 바뀐다'
NOT_VERIFIED = "독립 검증 PASS가 없다"


class MergeCase(installed.CheckCase):
    """원격 저장소가 있는 repo와, 검사를 통과한 커밋이 하나 있는 작업 worktree(폴더 work, 브랜치 mm1). mm1은 아직 원격에 올리지 않았다"""

    def setUp(self):
        super().setUp()
        fake_hc(self.tmp / "stub", self.hc_log, "hc-commander")
        self.settings(HERDR_CHECK_CMD='"echo run >>../check.log"')
        git(self.tmp, "init", "-q", "--bare", str(self.tmp / "remote.git"))
        git(self.repo, "remote", "add", "origin", str(self.tmp / "remote.git"))
        git(self.repo, "push", "-q", "origin", "main")
        self.work = self.repo.parent / "work"
        git(self.repo, "worktree", "add", "-q", str(self.work), "-b", "mm1")
        self.head = self.commit(self.work, {"a.txt": "a\n"})
        self.assert_checked()

    def assert_checked(self):
        code, out, err = self.check(cwd=self.work)
        self.assertEqual(code, 0, out + err)

    def merge_mode(self, value):
        self.settings(HERDR_MERGE_MODE=value)

    def push(self):
        git(self.work, "push", "-q", "-u", "origin", "mm1")

    def second_commit(self):
        """검사를 통과한 커밋을 하나 더 얹어 원격에 올린다"""
        self.head = self.commit(self.work, {"c.txt": "c\n"})
        self.push()
        self.assert_checked()

    def merge(self):
        git(self.repo, "merge", "-q", "--ff-only", "mm1")

    def delivered(self, message, cwd=None):
        code, _, err = self.report(message, cwd=cwd or self.work)
        self.assertEqual(code, 0, err)

    def refused(self, code, reason, message, cwd=None):
        """까닭을 알리고 그 끝 코드로 막으며, 어느 터미널로도 아무것도 보내지 않는다"""
        self.hc_log.write_text("")
        found, out, err = self.report(message, cwd=cwd or self.work)
        self.assertEqual((found, out), (code, ""), err)
        self.assertIn(reason, err)
        self.background_done()
        self.assert_not_sent("send ")


class SettingTest(unittest.TestCase):
    """설정 칸"""

    def test_empty_by_default(self):
        """병합 방식 설정 칸이 있고 기본은 비움(auto)"""
        for env in ROOT / "templates/harness.env", installed.project / ".agents/harness.env":
            self.assertEqual([line for line in lines(env) if line.startswith("HERDR_MERGE_MODE=")], ["HERDR_MERGE_MODE="], env)


class AutoTest(MergeCase):
    """방식을 정하지 않았거나 잘못 적은 프로젝트"""

    def test_unknown_mode(self):
        """모르는 병합 방식이면 [병합대기]·[병합완료]를 보내지 않음(끝 코드 2)"""
        self.merge_mode("usr")
        self.refused(2, "HERDR_MERGE_MODE=usr", "[병합대기] M-01 mm1 x")
        self.merge()
        self.refused(2, "HERDR_MERGE_MODE=usr", "[병합완료] M-01 %s x" % self.head[:12], self.repo)

    def test_waiting_in_auto(self):
        """auto(빈 값)에서는 [병합대기]를 받지 않음(끝 코드 2)"""
        self.merge_mode("")
        self.refused(2, "[병합완료]", "[병합대기] M-01 mm1 x")


class UserTest(MergeCase):
    """user: 병합은 사용자가 하고 워커는 올린 브랜치를 [병합대기]로 넘긴다"""

    def setUp(self):
        super().setUp()
        self.merge_mode("user")

    def test_merged(self):
        """user에서는 워커의 [병합완료]를 받지 않음(끝 코드 2)"""
        self.merge()
        self.refused(2, "[병합대기]", "[병합완료] M-01 %s x" % self.head[:12], self.repo)

    def test_done_on_main(self):
        """user에서는 메인 체크아웃(기본 브랜치)의 [완료]를 받지 않음"""
        self.commit(self.repo, {"b.txt": "b\n"})
        self.refused(2, "작업 브랜치", "[완료] M-02 x", self.repo)

    def test_not_pushed(self):
        """user: 원격에 올리지 않은 브랜치는 [병합대기]를 보내지 않음"""
        self.refused(1, "git push -u origin mm1", "[병합대기] M-01 mm1 x")

    def test_pushed(self):
        """user: 올린 브랜치의 [병합대기]는 그 SHA의 전체 검사 PASS를 붙여 보냄"""
        self.push()
        self.delivered("[병합대기] M-01 mm1 x")
        self.assert_sent("t9", "[병합대기] M-01 mm1 x · 검사 PASS " + self.head)

    def test_no_record(self):
        """user: 검사 기록이 없는 SHA는 사용자에게 넘기기 전에 전체 검사를 뒤에서 돌리고 PASS면 [병합대기]"""
        with open(str(self.handoff / "checks.tsv"), "a", encoding="utf-8") as ledger:  # 예상은 1초 이상 걸린 지난 PASS로 만든다
            ledger.write("1794189600\tx\tworker-9\t\t%s\tPASS\t61\t0\n" % ("0" * 40))

        self.head = self.commit(self.work, {"c.txt": "c\n"})
        self.push()
        home, before = self.tmp / "home", self.tmp / "home-before"
        shutil.copytree(str(home), str(before), symlinks=True)

        def in_time():
            """보고가 돌아온 뒤 20초 안에 간다. 늦게 갔으면 기계가 느린 순간일 수 있어, 검사용 worktree도 기록도 없던 처음 상태로 되돌려 다시 본다"""
            self.hc_log.write_text("")
            self.delivered("[병합대기] M-03 mm1 y")
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if self.sent("t9", "[병합대기] M-03"):
                    return True
                time.sleep(0.05)
            self.background_done()
            self.assertTrue(self.sent("t9", "[병합대기] M-03"), read(self.hc_log))
            shutil.rmtree(str(home))
            shutil.copytree(str(before), str(home), symlinks=True)
            git(self.repo, "worktree", "prune")
            return False
        wait_until("20초 안에 [병합대기]가 감", in_time)
        self.background_done()
        self.assert_sent("t9", "[병합대기] M-03 mm1 y · 검사 PASS " + self.head)
        (progress,) = self.sent("t9", "[진행] M-03 커밋 %s 검사 중(뒤에서)" % self.head[:12])
        self.assertIn("예상 최대 2m(지난 PASS ", progress)
        self.assertEqual(git(self.work, "status", "--porcelain"), "")  # 뒤 검사가 남긴 것이 있으면 다음 보고가 막힌다
        self.assertEqual(self.check_state("--status-of", self.head), "PASS " + self.head)

    def test_light_work(self):
        """user: 경량 기준 안의 경량 코드 변경은 독립 검증 없이 [병합대기]"""
        self.second_commit()
        self.settings(HERDR_VERIFY_CODE="1")
        self.turn("start", LIGHT % "M-04")
        self.delivered("[병합대기] M-04 mm1 z")
        self.assert_sent("t9", "[병합대기] M-04 mm1 z · 검사 PASS " + self.head)

    def test_not_verified(self):
        """user: 일반 작업의 코드 변경은 독립 검증 PASS 없이 [병합대기]를 보내지 않음"""
        self.second_commit()
        self.settings(HERDR_VERIFY_CODE="1")
        self.turn("start", LIGHT % "M-04")
        self.refused(1, NOT_VERIFIED, "[병합대기] M-05 mm1 z")

    def test_light_work_too_big(self):
        """user: 바뀐 줄이 경량 상한을 넘은 경량은 독립 검증 PASS 없이 [병합대기]를 보내지 않음"""
        self.second_commit()
        self.settings(HERDR_VERIFY_CODE="1", HERDR_LIGHT_MAX_LINES="1")
        for task in "M-04", "M-06":
            self.turn("start", LIGHT % task)
        self.assertEqual([row[4:7] for row in self.ledger("received")[1:]], [["배정", "M-04", "경량"], ["배정", "M-06", "경량"]])
        self.refused(1, NOT_VERIFIED, "[병합대기] M-06 mm1 z")

    def test_orchestrator_tells_the_user(self):
        """Orchestrator가 Commander에 보낸 [병합대기]는 사용자에게도 알림"""
        for name in "herdr", "notify-send":
            self.write("stub/" + name, "#!/bin/sh\nexit 0\n").chmod(0o755)
        pushed = self.tmp / "push.log"
        self.settings(HERDR_NOTIFY_CMD="'printf \"%%s\\n\" \"$HERDR_NOTIFY_TITLE\" >>%s'" % pushed)
        message = "[병합대기] M-01 PR mm1, 사용자 병합 필요"
        code, _, err = self.report(message, cwd=self.repo, HERDR_ROLE="orchestrator", HERDR_TESTING=0, HERDR_NOTIFY=1)
        self.assertEqual(code, 0, err)
        self.assertEqual([text.startswith(message + " (orchestrator ") for text in self.sent("t7")], [True])
        self.assertEqual(read(pushed), "[demo] [병합대기]\n")


class ApproveTest(MergeCase):
    """approve: 사용자 승인 근거가 적힌 [병합]을 받은 워커만 병합을 보고한다. mm1은 기본 브랜치에 들어갔고, 처음 받은 [병합]에는 승인 줄이 없다"""

    def setUp(self):
        super().setUp()
        self.second_commit()
        self.merge_mode("approve")
        for task in "M-04", "M-06":
            self.turn("start", LIGHT % task)
        self.merge()
        self.turn("start", "[병합] M-01 순서 1")

    def approve(self):
        self.turn("start", "[병합] M-01 순서 1\n승인: 사용자 12-03 10:00 Commander 전달")

    def test_not_approved(self):
        """approve: 받은 [병합]에 승인 줄이 없으면 [병합완료]를 보내지 않음"""
        self.refused(2, '"승인:"', "[병합완료] M-01 %s x" % self.head[:12], self.repo)

    def test_approved(self):
        """approve: 승인 줄이 있는 [병합] 뒤의 [병합완료]는 보냄"""
        self.approve()
        message = "[병합완료] M-01 %s x" % self.head[:12]
        self.delivered(message, self.repo)
        self.assert_sent("t9", "%s · 검사 PASS %s" % (message, self.head))

    def test_comma_after_task(self):
        """approve: 작업 ID 뒤 쉼표가 붙어도 같은 작업의 승인 줄을 찾음"""
        self.approve()
        message = "[병합완료] M-01, %s x" % self.head[:12]
        self.delivered(message, self.repo)
        self.assert_sent("t9", "%s · 검사 PASS %s" % (message, self.head))

    def test_done_on_main(self):
        """approve: 메인 체크아웃(기본 브랜치)의 [완료]는 받지 않음(승인 없이 들어감)"""
        self.approve()
        self.commit(self.repo, {"d.txt": "d\n"})
        self.refused(2, "작업 브랜치", "[완료] M-04 x", self.repo)

    def test_unset_variable_in_settings(self):
        """harness.env에 정의 안 된 변수가 앞에 있어도 user를 auto로 잘못 읽지 않음"""
        self.approve()
        self.merge_mode("user")
        env = self.project / ".agents/harness.env"
        env.write_text('MM_X="${MM_UNSET_X}"\n' + read(env), encoding="utf-8")
        self.refused(2, "[병합대기]", "[병합완료] M-01 %s x" % self.head[:12], self.repo)


class RoleBoundaryTest(installed.CheckCase):
    """병합 방식에 따라 달라지는 Orchestrator의 역할 경계(role-guard)"""
    ROLE = "orchestrator"
    COMMIT_STATE = "git add docs/status/work-plan.md && git commit -q -m s"
    ORDER = 'hc send t1 "[병합] A-01 순서 1"'

    def guard(self, command):
        return self.hook("role-guard.py", {"tool_name": "Bash", "cwd": str(self.project), "tool_input": {"command": command}})

    def passes(self, command):
        self.assertEqual(self.guard(command), (0, "", ""), command)

    def blocks(self, command, reason):
        code, out, err = self.guard(command)
        self.assertEqual((code, out), (2, ""), (command, err))
        self.assertTrue(err.startswith("role-guard: " + reason), err)

    def test_auto(self):
        """역할 경계 auto: 상태판 커밋과 [병합] 지시는 통과"""
        self.settings(HERDR_MERGE_MODE="")
        self.passes(self.COMMIT_STATE)
        self.passes(self.ORDER)

    def test_approve(self):
        """역할 경계 approve: 승인 줄 없는 [병합] 지시를 막고, 있으면 통과"""
        self.settings(HERDR_MERGE_MODE="approve")
        self.blocks(self.ORDER, "병합 방식이 approve")
        self.passes('hc send t1 "[병합] A-01 순서 1 승인: 사용자 12-03 10:00"')

    def test_approve_other_messages(self):
        """역할 경계 approve: [병합]으로 시작하지 않는 메시지는 통과, 읽을 수 없는 메시지(변수·명령 치환)의 hc send는 막음"""
        self.settings(HERDR_MERGE_MODE="approve")
        self.passes('hc send w1 "[진행] [병합]은 내일"')
        self.blocks('m="[병합] A-01"; hc send w1 "$m"', "병합 방식이 approve")
        self.blocks('hc send w1 "$(cat f)"', "병합 방식이 approve")

    def test_user(self):
        """역할 경계 user: 상태판도 커밋하지 않음([병합] 지시는 통과)"""
        self.settings(HERDR_MERGE_MODE="user")
        self.blocks(self.COMMIT_STATE, "병합 방식이 user")
        self.passes(self.ORDER)

    def test_user_not_a_commit(self):
        """역할 경계 user: 커밋이 아닌 git 명령과 메시지 안의 'git commit' 글은 통과"""
        self.settings(HERDR_MERGE_MODE="user")
        self.passes("git log --grep commit -3")
        self.passes('hc send w1 "[배정] A-01 git commit 후 보고"')

    def test_unknown_mode(self):
        """역할 경계: 모르는 병합 방식이면 커밋과 [병합] 지시를 막음"""
        self.settings(HERDR_MERGE_MODE="bogus")
        self.blocks("git commit -q -m s", "harness.env의 HERDR_MERGE_MODE가 모르는 값")
        self.blocks('hc send t1 "[병합] A-01"', "harness.env의 HERDR_MERGE_MODE가 모르는 값")


if __name__ == "__main__":
    unittest.main()
