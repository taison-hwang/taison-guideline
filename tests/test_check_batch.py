"""설치된 herdr-check·herdr-report가 작업마다는 좁은 검사만 돌고, 합친 검사 묶음에서 전체 검사를 한 번 돌리는지 확인한다.

실행: python3 -B tests/test_check_batch.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import time
import unittest

import installed_project as installed
from installed_project import git, lines, read, wait_until
from test_check_tiers import TierCase
from test_flow_report import CHECK_ROWS, CHECKS, FlowCase, ledger

setUpModule = installed.setUpModule

# 받은 것을 narrow.log에 적고, 옆의 result 파일을 결과 파일로 옮긴 뒤 code에 적힌 끝 코드로 끝난다
NARROW = '''#!/usr/bin/env bash
here=$(dirname "$0")
printf '%s\\n' "$HERDR_SCOPE_BASE" "$@" >>"$here/narrow.log"
basename "$0" .sh >>"$here/run.log"
[ ! -e "$here/result" ] || cat "$here/result" >"$HERDR_SCOPE_RESULT"
exit "$(cat "$here/code" 2>/dev/null || echo 0)"
'''


def head_of(folder):
    return git(folder, "rev-parse", "HEAD").strip()


class NarrowCase(TierCase):
    """좁은 검사를 켠 프로젝트. 작업 worktree는 work, 기준은 main이다"""

    def setUp(self):
        super().setUp()
        self.changes = 0
        self.narrow = '"%s {files}"' % self.script("narrow")
        self.settings(HERDR_CHECK_NARROW_CMD=self.narrow)

    def script(self, name):
        path = self.write(name + ".sh", NARROW)
        path.chmod(0o755)
        return path

    def ends(self, code, result=b""):
        """검사 명령이 다음부터 그 결과 파일을 남기고 그 끝 코드로 끝난다"""
        (self.tmp / "code").write_text(str(code))
        (self.tmp / "result").write_bytes(result if isinstance(result, bytes) else result.encode())

    def change(self):
        self.changes += 1
        return self.commit(self.work, {"a.sh": "echo %d\n" % self.changes})

    def again(self):
        """work의 마지막 커밋을 트리가 같은 다른 커밋으로 바꾼다"""
        git(self.work, "commit", "-q", "--amend", "-m", "again %d" % self.changes)
        return head_of(self.work)

    def assign(self, task, text=""):
        self.assertIsNone(self.turn("start", '<hc from="t1">[배정] %s 할 일\n%s</hc>' % (task, text)))

    def done(self, *options, code=0):
        found, out, err = self.report(*options, "[완료] T-01 x", cwd=self.work)
        self.assertEqual(found, code, out + err)
        self.background_done()
        return out + err

    def merged(self, head):
        """work를 기본 브랜치에 넣고 [병합완료]를 보낸 뒤 병합 뒤 검사까지 끝낸다. 그사이 돈 것을 낸다"""
        before = len(self.ran())
        git(self.repo, "merge", "-q", "--ff-only", head)
        code, _, err = self.report("[병합완료] T-01 %s x" % head[:12])
        self.assertEqual(code, 0, err)
        self.background_done()
        return self.ran()[before:]


class NarrowGateTest(NarrowCase):
    """[완료] 관문의 좁은 검사"""

    def test_only_narrow(self):
        """[완료]는 좁은 검사만 돌고 묶음 검사 전임을 붙임(B2)"""
        head = self.change()
        self.done()
        self.assert_sent("t9", "[완료] T-01 x · 좁은 검사 PASS %s · 묶음 검사 전" % head)
        self.assertEqual((self.ran(), self.results()), (["narrow"], ["NARROW"]))
        self.assertEqual(self.check_state(cwd=self.work), "NARROW " + head)

    def test_in_background(self):
        """--bg도 같음(B2)"""
        head = self.change()
        self.done("--bg")
        self.assert_sent("t9", "[완료] T-01 x · 좁은 검사 PASS %s · 묶음 검사 전" % head)
        self.assertEqual(self.ran(), ["narrow"])

    def test_report_ledger_has_the_commit(self):
        """보고 기록의 SHA 칸이 채워짐"""
        head = self.change()
        self.done()
        self.assertEqual([row[4:7] for row in self.ledger("reports")[1:]], [["완료", "T-01", head]])

    def test_not_run_twice(self):
        """같은 커밋을 다시 보고하면 다시 돌지 않음"""
        self.change()
        self.done()
        self.done()
        self.assertEqual(self.ran(), ["narrow"])

    def test_given(self):
        """기준 커밋과, 지운 파일·옮기기 전 경로까지 받음"""
        git(self.work, "mv", "b.sh", "c.sh")
        self.commit(self.work, {"docs/old.md": None, "한글.sh": "x\n"})
        self.done()
        self.assertEqual(lines(self.tmp / "narrow.log")[:-1], [self.base, "b.sh", "c.sh", "docs/old.md", "한글.sh"])

    def test_failure(self):
        """실패하면 보내지 않고 FAIL로 적음(B3)"""
        self.ends(1)
        self.change()
        self.done(code=1)
        self.assert_not_sent("[완료]")
        self.assertEqual((self.ran(), self.results()), (["narrow"], ["FAIL"]))

    def test_left_the_queue(self):
        """75·76으로 끝나면 FAIL이 아니고 보내지 않음(B3)"""
        for code, word in (75, "DROPPED"), (76, "SUPERSEDED"):
            with self.subTest(code):
                self.ends(code)
                self.change()
                self.done(code=1)
                self.assertEqual((self.results()[-1], self.check_state(cwd=self.work)), (word, "NONE"))
        self.assert_not_sent("[완료]")

    def test_unknown_scope(self):
        """4로 끝나면 영향 검사로, 그것도 4면 전체 검사로 넘어감"""
        self.ends(4)
        head = self.change()
        self.done()
        self.assert_sent("t9", "[완료] T-01 x · 영향 검사 PASS " + head)
        self.assertEqual(self.ran(), ["narrow", "affected a.sh"])
        self.settings(HERDR_CHECK_AFFECTED_CMD='"%s {files}"' % self.script("wide"))
        head = self.change()
        self.done()
        self.assert_sent("t9", "[완료] T-01 x · 검사 PASS " + head)
        self.assertEqual(self.ran()[2:], ["narrow", "wide", "light", "heavy"])

    def test_docs_and_comments_come_first(self):
        """문서만·주석만 단계가 켜져 있으면 그것이 먼저"""
        self.settings(HERDR_CHECK_DOCS_LIGHT="1", HERDR_CHECK_COMMENT_ONLY_CMD=self.judge)
        self.commit(self.work, {"docs/a.md": "b\n"})
        self.done()
        self.commit(self.work, {"a.sh": "# two\necho a\n"})
        self.done()
        self.assertEqual(self.results(), ["DOCS", "COMMENTS"])

    def test_light_work(self):
        """경량 작업의 관문은 그대로"""
        self.assign("T-01", "등급: 경량\n")
        head = self.change()
        self.done()
        self.assert_sent("t9", "[완료] T-01 x · 가벼운 검사 PASS %s(경량)" % head)
        self.assertEqual(self.ran(), ["file a.sh"])

    def test_light_work_over_the_limit(self):
        """경량 기준을 넘은 경량은 묶음에 들지 않으므로 영향 검사"""
        self.assign("T-01", "등급: 경량\n")
        self.settings(HERDR_LIGHT_MAX_LINES="1")
        self.change()
        self.done()
        self.assertEqual(self.ran(), ["affected a.sh"])


class LeftOutTest(NarrowCase):
    """'검사 묶음: 제외'(급한 작업)"""

    def test_affected_even_after_narrow(self):
        """좁은 검사 기록이 있어도 제외한 뒤에는 영향 검사(B4)"""
        self.assign("T-01")
        head = self.change()
        self.done()
        self.assign("T-01", "검사 묶음: 제외\n")
        self.done()
        self.assert_sent("t9", "[완료] T-01 x · 영향 검사 PASS " + head)
        self.assertEqual(self.ran(), ["narrow", "affected a.sh"])

    def test_in_background(self):
        """--bg도 같고, 닫는 꼬리표가 같은 줄에 붙어 와도 읽음(B4)"""
        self.assign("T-01", "검사 묶음: 제외")
        self.change()
        self.done("--bg")
        self.assertEqual(self.ran(), ["affected a.sh"])

    def test_other_task(self):
        """다른 작업의 제외와 본문의 언급은 걸리지 않음"""
        self.assign("T-02", "검사 묶음: 제외\n")
        self.assign("T-01", "이어서: T-02\n본문에서 '검사 묶음: 제외'를 말함\n")
        self.change()
        self.done()
        self.assertEqual(self.ran(), ["narrow"])

    def test_later_assignment_without_the_line(self):
        """보완 배정에 그 줄이 없으면 앞의 제외가 남음"""
        self.assign("T-01", "검사 묶음: 제외\n")
        self.assign("T-01", "덧붙임\n")
        self.change()
        self.done()
        self.assertEqual(self.ran(), ["affected a.sh"])


class NotRunTest(NarrowCase):
    """끝 코드 77과 결과 파일"""

    def test_narrow(self):
        """77이고 notrun이 있으면 NARROW이고 못 돌린 것을 붙임(B11)"""
        self.ends(77, "scope\t서버\nnotrun\t브라우저 시험: 크롬 없음\n")
        head = self.change()
        self.done()
        self.assert_sent("t9", "[완료] T-01 x · 좁은 검사 PASS %s · 묶음 검사 전 · 못 돌림: 브라우저 시험: 크롬 없음" % head)
        self.assertEqual(self.results(), ["NARROW"])
        self.assertEqual([row[6] for row in self.ledger("reports")[1:]], [head])

    def test_kept_in_the_record(self):
        """기록에서 다시 읽은 보고(--bg, [병합완료])에도 붙음(B11)"""
        self.ends(77, "notrun\t크롬 없음\n")
        head = self.change()
        self.done("--bg")
        self.assert_sent("t9", "[완료] T-01 x · 좁은 검사 PASS %s · 묶음 검사 전 · 못 돌림: 크롬 없음" % head)
        self.merged(head)
        self.assertIn("못 돌림: 크롬 없음", self.sent("t9", "[병합완료]")[0])

    def test_without_the_line(self):
        """notrun이 없거나 비면 FAIL(B11)"""
        for result in "", "scope\t서버\n", "notrun\t \n", "notrun 크롬 없음\n":
            with self.subTest(result):
                self.ends(77, result)
                self.change()
                self.done(code=1)
                self.assertEqual(self.results()[-1], "FAIL")
        self.assert_not_sent("[완료]")

    def test_affected(self):
        """영향 검사의 77도 AFFECTED로 두고 못 돌린 것을 붙임"""
        self.settings(HERDR_CHECK_AFFECTED_CMD=self.narrow)
        self.assign("T-01", "검사 묶음: 제외\n")
        self.ends(77, "notrun\t크롬 없음\n")
        head = self.change()
        self.done()
        self.assert_sent("t9", "[완료] T-01 x · 영향 검사 PASS %s · 못 돌림: 크롬 없음" % head)
        self.assertEqual(self.results(), ["AFFECTED"])

    def told(self, notrun):
        """그 notrun 값으로 보낸 [완료]의 못 돌림 글"""
        self.ends(77, b"notrun\t" + notrun + b"\n")
        self.change()
        self.done()
        text = self.sent("t9", "[완료]")[-1]
        return text.split("못 돌림: ", 1)[1].rsplit(" (%s " % self.ROLE, 1)[0]

    def test_length(self):
        """한글 400글자까지 싣고, 넘으면 글자 경계에서 자름(B12)"""
        for size in 399, 400:
            self.assertEqual(self.told(("가" * size).encode()), "가" * size)
        self.assertEqual(self.told(("가" * 401).encode()), "가" * 400 + "…")

    def test_broken_bytes(self):
        """깨진 바이트는 버리고 탭·NUL·CR은 공백으로 바꿔 보냄(B12)"""
        self.assertEqual(self.told("크롬".encode() + b"\xea\xb0 \xff" + "없음\t한도\r\0끝".encode()), "크롬 없음 한도 끝")


class QueueWaitTest(NarrowCase):
    """좁은 검사 명령 안의 대기열에서 기다린 시간"""

    def waits(self, then):
        """앞 줄이 4초 동안 자리를 쥔 사이, 대기열에 두 번 서는 좁은 검사로 [완료]를 보낸다. 시간 제한은 2초다"""
        queue = self.project / ".agents/bin/herdr-queue"
        self.start("bin/herdr-queue", "run", "--role", "other", "--", "sleep", "4")
        wait_until("앞 줄이 자리를 쥠", lambda: "실행" in self.call("bin/herdr-queue", "list")[1])
        self.settings(HERDR_CHECK_TIMEOUT="2", HERDR_CHECK_NARROW_CMD="'%s run --role x -- true && %s run --role x -- %s && : {files}'" % (queue, queue, then))
        self.change()

    def test_not_counted(self):
        """제한보다 오래 기다려도 시간 초과로 실패하지 않고, 기다린 시간은 대기열 칸에 적음(B13)"""
        self.waits("true")
        self.done()
        (row,) = self.ledger("checks")[1:]
        self.assertEqual(row[5], "NARROW")
        self.assertLess(int(row[6]), 3)
        self.assertGreaterEqual(int(row[7]), 2)

    def test_running_time_is_limited(self):
        """기다린 뒤 실제로 오래 돌면 끊음(B13)"""
        self.waits("sleep 60")
        began = time.monotonic()
        self.done(code=1)
        self.assertLess(time.monotonic() - began, 30)
        self.assertEqual(self.results(), ["FAIL"])


class TimeoutTest(installed.CheckCase):
    """herdr-timeout --wait-dir"""

    def limited(self, *options):
        """1초 제한으로 3초 걸리는 명령을 돌린 끝 코드. 대기 기록에는 그사이 내내 기다렸다고 적혀 있다"""
        folder = self.tmp / "wait"
        folder.mkdir()
        (folder / "1-t").write_text("%d %d\n" % (time.time() - 1, time.time() + 60))
        options = [str(folder) if option == "DIR" else option for option in options]
        return self.call("bin/herdr-timeout", *options, "1", "sleep", "3", HERDR_QUEUE_WAIT_DIR=str(folder))[0]

    def test_not_given(self):
        """인자가 없으면 환경에 대기 기록이 있어도 전처럼 제한에서 끊음(B1)"""
        self.assertEqual(self.limited(), 124)

    def test_given(self):
        """인자가 있으면 기다린 만큼 늦춤"""
        self.assertEqual(self.limited("--wait-dir", "DIR"), 0)


class MergedTest(NarrowCase):
    """병합 뒤 검사와 이어받기"""

    def test_narrow_only(self):
        """좁은 검사만 거친 커밋을 병합하면 보고를 보내고 전체 검사를 뒤에서 돌림(B10)"""
        head = self.change()
        self.done()
        self.assertEqual(self.merged(head), ["light", "heavy"])
        self.assert_sent("t9", "[병합완료] T-01 %s x · 좁은 검사 PASS %s · 묶음 검사 전 · 전체 검사는 뒤에서" % (head[:12], head))
        self.assertEqual(self.check_state("--status-of", head, HERDR_ROLE="merged"), "PASS " + head)

    def test_merge_wait(self):
        """[병합대기]는 전체 검사 뒤에 감(B10)"""
        self.settings(HERDR_MERGE_MODE="user")
        head = self.change()
        self.done()
        self.assertEqual(self.report("[병합대기] T-01 pr", cwd=self.work)[0], 0)
        self.background_done()
        self.assert_sent("t9", "[병합대기] T-01 pr · 검사 PASS " + head)
        self.assertEqual(self.ran(), ["narrow", "light", "heavy"])

    def full(self):
        """work의 새 커밋이 전체 검사를 통과한다"""
        head = self.change()
        self.assertEqual(self.check(cwd=self.work)[0], 0)
        self.assertEqual(self.ran(), ["light", "heavy"])
        return head

    def rebased(self, files):
        """기본 브랜치에 그 커밋이 든 뒤 work를 그 위로 옮긴 SHA"""
        self.commit(self.repo, files)
        git(self.work, "rebase", "-q", "main")
        return head_of(self.work)

    def test_same_commit(self):
        """전체 PASS한 커밋을 그대로 넣으면 다시 돌지 않음(B8)"""
        self.assertEqual(self.merged(self.full()), [])

    def test_over_skipped_paths(self):
        """건너뛸 경로만 다른 커밋 위로 옮겨 넣으면 다시 돌지 않음(B8)"""
        passed = self.full()
        head = self.rebased({"docs/a.md": "b\n"})
        self.assertEqual(self.merged(head), [])
        self.assert_sent("t9", "[병합완료] T-01 %s x · 검사 PASS %s 이어받음 %s" % (head[:12], head, passed[:12]))

    def test_same_tree(self):
        """트리가 같으면 건너뛸 경로가 없어도 이어받음(B8)"""
        self.settings(HERDR_CHECK_SKIP_PATHS="")
        self.full()
        self.assertEqual(self.merged(self.again()), [])

    def test_pass_of_another_role(self):
        """다른 역할의 PASS도 이어받음"""
        self.change()
        self.assertEqual(self.check(cwd=self.work, HERDR_ROLE="worker-4")[0], 0)
        self.assertEqual(self.merged(self.again()), [])

    def test_other_code(self):
        """코드가 다르면 돎(B8)"""
        self.full()
        self.assertEqual(self.merged(self.rebased({"b.sh": "echo c\n"})), ["light", "heavy"])

    def test_excluded_path(self):
        """'!'로 제외한 경로가 다르면 돎"""
        self.full()
        (self.repo / "docs/api").mkdir()
        self.assertEqual(self.merged(self.rebased({"docs/api/x.md": "x\n"})), ["light", "heavy"])

    def test_not_a_pass(self):
        """NARROW·AFFECTED는 트리가 같아도 이어받지 않음(B9)"""
        for word, text in ("NARROW", ""), ("AFFECTED", "검사 묶음: 제외\n"):
            with self.subTest(word):
                self.assign("T-01", text)
                self.change()
                self.done()
                self.assertEqual(self.results()[-1], word)
                self.assertEqual(self.merged(self.again()), ["light", "heavy"])

    def test_uncommitted_tree(self):
        """커밋 안 된 변경이 있던 트리의 PASS는 이어받지 않음"""
        self.change()
        (self.work / "a.sh").write_text("echo fixed\n")
        self.assertEqual(self.check(cwd=self.work)[0], 0)
        self.assertRegex(self.check_state(cwd=self.work), r"\APASS .*\+dirty\Z")
        git(self.work, "checkout", "-q", "a.sh")
        self.assertEqual(self.merged(self.again()), ["light", "heavy"])

    def test_failed_later(self):
        """그 커밋이 뒤에 다른 역할에서 실패했으면 이어받지 않음"""
        self.full()
        self.settings(HERDR_CHECK_CMD="false", HERDR_CHECK_NARROW_CMD="")  # 켜져 있으면 이 검사가 앞 PASS를 이어받는다
        self.assertEqual(self.check(cwd=self.work, HERDR_ROLE="worker-4")[0], 1)
        self.settings(HERDR_CHECK_CMD=self.step("light"), HERDR_CHECK_NARROW_CMD=self.narrow)
        self.assertEqual(self.merged(self.again()), ["light", "heavy"])

    def test_off(self):
        """칸이 비면 문서 위로 옮긴 커밋을 전처럼 다시 검사(B1)"""
        self.settings(HERDR_CHECK_NARROW_CMD="")
        self.full()
        self.assertEqual(self.merged(self.rebased({"docs/a.md": "b\n"})), ["light", "heavy"])


class OffTest(NarrowCase):
    """칸이 비었을 때(B1)"""

    def setUp(self):
        super().setUp()
        self.settings(HERDR_CHECK_NARROW_CMD="")

    def test_affected(self):
        """'검사 묶음:' 줄이 있어도 영향 검사와 전과 같은 글"""
        self.assign("T-01", "검사 묶음: A-01 %s\n" % self.base)
        head = self.change()
        self.done()
        self.assert_sent("t9", "[완료] T-01 x · 영향 검사 PASS " + head)
        self.assertEqual((self.ran(), self.results()), (["affected a.sh"], ["AFFECTED"]))

    def test_77_is_a_failure(self):
        """영향 검사의 77은 전처럼 FAIL이고 결과 파일을 주지 않음"""
        self.settings(HERDR_CHECK_AFFECTED_CMD="'echo ${HERDR_SCOPE_RESULT:-none} >>%s; exit 77; : {files}'" % self.run_log)
        self.change()
        self.done(code=1)
        self.assertEqual((self.ran(), self.results()), (["none"], ["FAIL"]))

    def test_modes_refused(self):
        """--narrow와 --batch는 돌지 않음"""
        self.change()
        for args in ("--narrow", "main"), ("--batch", "M-01"):
            self.assertEqual(self.check(*args, cwd=self.work)[0], 2)
        self.assertEqual(self.ran(), [])


class BatchCase(installed.VerifyCase):
    """검사 묶음. 작업은 저마다 worktree에서 커밋해 herdr-verify의 판정을 받고, 통합 담당이 통합 브랜치에 모은다"""

    def setUp(self):
        super().setUp()
        self.run_log = self.tmp / "run.log"
        self.settings(HERDR_VERIFY_CODE="1", HERDR_CHECK_CMD=self.step("light"), HERDR_CHECK_HEAVY_CMD=self.step("heavy"),
                      HERDR_CHECK_NARROW_CMD=self.step("narrow {files}"), HERDR_CHECK_SKIP_PATHS='"docs/* *.md"')
        self.env.update(HERDR_HEAVY_DIR=str(self.tmp / "heavy"), HERDR_HEAVY_POLL="0.1")
        self.commit(self.repo, {"a.sh": "a\n", "b.sh": "b\n"})
        self.folders = {}

    def step(self, name):
        return '"echo %s >>%s"' % (name, self.run_log)

    def ran(self):
        return read(self.run_log).splitlines() if self.run_log.exists() else []

    def judged(self, task, *commits, start="main", verdict="PASS"):
        """그 작업이 커밋들(파일 → 내용)을 얹어 판정을 받은 SHA"""
        self.work = self.folders[task] = self.worktree(task.lower(), start)
        self.assign(task, self.work)
        for files in commits:
            head = self.commit(self.work, files)
        self.answer(verdict)
        self.verify(task)
        self.assertEqual([row[7] for row in self.verdicts(task)], [verdict])
        return head

    def join(self, *heads, name="join"):
        """main에서 만든 통합 브랜치로 작업들의 커밋을 차례로 옮긴다"""
        self.work = self.worktree(name)
        for head in heads:
            git(self.work, "cherry-pick", head if ".." in head else "main.." + head)
        return head_of(self.work)

    def order(self, *tasks, extra=""):
        """묶음 배정을 받는다. hc의 닫는 꼬리표는 실제처럼 마지막 줄에 붙어 온다"""
        self.take("\n".join(["M-01 묶음"] + ["검사 묶음: %s %s" % task for task in tasks] + [extra] * bool(extra)) + "</hc>")

    def batch_check(self, code, *found):
        """--batch의 끝 코드와 낸 글(self.said)에 든 낱말을 보고, 이번에 돈 것을 낸다"""
        before = len(self.ran())
        got, _, self.said = self.check("--batch", "M-01", cwd=self.work)
        self.assertEqual(got, code, self.said)
        for word in found:
            self.assertIn(word, self.said)
        return self.ran()[before:]

    def done(self, *options, code=0):
        self.verified = self.verifications()
        got, out, err = self.report(*options, "[완료] M-01 x", cwd=self.work)
        self.assertEqual(got, code, out + err)
        self.background_done()
        return out + err


class BatchTest(BatchCase):
    """통합 브랜치의 확인과 전체 검사"""

    def setUp(self):
        super().setUp()
        self.a = self.judged("A-01", {"a.sh": "a2\n"}, {"c.sh": "c\n"})
        self.b = self.judged("B-01", {"b.sh": "b2\n"})

    def both(self):
        self.order(("A-01", self.a), ("B-01", self.b[:12]))
        return self.join(self.a, self.b)

    def test_full_check_once(self):
        """적힌 작업이 모두 그대로 있으면 전체 검사를 한 번 돎"""
        head = self.both()
        self.assertEqual(self.batch_check(0), ["light", "heavy"])
        self.assertEqual(self.batch_check(0), [])
        self.assertEqual(self.check_state(cwd=self.work), "PASS " + head)

    def test_narrow_record_on_the_branch(self):
        """통합 담당이 맨 위 작업을 써 좁은 검사 기록이 있어도 전체 검사(B5)"""
        self.both()
        self.assertEqual(self.check("--narrow", "main", cwd=self.work)[0], 0)
        self.assertRegex(self.check_state(cwd=self.work), "^NARROW ")
        self.assertEqual(self.batch_check(0), ["light", "heavy"])

    def test_single_task_on_its_own_branch(self):
        """작업이 하나면 그 작업 브랜치의 같은 SHA에서 전체 검사(B5)"""
        self.work = self.folders["B-01"]
        self.assertEqual(self.check("--narrow", "main", cwd=self.work)[0], 0)
        self.order(("B-01", self.b))
        self.assertEqual(self.batch_check(0), ["light", "heavy"])

    def test_missing_task(self):
        """빠진 작업이 있으면 그 ID를 알리고 돌지 않음(B6)"""
        self.order(("A-01", self.a), ("B-01", self.b))
        for head, missing, present in (self.a, "B-01", "A-01"), (self.b, "A-01", "B-01"):
            with self.subTest(missing):
                self.join(head, name="without-" + missing.lower())
                self.assertEqual(self.batch_check(2, missing), [])
                self.assertNotIn(present, self.said)
        self.assertEqual(self.ledger("checks"), [])

    def test_changed_patch(self):
        """옮긴 뒤 한 줄 고친 작업만 알리고 돌지 않음(B6)"""
        self.order(("A-01", self.a), ("B-01", self.b))
        self.join(self.a)
        (self.work / "c.sh").write_text("c2\n")
        git(self.work, "commit", "-q", "--amend", "-am", "c")
        git(self.work, "cherry-pick", self.b)
        self.assertEqual(self.batch_check(2, "A-01"), [])
        self.assertNotIn("B-01", self.said)

    def test_commit_of_no_task(self):
        """적히지 않은 커밋이 앞·사이·뒤 어디에 있어도 알리고 돌지 않음"""
        self.order(("A-01", self.a), ("B-01", self.b))
        for n, heads in enumerate((("", self.a, self.b), (self.a, "", self.b), (self.a, self.b, ""))):
            with self.subTest(n):
                self.join(name="extra%d" % n)
                for head in heads:
                    if head:
                        git(self.work, "cherry-pick", "main.." + head)
                    else:
                        extra = self.commit(self.work, {"x.sh": "x\n"})
                self.assertEqual(self.batch_check(2, extra[:12]), [])

    def test_reverted_task(self):
        """옮긴 뒤 되돌린 작업이 있으면, 뒤 작업이 판정과 같아도 돌지 않음(B6)"""
        self.order(("A-01", self.a), ("B-01", self.b))
        self.join(self.a)
        git(self.work, "revert", "--no-edit", "HEAD~2..HEAD")
        undone = head_of(self.work)
        git(self.work, "cherry-pick", self.b)
        self.assertEqual(self.batch_check(2, undone[:12]), [])

    def test_task_lost_in_a_conflict(self):
        """충돌을 뒤 작업 것으로만 풀어 앞 작업이 사라졌으면 돌지 않음(B6)"""
        other = self.judged("C-01", {"a.sh": "a3\n", "c.sh": "c3\n"})
        self.order(("A-01", self.a), ("C-01", other))
        self.join(self.a)
        git(self.work, "checkout", other, "--", "a.sh", "c.sh")
        git(self.work, "commit", "-q", "-m", "c")
        self.assertEqual(self.batch_check(2, "C-01"), [])

    def test_task_lost_under_a_stacked_one(self):
        """쌓은 작업의 판정이 품지 않은 작업이 그 앞에서 사라졌으면 돌지 않음(B6)"""
        top = self.judged("C-01", {"c.sh": "c3\n"}, start="a-01")
        self.order(("A-01", self.a), ("B-01", self.b), ("C-01", top))
        self.join(self.a, self.b)
        git(self.work, "revert", "--no-edit", "HEAD")
        git(self.work, "cherry-pick", "%s..%s" % (self.a, top))
        self.assertEqual(self.batch_check(2, "C-01"), [])

    def test_other_order(self):
        """적힌 차례와 다르게 옮겼으면 돌지 않음"""
        self.order(("A-01", self.a), ("B-01", self.b))
        self.join(self.b, self.a)
        self.assertEqual(self.batch_check(2), [])

    def test_task_without_a_pass(self):
        """판정이 없거나 ISSUES인 작업, 판정 SHA가 없는 줄은 돌지 않음(B7)"""
        issues = self.judged("C-01", {"d.sh": "d\n"}, verdict="ISSUES")
        self.join(self.a, issues)
        for task, sha in ("C-01", issues), ("Z-01", issues), ("C-01", ""), ("C-01", "0" * 40):
            with self.subTest(task + sha):
                self.order(("A-01", self.a), (task, sha))
                self.assertEqual(self.batch_check(2, task), [])
                self.assertNotIn("A-01", self.said)

    def test_no_task_lines(self):
        """'검사 묶음:' 줄이 없으면 돌지 않음"""
        self.order()
        self.join(self.a)
        self.assertEqual(self.batch_check(2, "검사 묶음:"), [])

    def test_uncommitted_change(self):
        """커밋 안 된 변경이 있으면 돌지 않음"""
        self.both()
        (self.work / "b.sh").write_text("b3\n")
        self.assertEqual(self.batch_check(2), [])

    def test_later_assignment_replaces_the_tasks(self):
        """보완 배정의 '검사 묶음:' 줄이 앞의 것을 대신함"""
        self.order(("A-01", self.a), ("B-01", self.b))
        self.join(self.a)
        self.order(("A-01", self.a))
        self.assertEqual(self.batch_check(0), ["light", "heavy"])

    def test_moved_over_main(self):
        """기본 브랜치가 앞서 가 rebase한 뒤에도 같은 패치면 통과"""
        self.both()
        self.commit(self.repo, {"z.sh": "z\n"})
        git(self.work, "rebase", "-q", "main")
        self.assertEqual(self.batch_check(0), ["light", "heavy"])

    def test_stacked_tasks(self):
        """앞 작업 위에 쌓아 받은 판정은 앞 작업까지 품은 패치로 견줌"""
        top = self.judged("C-01", {"c.sh": "c3\n"}, start="a-01")
        own = "%s..%s" % (self.a, top)
        self.order(("A-01", self.a), ("C-01", top), ("B-01", self.b))
        self.join(self.a, own, self.b)
        self.assertEqual(self.batch_check(0), ["light", "heavy"])
        self.order(("A-01", self.a), ("B-01", self.b), ("C-01", top))
        self.join(self.a, self.b, own, name="between")  # 사이에 다른 작업이 들면 판정받은 패치가 아니다
        self.assertEqual(self.batch_check(2, "C-01"), [])


class ForgedVerdictTest(installed.AgentCase):
    def test_refused(self):
        """실행 흔적 없이 적힌 내장 Agent의 PASS만 있는 작업은 돌지 않음(B7)"""
        self.settings(HERDR_CHECK_CMD='"touch %s"' % (self.tmp / "ran"), HERDR_CHECK_NARROW_CMD="true")
        self.commit(self.repo, {"m.txt": "m\n"})
        self.work = self.worktree("forged")
        head = self.commit(self.work, {"f.txt": "f\n"})
        self.assign("F-01", self.work)
        self.forge(self.requested("F-01")[0], "claude-agent")
        self.take("M-01 묶음\n검사 묶음: F-01 " + head)
        code, _, err = self.check("--batch", "M-01", cwd=self.work)
        self.assertEqual(code, 2, err)
        self.assertIn("F-01", err)
        self.assertFalse((self.tmp / "ran").exists())


class BatchDoneTest(BatchCase):
    """묶음의 [완료]·[병합대기]"""

    def setUp(self):
        super().setUp()
        self.a = self.judged("A-01", {"a.sh": "a2\n"})
        self.b = self.judged("B-01", {"b.sh": "b2\n"})
        self.order(("A-01", self.a), ("B-01", self.b))
        self.head = self.join(self.a, self.b)

    def assert_done(self):
        """전체 검사가 한 번 돌고, 새 독립 검증 없이 [완료]가 갔다"""
        self.assert_sent("t9", "[완료] M-01 x · 묶음 확인(A-01 B-01) · 검사 PASS " + self.head)
        self.assertEqual([step for step in self.ran() if not step.startswith("narrow")], ["light", "heavy"])
        self.assertEqual(self.verifications(), self.verified)

    def test_no_new_verification(self):
        """--batch 뒤의 [완료]는 새 독립 검증 없이 감(B7)"""
        self.batch_check(0)
        self.done()
        self.assert_done()

    def test_narrow_is_not_enough(self):
        """--batch를 돌리지 않았으면 좁은 검사 기록이 있어도 [완료]가 전체 검사를 돌림"""
        self.assertEqual(self.check("--narrow", "main", cwd=self.work)[0], 0)
        self.done()
        self.assert_done()

    def test_in_background(self):
        """--bg도 같음"""
        self.done("--bg")
        self.assert_done()

    def test_light_grade(self):
        """묶음에 경량이 적혀도 전체 검사"""
        self.order(("A-01", self.a), ("B-01", self.b), extra="등급: 경량")
        self.done()
        self.assert_done()

    def test_not_the_judged_patch(self):
        """전체 PASS가 있어도 판정과 다른 패치면 보내지 않음(B7)"""
        extra = self.commit(self.work, {"b.sh": "b3\n"})
        self.assertEqual(self.check(cwd=self.work)[0], 0)
        self.assertIn(extra[:12], self.done(code=1))
        self.assert_not_sent("[완료] M-01")

    def test_reverted_task(self):
        """되돌린 작업이 있으면 전체 PASS가 있어도 보내지 않음(B7)"""
        self.join(self.a, name="undone")
        git(self.work, "revert", "--no-edit", "HEAD")
        undone = head_of(self.work)
        git(self.work, "cherry-pick", self.b)
        self.assertEqual(self.check(cwd=self.work)[0], 0)
        self.assertIn(undone[:12], self.done(code=1))
        self.assert_not_sent("[완료] M-01")

    def test_task_without_a_verdict(self):
        """판정 없는 작업이 섞이면 검사도 하지 않고 보내지 않음(B7)"""
        self.order(("A-01", self.a), ("Z-01", self.b))
        self.assertIn("Z-01", self.done(code=1))
        self.assert_not_sent("[완료] M-01")
        self.assertEqual((self.verifications(), self.ran()), (self.verified, []))

    def test_other_task_id(self):
        """묶음이 아닌 작업의 [완료]는 전처럼 독립 검증을 받음"""
        self.take("N-01 다른 일\n이어서: M-01")
        before = self.verifications()
        self.assertEqual(self.report("[완료] N-01 x", cwd=self.work)[0], 0)
        self.background_done()
        self.assertEqual(self.verifications(), before + 1)

    def resolved(self):
        """충돌을 풀어 판정과 달라진 통합 브랜치에, '독립 검증:' 줄이 있는 배정을 다시 받는다"""
        self.order(("A-01", self.a), ("B-01", self.b), extra="독립 검증: 합친 것")
        self.head = self.commit(self.work, {"b.sh": "b3\n"})

    def test_new_verification_of_the_whole(self):
        """배정에 '독립 검증:'이 있으면 달라진 패치도 검사하고, 합친 것의 새 판정을 받아 보냄"""
        self.resolved()
        self.assertEqual(self.batch_check(0, self.head[:12]), ["light", "heavy"])
        self.done()
        self.assertEqual(self.verifications(), self.verified + 1)
        text, = self.sent("t9", "[완료] M-01")
        self.assertIn("· 검사 PASS %s · 독립 검증 PASS %s" % (self.head, self.head[:12]), text)
        self.assertNotIn("묶음 확인", text)

    def test_whole_is_refused(self):
        """합친 것의 판정이 ISSUES면 보내지 않음"""
        self.resolved()
        self.answer("ISSUES")
        self.done()
        self.assertEqual(self.verifications(), self.verified + 1)
        self.assert_not_sent("[완료] M-01")

    def test_whole_still_needs_each_verdict(self):
        """'독립 검증:'이 있어도 판정 없는 작업은 막음"""
        self.order(("A-01", self.a), ("Z-01", self.b), extra="독립 검증: 합친 것")
        self.assertEqual(self.batch_check(2, "Z-01"), [])
        self.assertIn("Z-01", self.done(code=1))

    def test_merge_wait(self):
        """[병합대기]도 같은 확인과 전체 검사를 거침"""
        self.settings(HERDR_MERGE_MODE="user")
        self.verified = self.verifications()
        self.assertEqual(self.report("[병합대기] M-01 pr", cwd=self.work)[0], 0)
        self.background_done()
        self.assert_sent("t9", "[병합대기] M-01 pr · 묶음 확인(A-01 B-01) · 검사 PASS " + self.head)
        self.assertEqual((self.verifications(), self.ran()), (self.verified, ["light", "heavy"]))
        self.commit(self.work, {"b.sh": "b3\n"})
        self.assertEqual(self.report("[병합대기] M-01 pr", cwd=self.work)[0], 1)

    def test_merged_without_another_check(self):
        """묶음을 문서 커밋 위로 옮겨 넣은 뒤 전체 검사가 다시 돌지 않음(B8)"""
        self.batch_check(0)
        self.done()
        self.commit(self.repo, {"docs/s.md": "s\n"})
        git(self.work, "rebase", "-q", "main")
        self.assertEqual(self.batch_check(0), [])
        git(self.repo, "merge", "-q", "--ff-only", "join")
        head = head_of(self.repo)
        self.assertEqual(self.report("[병합완료] M-01 %s x" % head[:12])[0], 0)
        self.background_done()
        self.assertEqual(self.ran(), ["light", "heavy"])
        self.assert_sent("t9", "[병합완료] M-01 %s x · 검사 PASS %s 이어받음 %s" % (head[:12], head, self.head[:12]))


class SettingTest(unittest.TestCase):
    def test_empty_by_default(self):
        """harness.env에 빈 새 설정 칸"""
        self.assertIn("HERDR_CHECK_NARROW_CMD=", lines(installed.project / ".agents/harness.env"))


class UsageTest(NarrowCase):
    def test_modes(self):
        """칸이 켜져 있을 때만 사용법에 --narrow·--batch가 있음(B1)"""
        for command in "true", "":
            self.settings(HERDR_CHECK_NARROW_CMD=command)
            code, out, err = self.check("--bogus")
            self.assertEqual((code, out), (2, ""))
            self.assertEqual(["--narrow <" in err, "--batch <" in err], [bool(command)] * 2)


class FlowTest(FlowCase):
    """흐름 측정의 역할별 요약"""

    def test_narrow(self):
        """NARROW가 있으면 그 칸을 보임"""
        self.ledgers(checks=ledger(CHECKS, CHECK_ROWS + "3000 x worker-1 s sha4 NARROW 2\n"))
        rows = [line.split() for line in self.flow()]
        head = next(row for row in rows if row[:1] == ["역할"])
        self.assertEqual(dict(zip(head, next(row for row in rows if row[:1] == ["worker-1"])))["좁은"], "1")


if __name__ == "__main__":
    unittest.main()
