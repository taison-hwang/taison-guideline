"""설치된 herdr-check·herdr-report가 병합 뒤와 검사 묶음에서 프로젝트 명령이 고른 범위만 돌고, 통과하지 못한 범위를 잃지 않으며,
일부만 돈 것을 전체 검사 PASS로 치지 않는지 확인한다.

실행: python3 -B tests/test_check_scope.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다. 괄호의 S번호는 스펙(docs/service-plan/check-batch-and-scope.md) 8절이다.
"""
import json
import os
import signal
import unittest

import installed_project as installed
from installed_project import git, lines, wait_until
from test_check_batch import BatchCase, NarrowCase, head_of
from test_flow_report import CHECK_ROWS, CHECKS, FlowCase, ledger

setUpModule = installed.setUpModule

# 받은 것을 scope.log에 한 줄로 적고, 옆의 scope.result를 결과 파일로 옮긴 뒤 scope.code에 적힌 끝 코드로 끝난다. hang이면 go 파일이
# 생길 때까지 끝나지 않는다
SCOPE = '''#!/usr/bin/env python3
import json, os, shutil, sys, time
here = os.path.dirname(os.path.abspath(__file__))
with open(here + "/scope.log", "a") as f:
    f.write(json.dumps({"base": os.environ["HERDR_SCOPE_BASE"], "tasks": os.environ["HERDR_SCOPE_TASKS"], "files": sys.argv[1:]}) + "\\n")
with open(here + "/run.log", "a") as f:
    f.write("scope\\n")
shutil.copy(here + "/scope.result", os.environ["HERDR_SCOPE_RESULT"])
code = open(here + "/scope.code").read()
while code == "hang" and not os.path.exists(here + "/go"):
    time.sleep(0.05)
sys.exit(0 if code == "hang" else int(code))
'''
CHOSEN = "scope\t서버/급여\nwhy\t급여 모듈이 바뀜\n"
FULL = ["light", "heavy"]


def seed(test, word, sha, base=None, at=1000, role="worker-7", notrun=""):
    """그 역할의 검사 기록에 한 줄을 둔다. base를 주면 거기서 그 커밋까지의 범위 검사 기록이다"""
    test.handoff.mkdir(parents=True, exist_ok=True)
    with open(test.handoff / (".%s.check" % role), "a", encoding="utf-8") as f:
        f.write("%s %s %d%s\n" % (word, sha, at, " - %s\t서버\t바뀜\t%s" % (base, notrun) if base else ""))


class Scoped:
    """범위 검사를 켠다. run_log와 step이 있는 시험에 얹는다"""

    def turn_on(self):
        path = self.write("scope.sh", SCOPE)
        path.chmod(0o755)
        self.scope(0, CHOSEN)
        self.settings(HERDR_CHECK_SCOPE_CMD='"%s {files}"' % path, HERDR_MIN_DISK_GB="0")

    def scope(self, code, result=CHOSEN):
        """범위 검사 명령이 다음부터 그 결과 파일을 남기고 그 끝 코드로 끝난다"""
        (self.tmp / "scope.code").write_text(str(code))
        (self.tmp / "scope.result").write_bytes(result if isinstance(result, bytes) else result.encode())

    def given(self):
        """범위 검사 명령이 받은 것들. 처음 것부터"""
        path = self.tmp / "scope.log"
        return [json.loads(line) for line in lines(path) if line] if path.exists() else []

    def full_step(self, name, notrun, code=77):
        """그만큼만 돌고 그 끝 코드로 끝나는 전체 검사 단계. notrun이 비면 결과 파일을 남기지 않는다"""
        tell = "printf 'notrun\\t%s\\n' >$HERDR_SCOPE_RESULT; " % notrun if notrun else ""
        script = self.write(name + "-step.sh", "echo %s >>%s\n%sexit %d\n" % (name, self.run_log, tell, code))
        return '"bash %s"' % script

    def cover(self):
        """기본 브랜치의 지금 커밋이 전체 검사를 통과한다"""
        code, _, err = self.check(HERDR_ROLE="merged")
        self.assertEqual(code, 0, err)
        self.run_log.unlink()
        return head_of(self.repo)

    def merged_state(self, sha):
        return self.check_state("--status-of", sha, HERDR_ROLE="merged")


class ScopeCase(Scoped, NarrowCase):
    """묶음 검사와 범위 검사를 켰고 기본 브랜치의 처음 커밋(self.base)이 덮여 있다. 작업 worktree는 work다"""

    def setUp(self):
        super().setUp()
        self.turn_on()
        self.assertEqual(self.cover(), self.base)

    def main_commit(self, files):
        """보고 없이 기본 브랜치에 든 커밋. work도 그 위로 옮긴다"""
        head = self.commit(self.repo, files)
        git(self.work, "rebase", "-q", "main")
        return head

    def merge_new(self, files=None):
        """work의 새 커밋을 좁은 검사만 거쳐 병합한다. (SHA, 병합 뒤에 돈 것)을 낸다"""
        head = self.commit(self.work, files) if files else self.change()
        self.done()
        return head, self.merged(head)


class MergedScopeTest(ScopeCase):
    """병합 뒤 범위 검사"""

    def test_only_the_scope(self):
        """좁은 검사만 거친 커밋의 [병합완료] 뒤에 덮인 지점부터의 범위만 돌고 SCOPED가 남음(S2)"""
        head, ran = self.merge_new({"a.sh": "echo 2\n", "b.sh": None, "한글.sh": "x\n"})
        self.assertEqual(ran, ["scope"])
        self.assertEqual(self.given(), [{"base": self.base, "tasks": "%s..%s" % (self.base, head), "files": ["a.sh", "b.sh", "한글.sh"]}])
        self.assertRegex(self.merged_state(head), "^SCOPED " + head)
        self.assert_sent("t9", "[병합완료] T-01 %s x · 좁은 검사 PASS %s · 묶음 검사 전 · 범위 검사는 뒤에서" % (head[:12], head))
        self.assertEqual(self.results("merged")[-1], "SCOPED")

    def test_affected_and_light(self):
        """영향·경량 검사만 거친 커밋도 같음(S2)"""
        for text in "검사 묶음: 제외\n", "등급: 경량\n":
            with self.subTest(text):
                self.assign("T-01", text)
                self.assertEqual(self.merge_new()[1], ["scope"])

    def test_without_batches(self):
        """묶음 검사를 켜지 않아도 병합 뒤에는 범위 검사"""
        self.settings(HERDR_CHECK_NARROW_CMD="")
        self.assertEqual(self.merge_new()[1], ["scope"])

    def test_failure_tells_the_scope(self):
        """실패 알림에 고른 범위와 까닭이 붙음(S2)"""
        self.scope(1)
        head, ran = self.merge_new()
        self.assertEqual((ran, self.results("merged")[-1]), (["scope"], "FAIL"))
        told, = self.sent("t9", "병합 뒤 범위 검사 FAIL " + head[:12])
        self.assertIn("범위: 서버/급여", told)
        self.assertIn("까닭: 급여 모듈이 바뀜", told)

    def test_next_one_starts_where_the_last_passed(self):
        """통과하면 다음 병합은 그 커밋부터 봄"""
        first, _ = self.merge_new({"a.sh": "echo 2\n"})
        second, ran = self.merge_new({"b.sh": "echo 2\n"})
        self.assertEqual(ran, ["scope"])
        self.assertEqual(self.given()[-1], {"base": first, "tasks": "%s..%s" % (first, second), "files": ["b.sh"]})

    def test_comments_only(self):
        """앞 PASS 뒤로 주석만 바뀌었으면 가벼운 단계만 돌고 그 PASS를 이어받음"""
        self.settings(HERDR_CHECK_COMMENT_ONLY_CMD=self.judge)
        head, ran = self.merge_new({"a.sh": "# two\necho a\n"})
        self.assertEqual((ran, self.given()), (["light"], []))
        self.assertRegex(self.merged_state(head), "^PASS %s 이어받음 %s" % (head, self.base[:12]))

    def test_queue_wait_is_not_counted(self):
        """명령 안의 대기열에서 제한보다 오래 기다려도 전체 검사로 넘어가지 않음"""
        queue = self.project / ".agents/bin/herdr-queue"
        self.settings(HERDR_CHECK_TIMEOUT="2", HERDR_CHECK_SCOPE_CMD='"%s run --role x -- true && %s {files}"' % (queue, self.tmp / "scope.sh"))
        head = self.change()
        self.done()
        self.start("bin/herdr-queue", "run", "--role", "other", "--", "sleep", "6")
        wait_until("앞 줄이 자리를 쥠", lambda: "실행" in self.call("bin/herdr-queue", "list")[1])
        self.assertEqual(self.merged(head), ["scope"])


class WidenTest(ScopeCase):
    """모르면 전체 검사(S3)"""

    def assert_widened(self, ran=("scope", "light", "heavy")):
        head, found = self.merge_new()
        self.assertEqual(found, list(ran))
        self.assertEqual((self.merged_state(head), self.results("merged")[-1]), ("PASS " + head, "PASS"))
        return head

    def test_refused_scope(self):
        """명령이 4로 끝남"""
        self.scope(4)
        self.assert_widened()

    def test_no_scope_line(self):
        """0으로 끝났는데 scope 줄이 없거나 비었거나 깨졌음"""
        for result in "", "why\t그냥\n", "scope\t \n", "scope 서버\n", b"scope\t\xff\xfe\n", b"\x00\xff\xfe":
            with self.subTest(result):
                self.scope(0, result)
                self.assert_widened()

    def test_not_run_without_a_scope(self):
        """77이고 notrun은 있는데 scope 줄이 없음"""
        self.scope(77, "notrun\t크롬 없음\n")
        self.assert_widened()

    def test_too_slow(self):
        """시간 제한을 넘김"""
        self.settings(HERDR_CHECK_TIMEOUT="3")
        self.scope("hang")
        self.assert_widened()

    def test_too_many_files(self):
        """바뀐 파일이 한 명령에 넘길 수 없을 만큼 많음"""
        head = self.commit(self.work, {("%03d" % n + "가" * 70): "x\n" for n in range(700)})
        seed(self, "NARROW", head)
        self.assertEqual(self.merged(head), FULL)
        self.assertEqual(self.merged_state(head), "PASS " + head)

    def test_no_covered_commit(self):
        """덮인 지점이 없음"""
        for path in self.handoff.glob(".*.check"):
            path.unlink()
        self.assert_widened(FULL)


class LostRangeTest(ScopeCase):
    """통과하지 못한 범위는 다음 검사에 다시 들어간다(S5)"""

    def assert_kept(self, broken):
        """broken에서 끝나지 못한 범위가, 자기 SCOPED가 있는 다음 커밋을 병합할 때 다시 들어간다"""
        self.scope(0)
        nxt = self.commit(self.work, {"b.sh": "echo next\n"})
        seed(self, "SCOPED", nxt, broken, at=9999999999)
        self.assertEqual(self.merged(nxt), ["scope"])
        last = self.given()[-1]
        self.assertEqual((last["base"], last["files"]), (self.base, ["a.sh", "b.sh"]))
        self.assertEqual(last["tasks"], "%s..%s %s..%s" % (self.base, broken, broken, nxt))
        third, ran = self.merge_new({"c.sh": "c\n"})
        self.assertEqual((ran, self.given()[-1]["files"]), (["scope"], ["c.sh"]))

    def test_failed(self):
        """실패한 뒤"""
        self.scope(1)
        self.assert_kept(self.merge_new({"a.sh": "echo 2\n"})[0])

    def gone(self, code, word):
        self.scope(code)
        head, _ = self.merge_new({"a.sh": "echo 2\n"})
        self.assertEqual(self.results("merged")[-1], word)
        self.assert_not_sent("FAIL")
        self.assert_kept(head)

    def test_dropped(self):
        """대기열에서 빠진(75) 뒤. FAIL이 아님"""
        self.gone(75, "DROPPED")

    def test_superseded(self):
        """대기열에서 거둬진(76) 뒤. FAIL이 아님"""
        self.gone(76, "SUPERSEDED")

    def test_no_disk(self):
        """디스크 여유가 모자라 돌지 못한 뒤"""
        head = self.commit(self.work, {"a.sh": "echo 2\n"})
        self.done()
        self.settings(HERDR_MIN_DISK_GB="99999999")
        self.assertEqual(self.merged(head), [])
        self.assertTrue(self.sent("t9", "디스크 여유 부족"))
        self.settings(HERDR_MIN_DISK_GB="0")
        self.assert_kept(head)

    def test_killed(self):
        """도는 중에 강제로 끝난 뒤"""
        self.scope("hang")
        head = self.commit(self.work, {"a.sh": "echo 2\n"})
        self.done()
        git(self.repo, "merge", "-q", "--ff-only", head)
        self.assertEqual(self.report("[병합완료] T-01 %s x" % head[:12])[0], 0)
        wait_until("범위 검사가 돎", self.given)
        for pid in self.background():
            os.kill(pid, signal.SIGKILL)
        self.background_done()
        self.assert_kept(head)

    def test_failed_full_check(self):
        """넓혀 돈 전체 검사가 실패한 뒤"""
        self.scope(4)
        self.settings(HERDR_CHECK_HEAVY_CMD="false")
        head, _ = self.merge_new({"a.sh": "echo 2\n"})
        self.assertTrue(self.sent("t9", "병합 뒤 전체 검사 FAIL " + head[:12]))
        self.assert_kept(head)

    def test_passed_then_failed(self):
        """통과했던 커밋이 뒤에 실패했으면 덮인 지점이 아님"""
        head, _ = self.merge_new({"a.sh": "echo 2\n"})
        seed(self, "FAIL", head, at=9999999998)
        self.assert_kept(head)

    def test_not_reported(self):
        """[병합완료] 없이 기본 브랜치에 든 코드 커밋도 다음 범위에 들어감(S6)"""
        quiet = self.main_commit({"b.sh": "echo quiet\n"})
        head, ran = self.merge_new({"a.sh": "echo 2\n"})
        self.assertEqual(ran, ["scope"])
        self.assertNotEqual(quiet, head)
        self.assertEqual(self.given(), [{"base": self.base, "tasks": "%s..%s" % (self.base, head), "files": ["a.sh", "b.sh"]}])

    def test_only_merge_reports_split_the_tasks(self):
        """한 작업이 [완료]를 두 번 보냈어도 [병합완료]까지가 그 작업의 범위"""
        self.change()
        self.done()
        head, _ = self.merge_new()
        self.assertEqual(self.given()[-1]["tasks"], "%s..%s" % (self.base, head))

    def test_not_reported_after_the_last(self):
        """보고하지 않은 커밋이 위에 있으면 그것도 끝 범위로 넘김(S6)"""
        head = self.change()
        self.done()
        git(self.repo, "merge", "-q", "--ff-only", head)
        quiet = self.commit(self.repo, {"b.sh": "echo quiet\n"})
        self.assertEqual(self.report("[병합완료] T-01 %s x" % head[:12])[0], 0)
        self.background_done()
        self.assertEqual(self.given()[-1]["tasks"], "%s..%s %s..%s" % (self.base, head, head, quiet))


class CoveredTest(ScopeCase):
    """덮인 지점에서 이어진 커밋은 병합 뒤 아무것도 돌지 않는다(S7)"""

    def assert_quiet(self, head, label):
        self.assertEqual(self.merged(head), [])
        text, = self.sent("t9", "[병합완료]")
        self.assertIn("x · " + label, text)
        self.assertNotIn("뒤에서", text)

    def own(self, head, base=None, word="SCOPED", notrun=""):
        seed(self, word, head, base or self.base, notrun=notrun)

    def test_pass(self):
        """PASS한 커밋"""
        head = self.change()
        self.assertEqual(self.check(cwd=self.work)[0], 0)
        self.assert_quiet(head, "검사 PASS " + head)

    def test_scoped(self):
        """덮인 지점부터 돈 SCOPED 커밋"""
        head = self.change()
        self.own(head)
        self.assert_quiet(head, "범위 검사 PASS %s · 범위: 서버 · 까닭: 바뀜" % head)

    def test_incomplete(self):
        """덮인 지점부터 돈 INCOMPLETE 커밋"""
        head = self.change()
        self.own(head, word="INCOMPLETE", notrun="크롬 없음")
        self.assert_quiet(head, "일부 미실행(통과 아님) %s · 범위: 서버 · 못 돌림: 크롬 없음 · 까닭: 바뀜" % head)

    def test_only_skipped_paths_differ(self):
        """그 커밋을 건너뛸 경로만 다른 커밋 위로 옮겨도 글까지 이어받음"""
        old = self.change()
        self.own(old, word="INCOMPLETE", notrun="크롬 없음")
        self.main_commit({"docs/a.md": "b\n"})
        head = head_of(self.work)
        self.assert_quiet(head, "일부 미실행(통과 아님) %s 이어받음 %s · 범위: 서버 · 못 돌림: 크롬 없음" % (head, old[:12]))

    def test_base_differs_only_in_skipped_paths(self):
        """범위의 기준이 덮인 지점과 건너뛸 경로만 달라도 이어진 것으로 봄"""
        base = self.main_commit({"docs/a.md": "b\n"})
        head = self.change()
        self.own(head, base)
        self.assert_quiet(head, "범위 검사 PASS " + head)

    def test_docs_on_top(self):
        """덮인 지점 위에 건너뛸 경로만 바꾼 커밋"""
        self.settings(HERDR_CHECK_DOCS_LIGHT="1")
        head, _ = self.merge_new()
        head, ran = self.merge_new({"docs/a.md": "c\n"})
        self.assertEqual(ran, [])
        self.assertIn("문서만 검사 PASS " + head, self.sent("t9", "[병합완료]")[-1])
        self.assertNotIn("뒤에서", self.sent("t9", "[병합완료]")[-1])

    def test_uncovered_base(self):
        """기준이 덮인 지점이 아니면 덮인 지점부터 다시 돎"""
        base = self.main_commit({"b.sh": "echo quiet\n"})
        head = self.change()
        self.own(head, base)
        self.assertEqual(self.merged(head), ["scope"])
        self.assertEqual(self.given()[-1]["base"], self.base)
        self.assertRegex(self.sent("t9", "[병합완료]")[0], "범위 검사 PASS %s .* · 범위 검사는 뒤에서" % head)

    def test_other_code(self):
        """코드가 다른 커밋은 이어받지 않음"""
        self.own(self.change())
        self.main_commit({"b.sh": "echo c\n"})
        self.assertEqual(self.check_state("--status-of", head_of(self.work)), "NONE")

    def test_uncommitted_tree(self):
        """커밋 안 된 변경이 있던 트리의 기록은 이어받지 않음"""
        self.own(self.change() + "+dirty")
        self.again()
        self.assertEqual(self.check_state("--status-of", head_of(self.work)), "NONE")

    def test_failed_later(self):
        """뒤에 실패한 커밋의 기록은 이어받지 않음"""
        head = self.change()
        self.own(head)
        seed(self, "FAIL", head, at=1001, role="worker-8")
        self.again()
        self.assertEqual(self.check_state("--status-of", head_of(self.work)), "NONE")

    def test_failed_in_the_same_second(self):
        """같은 초에 통과와 실패가 있으면 차례를 알 수 없어 덮인 것으로 보지 않음"""
        head = self.change()
        self.own(head)
        seed(self, "FAIL", head, role="worker-8")
        self.assertEqual(self.check_state("--merged-of", head), "SCOPE " + self.base)

    def test_failed_commit_does_not_take_a_twin(self):
        """다른 역할의 검사가 실패한 커밋은 트리가 같은 커밋의 PASS를 이어받지 않고 다시 돎"""
        seed(self, "PASS", self.change())
        self.again()
        seed(self, "FAIL", head_of(self.work), role="worker-8")
        self.assertEqual((self.check(cwd=self.work)[0], self.ran()), (0, FULL))

    def test_narrow_record_on_a_covered_tree(self):
        """좁은 검사만 거친 커밋이라도 덮인 커밋과 트리가 같으면 아무것도 안 돎"""
        self.own(self.change())
        self.again()
        head = head_of(self.work)
        seed(self, "NARROW", head)
        self.assertEqual(self.merged(head), [])

    def test_called_directly(self):
        """덮인 커밋에서 --merged를 바로 불러도 돌지 않고, 커밋 안 된 변경이 있으면 거절함"""
        seed(self, "SCOPED", self.commit(self.repo, {"b.sh": "echo c\n"}), self.base)
        self.assertEqual((self.check("--merged")[0], self.ran()), (0, []))
        (self.repo / "a.sh").write_text("echo dirty\n")
        self.assertEqual((self.check("--merged")[0], self.ran()), (2, []))

    def test_base_going_in_a_circle(self):
        """기록의 기준이 서로를 가리켜도 끝나고, 덮인 것으로 보지 않음"""
        base = self.main_commit({"b.sh": "echo quiet\n"})
        head = self.change()
        self.own(head, base)
        self.own(base, head)
        self.assertEqual(self.merged(head), ["scope"])
        self.assertEqual(self.given()[-1]["base"], self.base)


class NotRunTest(ScopeCase):
    """일부 미실행(77)은 통과가 아니다(S8)"""

    def test_scope(self):
        """병합 뒤 범위 검사가 77이면 INCOMPLETE로 적고 못 돌린 것을 알림"""
        self.scope(77, CHOSEN + "notrun\t앱 시험: 크롬 없음\n")
        head, ran = self.merge_new()
        self.assertEqual((ran, self.results("merged")[-1]), (["scope"], "INCOMPLETE"))
        text, = self.sent("t9", "일부 미실행(통과 아님) " + head)
        self.assertIn("범위: 서버/급여 · 못 돌림: 앱 시험: 크롬 없음", text)
        self.assert_not_sent("병합 뒤 범위 검사 PASS")
        self.assertEqual(self.merge_new({"b.sh": "echo 2\n"})[1], ["scope"])
        self.assertEqual(self.given()[-1]["base"], head)

    def test_without_the_line(self):
        """notrun이 없으면 FAIL"""
        self.scope(77)
        self.merge_new()
        self.assertEqual(self.results("merged")[-1], "FAIL")

    def test_full_check(self):
        """전체 검사는 가벼운 단계가 77이어도 무거운 단계까지 돌고 둘의 못 돌린 것을 함께 적음"""
        self.settings(HERDR_CHECK_CMD=self.full_step("light", "린트"), HERDR_CHECK_HEAVY_CMD=self.full_step("heavy", "앱 시험"))
        head = self.change()
        code, _, err = self.check(cwd=self.work)
        self.assertEqual((code, self.ran(), self.results()), (77, FULL, ["INCOMPLETE"]), err)
        self.assertNotIn("검사 PASS", err)
        self.assertEqual(self.check_state(cwd=self.work), "INCOMPLETE %s 범위: 전체 · 못 돌림: 린트 앱 시험" % head)

    def test_full_check_step_without_the_line(self):
        """전체 검사의 어느 단계든 77인데 notrun이 없으면 FAIL"""
        self.settings(HERDR_CHECK_CMD=self.full_step("light", "린트"), HERDR_CHECK_HEAVY_CMD=self.full_step("heavy", ""))
        self.change()
        self.assertEqual(self.check(cwd=self.work)[0], 1)
        self.assertEqual(self.results(), ["FAIL"])

    def test_full_check_failure_wins(self):
        """가벼운 단계가 77이고 무거운 단계가 실패하면 FAIL"""
        self.settings(HERDR_CHECK_CMD=self.full_step("light", "린트"), HERDR_CHECK_HEAVY_CMD="false")
        self.change()
        self.assertEqual(self.check(cwd=self.work)[0], 1)
        self.assertEqual(self.results(), ["FAIL"])

    def incomplete_full(self):
        self.settings(HERDR_CHECK_HEAVY_CMD=self.full_step("heavy", "앱 시험"))

    def test_merge_wait(self):
        """[병합대기]는 가지 않고 사용자 승인을 받으라고 알림. 다시 보내도 같음"""
        self.settings(HERDR_MERGE_MODE="user")
        self.incomplete_full()
        head = self.change()
        self.done()
        self.assertEqual(self.report("[병합대기] T-01 pr", cwd=self.work)[0], 0)
        self.background_done()
        text, = self.sent("t33", "일부 미실행(통과 아님) " + head)
        self.assertIn("[승인요청]", text)
        code, _, err = self.report("[병합대기] T-01 pr", cwd=self.work)
        self.assertEqual(code, 1)
        self.assertIn("[승인요청]", err)
        self.assert_not_sent("[병합대기] T-01")
        self.assert_not_sent("· 검사 PASS")

    def test_merge_wait_needs_more_than_a_scope(self):
        """SCOPED인 커밋의 [병합대기]는 전체 검사 뒤에 감"""
        self.settings(HERDR_MERGE_MODE="user")
        head = self.change()
        seed(self, "SCOPED", head, self.base, role=self.ROLE)
        self.assertEqual(self.report("[병합대기] T-01 pr", cwd=self.work)[0], 0)
        self.background_done()
        self.assert_sent("t9", "[병합대기] T-01 pr · 검사 PASS " + head)
        self.assertEqual(self.ran(), FULL)

    def test_done_of_a_single_task(self):
        """묶음이 아닌 작업의 관문이 전체 검사까지 넓어져 일부 미실행이면 [완료]가 가지 않음"""
        self.incomplete_full()
        self.ends(4)
        self.settings(HERDR_CHECK_AFFECTED_CMD="")
        head = self.change()
        self.assertIn("[승인요청]", self.done(code=1))
        self.done("--bg")
        self.assertIn("[승인요청]", self.sent("t33", "일부 미실행(통과 아님) " + head)[0])
        self.assert_not_sent("[완료] T-01")

    def test_scoped_is_not_enough_for_a_single_task(self):
        """묶음이 아닌 작업은 SCOPED 기록이 있어도 좁은 검사를 돎"""
        head = self.change()
        seed(self, "SCOPED", head, self.base)
        self.done()
        self.assert_sent("t9", "[완료] T-01 x · 좁은 검사 PASS %s · 묶음 검사 전" % head)

    def test_merged_after_a_full_check(self):
        """기록 없는 커밋의 [병합완료]는 전체 검사가 일부 미실행이어도 가고, 다음 병합은 그 커밋부터 봄"""
        self.incomplete_full()
        head = self.change()
        self.assertEqual(self.merged(head), FULL)
        self.assert_sent("t9", "[병합완료] T-01 %s x · 일부 미실행(통과 아님) %s · 범위: 전체 · 못 돌림: 앱 시험" % (head[:12], head))
        self.assertEqual(self.merge_new({"b.sh": "echo 2\n"})[1], ["scope"])
        self.assertEqual(self.given()[-1]["base"], head)

    def test_affected_without_batches(self):
        """묶음 검사를 켜지 않아도 영향 검사의 77은 AFFECTED로 두고 못 돌린 것을 붙임"""
        self.settings(HERDR_CHECK_NARROW_CMD="", HERDR_CHECK_AFFECTED_CMD=self.narrow)
        self.ends(77, "notrun\t크롬 없음\n")
        head = self.change()
        self.done()
        self.assert_sent("t9", "[완료] T-01 x · 영향 검사 PASS %s · 못 돌림: 크롬 없음" % head)

    def test_comments_only(self):
        """주석만 바뀐 작업의 가벼운 단계가 77이면 COMMENTS로 두고 못 돌린 것을 붙임"""
        self.settings(HERDR_CHECK_COMMENT_ONLY_CMD=self.judge, HERDR_CHECK_CMD=self.full_step("light", "린트"))
        head = self.commit(self.work, {"a.sh": "# two\necho a\n"})
        self.done()
        self.assert_sent("t9", "[완료] T-01 x · 주석만 검사 PASS %s · 못 돌림: 린트" % head)

    def test_comments_do_not_hide_what_was_not_run(self):
        """앞 PASS 뒤로 주석만 바뀌었어도 가벼운 단계가 77이면 그 PASS를 이어받지 않음"""
        self.change()
        self.assertEqual(self.check(cwd=self.work)[0], 0)
        self.settings(HERDR_CHECK_COMMENT_ONLY_CMD=self.judge, HERDR_CHECK_CMD=self.full_step("light", "린트"))
        head = self.commit(self.work, {"a.sh": "# two\necho 1\n"})
        self.assertEqual(self.check(cwd=self.work)[0], 77)
        self.assertRegex(self.check_state(cwd=self.work), "^INCOMPLETE " + head)

    def test_report_ledger_has_the_commit(self):
        """보고 기록의 SHA 칸이 두 낱말에서도 채워짐"""
        for word in "SCOPED", "INCOMPLETE":
            head = self.change()
            seed(self, word, head, self.base, notrun="크롬")
            self.merged(head)
            self.assertEqual(self.ledger("reports")[-1][4:7], ["병합완료", "T-01", head])


class FullStillFullTest(ScopeCase):
    """인자 없는 herdr-check는 전체 검사다(S9)"""

    def test_after_a_scope_check(self):
        """SCOPED·INCOMPLETE 기록이 있어도 전체 검사를 돌아 PASS를 남김"""
        for word in "SCOPED", "INCOMPLETE":
            with self.subTest(word):
                head = self.change()
                seed(self, word, head, self.base, role=self.ROLE, notrun="크롬")
                before = len(self.ran())
                self.assertEqual(self.check(cwd=self.work)[0], 0)
                self.assertEqual(self.ran()[before:], FULL)
                self.assertEqual(self.check_state(cwd=self.work), "PASS " + head)

    def test_twin_is_not_a_pass(self):
        """트리가 같은 커밋의 SCOPED로 전체 검사를 줄이지 않음"""
        head = self.change()
        seed(self, "SCOPED", head, self.base)
        self.again()
        self.assertEqual(self.check(cwd=self.work)[0], 0)
        self.assertEqual(self.ran(), FULL)

    def test_while_a_scope_check_runs(self):
        """같은 커밋의 범위 검사가 도는 중이면 끝나기를 기다릴 뿐 그 SCOPED를 쓰지 않음"""
        self.scope("hang")
        self.commit(self.repo, {"a.sh": "echo 2\n"})
        first = self.start("bin/herdr-check", "--merged")
        wait_until("범위 검사가 돎", self.given)
        second = self.start("bin/herdr-check")
        wait_until("기다림", lambda: "이미 돌고 있다" in second.out + second.err)
        (self.tmp / "go").touch()
        self.assertEqual((first.finish(), second.finish(), self.ran()), (0, 0, ["scope"] + FULL))

    def test_pass_beats_a_later_scope(self):
        """다른 역할의 PASS가 있으면 뒤에 INCOMPLETE가 적혔어도 PASS로 답함"""
        head = self.change()
        self.assertEqual(self.check(cwd=self.work, HERDR_ROLE="worker-8")[0], 0)
        seed(self, "INCOMPLETE", head, self.base, at=9999999999, notrun="크롬")
        self.assertRegex(self.check_state("--status-of", head), "^PASS " + head)


class ScopeBatchTest(Scoped, BatchCase):
    """검사 묶음의 범위 검사"""

    def setUp(self):
        super().setUp()
        self.turn_on()
        self.cover()
        self.a = self.judged("A-01", {"a.sh": "a2\n"}, {"c.sh": "c\n"})
        self.b = self.judged("B-01", {"b.sh": "b2\n"})
        self.base = head_of(self.repo)

    def both(self):
        self.order(("A-01", self.a), ("B-01", self.b))
        return self.join(self.a, self.b)

    def merge(self):
        """묶음을 병합하고 보고한 뒤에 돈 것"""
        before = len(self.ran())
        git(self.repo, "merge", "-q", "--ff-only", "join")
        self.assertEqual(self.report("[병합완료] M-01 %s x" % head_of(self.repo)[:12])[0], 0)
        self.background_done()
        return self.ran()[before:]

    def test_each_task(self):
        """--batch가 작업마다의 커밋 범위를 넘기고 고른 범위만 돎(S4)"""
        head = self.both()
        a_end = git(self.work, "rev-parse", "HEAD~1").strip()
        self.assertEqual(self.batch_check(0), ["scope"])
        self.assertEqual(self.batch_check(0), [])
        self.assertEqual(self.given(), [{"base": self.base, "tasks": "%s..%s %s..%s" % (self.base, a_end, a_end, head),
                                         "files": ["a.sh", "b.sh", "c.sh"]}])
        self.assertRegex(self.check_state(cwd=self.work), "^SCOPED %s 범위: 서버/급여 · 까닭: 급여 모듈이 바뀜$" % head)

    def test_stacked_task(self):
        """쌓은 작업의 범위는 앞 작업을 뺀 자기 커밋(S4)"""
        top = self.judged("C-01", {"c.sh": "c3\n"}, start="a-01")
        self.order(("A-01", self.a), ("C-01", top))
        self.join("main.." + top)
        self.assertEqual(self.batch_check(0), ["scope"])
        self.assertEqual(self.given()[0]["tasks"], "%s..%s %s..%s" % (self.base, git(self.work, "rev-parse", "HEAD~1").strip(),
                                                                    git(self.work, "rev-parse", "HEAD~1").strip(), head_of(self.work)))

    def assert_done(self, *options):
        head = self.both()
        self.done(*options)
        self.assert_sent("t9", "[완료] M-01 x · 묶음 확인(A-01 B-01) · 범위 검사 PASS %s · 범위: 서버/급여 · 까닭: 급여 모듈이 바뀜" % head)
        self.assertEqual((self.verifications(), self.ran()), (self.verified, ["scope"]))

    def test_done_and_merged(self):
        """[완료]에 범위와 까닭이 붙고, 병합 뒤에는 아무것도 돌지 않음(S2·S7)"""
        self.assert_done()
        self.assertEqual(self.merge(), [])

    def test_done_in_background(self):
        """--bg도 같음(S2)"""
        self.assert_done("--bg")

    def test_moved_over_docs(self):
        """문서 커밋 위로 옮겨 넣어도 다시 돌지 않음(S7)"""
        self.both()
        self.batch_check(0)
        self.commit(self.repo, {"docs/s.md": "s\n"})
        git(self.work, "rebase", "-q", "main")
        self.assertEqual(self.batch_check(0), [])
        self.assertEqual(self.merge(), [])

    def test_moved_over_code(self):
        """코드 커밋 위로 옮겼으면 다시 돌고, 병합 뒤에는 그 커밋까지 봄"""
        self.both()
        self.batch_check(0)
        quiet = self.commit(self.repo, {"z.sh": "z\n"})
        git(self.work, "rebase", "-q", "main")
        self.assertEqual(self.batch_check(0), ["scope"])
        self.assertEqual(self.given()[-1]["base"], quiet)
        self.assertEqual(self.merge(), ["scope"])
        self.assertEqual((self.given()[-1]["base"], self.given()[-1]["files"]), (self.base, ["a.sh", "b.sh", "c.sh", "z.sh"]))

    def test_widened(self):
        """4면 전체 검사로 넘어가 PASS(S3)"""
        self.scope(4)
        head = self.both()
        self.assertEqual(self.batch_check(0), ["scope", "light", "heavy"])
        self.done()
        self.assert_sent("t9", "[완료] M-01 x · 묶음 확인(A-01 B-01) · 검사 PASS " + head)

    def test_incomplete(self):
        """일부 미실행이어도 묶음의 [완료]는 가고 PASS라고 적지 않음(S8)"""
        self.scope(77, "scope\t서버\nnotrun\t크롬 없음\n")
        head = self.both()
        self.done()
        self.assert_sent("t9", "[완료] M-01 x · 묶음 확인(A-01 B-01) · 일부 미실행(통과 아님) %s · 범위: 서버 · 못 돌림: 크롬 없음" % head)
        ran = self.ran()
        self.assertEqual((self.check("--batch", "M-01", cwd=self.work)[0], self.ran()), (77, ran))
        self.assertEqual(self.merge(), [])

    def test_failure(self):
        """실패하면 보내지 않고, 실패 알림에 범위와 까닭이 붙음(S2)"""
        self.scope(1)
        self.both()
        self.done("--bg")
        self.assert_not_sent("[완료] M-01")
        note, = self.sent("t9", "검사 FAIL")
        self.assertIn("범위: 서버/급여 · 까닭: 급여 모듈이 바뀜", note)

    def test_resolved_conflict(self):
        """판정과 달라져 작업의 경계를 모르면 전체 검사"""
        self.order(("A-01", self.a), ("B-01", self.b), extra="독립 검증: 합친 것")
        self.join(self.a, self.b)
        self.commit(self.work, {"b.sh": "b3\n"})
        self.assertEqual(self.batch_check(0), FULL)

    def test_merge_wait(self):
        """SCOPED인 묶음의 [병합대기]는 전체 검사 뒤에 감"""
        self.settings(HERDR_MERGE_MODE="user")
        head = self.both()
        self.batch_check(0)
        self.assertEqual(self.report("[병합대기] M-01 pr", cwd=self.work)[0], 0)
        self.background_done()
        self.assert_sent("t9", "[병합대기] M-01 pr · 묶음 확인(A-01 B-01) · 검사 PASS " + head)
        self.assertEqual(self.ran(), ["scope", "light", "heavy"])

    def told(self, **texts):
        """그 글들을 남긴 묶음의 [완료]에 붙은 글"""
        self.scope(77, "".join("%s\t%s\n" % pair for pair in texts.items()))
        for path in self.handoff.glob(".*.check"):
            path.unlink()  # 앞 묶음의 기록을 이어받지 않게
        self.join(self.a, self.b, name="told%d" % len(self.ran()))
        self.done()
        text = self.sent("t9", "[완료] M-01")[-1].split("(통과 아님) ", 1)[1].rsplit(" (%s " % self.ROLE, 1)[0]
        return text.split(" · ")[1:]

    def test_length(self):
        """범위·까닭·못 돌림을 합쳐 400글자까지 싣고, 못 돌린 것부터 남김"""
        self.order(("A-01", self.a), ("B-01", self.b))
        self.assertEqual(self.told(scope="가" * 200, why="나" * 100, notrun="다" * 100),
                         ["범위: " + "가" * 200, "못 돌림: " + "다" * 100, "까닭: " + "나" * 100])
        self.assertEqual(self.told(scope="가" * 300, why="나" * 10, notrun="다" * 101),
                         ["범위: " + "가" * 299 + "…", "못 돌림: " + "다" * 101, "까닭: …"])


class OffTest(NarrowCase):
    """HERDR_CHECK_SCOPE_CMD가 비면 묶음 검사만 있을 때와 같다(S1)"""

    def test_full_after_merge(self):
        """병합 뒤에는 전체 검사이고 글도 같음"""
        head = self.change()
        self.done()
        self.assertEqual(self.merged(head), FULL)
        self.assert_sent("t9", "[병합완료] T-01 %s x · 좁은 검사 PASS %s · 묶음 검사 전 · 전체 검사는 뒤에서" % (head[:12], head))

    def test_77_of_the_full_check(self):
        """전체 검사의 77은 FAIL이고 결과 파일을 주지 않음"""
        self.settings(HERDR_CHECK_CMD="'echo ${HERDR_SCOPE_RESULT:-none} >>%s; exit 77'" % self.run_log)
        self.change()
        self.assertEqual(self.check(cwd=self.work)[0], 1)
        self.assertEqual((self.ran(), self.results()), (["none"], ["FAIL"]))

    def test_modes_refused(self):
        """--merged와 --merged-of는 돌지 않음"""
        for args in ["--merged"], ["--merged-of", self.base]:
            self.assertEqual(self.check(*args)[0], 2)
        self.assertEqual(self.ran(), [])

    def test_usage(self):
        """칸이 켜져 있을 때만 사용법에 --merged가 있음"""
        for command in "true", "":
            self.settings(HERDR_CHECK_SCOPE_CMD=command)
            self.assertEqual("--merged" in self.check("--bogus")[2], bool(command))

    def test_old_scope_record(self):
        """켰을 때 남은 SCOPED 기록을 이어받지 않고, 병합 뒤 전체 검사를 돎"""
        head = self.change()
        seed(self, "SCOPED", head, self.base, role=self.ROLE)
        self.assertIn("heavy", self.merged(head))

    def test_old_scope_record_of_a_twin(self):
        """트리가 같은 커밋에 남은 SCOPED 기록도 이어받지 않음"""
        seed(self, "SCOPED", self.change(), self.base)
        self.again()
        self.assertEqual(self.check_state("--status-of", head_of(self.work)), "NONE")


class SettingTest(unittest.TestCase):
    def test_empty_by_default(self):
        """harness.env에 빈 새 설정 칸"""
        self.assertIn("HERDR_CHECK_SCOPE_CMD=", lines(installed.project / ".agents/harness.env"))

    def test_completion_needs_a_full_pass(self):
        """Orchestrator의 완료 선언 조건이 전체 PASS만 받고, 일부 미실행은 사용자에게 물음(S10)"""
        text = (installed.project / ".agents/skills/running-herdr-autopilot/references/orchestrator.md").read_text(encoding="utf-8")
        rule = next(line for line in text.split("## 8. 완료 선언", 1)[1].splitlines() if line.startswith("- 전체 검사:"))
        for word in "`범위 검사 PASS`", "`일부 미실행(통과 아님)`", "`INCOMPLETE`", "`[승인요청]`", "`PASS`":
            self.assertIn(word, rule)


class SyncTest(installed.HarnessCase):
    def test_added(self):
        """harness sync가 빠진 새 칸을 덧붙임(S1)"""
        folder = self.installed()
        env = folder / ".agents/harness.env"
        env.write_text("".join(line for line in env.read_text(encoding="utf-8").splitlines(True) if not line.startswith("HERDR_CHECK_SCOPE_CMD=")), encoding="utf-8")
        self.harness("sync", folder)
        self.assertIn("HERDR_CHECK_SCOPE_CMD=", lines(env))


class FlowTest(FlowCase):
    def test_new_words(self):
        """흐름 측정의 역할별 요약에 두 낱말의 칸이 있음"""
        self.ledgers(checks=ledger(CHECKS, CHECK_ROWS + "3000 x worker-1 s sha4 SCOPED 2\n3100 x worker-1 s sha5 INCOMPLETE 2\n3200 x worker-1 s sha6 INCOMPLETE 2\n"))
        text = [line for line in self.flow() if line.split()[:1] in (["역할"], ["worker-1"])]
        head, row = [line.replace("일부 미실행", "일부미실행").split() for line in text[-2:]]
        self.assertEqual((dict(zip(head, row))["범위"], dict(zip(head, row))["일부미실행"]), ("1", "2"))


if __name__ == "__main__":
    unittest.main()
