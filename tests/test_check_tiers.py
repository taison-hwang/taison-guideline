"""설치된 herdr-check·herdr-report가 문서만·주석만 바뀐 작업을 무거운 검사 없이 통과시키고, 그 기록을 전체 검사 PASS로 치지 않는지 확인한다.

실행: python3 -B tests/test_check_tiers.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
"""
import unittest

import installed_project as installed
from installed_project import git, lines, read, wait_until
from test_flow_report import CHECK_ROWS, CHECKS, FlowCase, ledger

setUpModule = installed.setUpModule

# 받은 기준과 파일을 적고, 줄 머리 #을 뺀 내용이 모두 기준과 같으면 0
JUDGE = '''#!/usr/bin/env bash
base=$1; shift
printf '%s\\n' "$base" "$@" >>"$(dirname "$0")/judge.log"
for f; do cmp -s <(git show "$base:$f" | grep -v '^#') <(grep -v '^#' "$f") || exit 1; done
'''


class SkipPathsTest(installed.CheckCase):
    """HERDR_CHECK_SKIP_PATHS의 '!' 제외. 앞 PASS를 이어받는지로 본다"""

    def state_after(self, skip, name):
        self.settings(HERDR_CHECK_CMD="true", HERDR_CHECK_SKIP_PATHS='"%s"' % skip)
        self.assertEqual(self.check()[0], 0)
        self.commit(self.repo, {"docs/keep.md": "k\n"})
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        self.commit(self.repo, {name: "x\n"})
        return self.check_state().split(" ")[0]

    def test_not_excluded(self):
        """제외에 맞지 않는 문서는 건너뜀"""
        self.assertEqual(self.state_after("docs/* *.md !docs/api/*", "docs/a.md"), "PASS")

    def test_excluded(self):
        """제외에 맞으면 다른 glob에 맞아도 건너뛰지 않음"""
        self.assertEqual(self.state_after("docs/* *.md !docs/api/*", "docs/api/x.md"), "NONE")

    def test_order_does_not_matter(self):
        """제외를 앞에 적어도 같음"""
        self.assertEqual(self.state_after("!docs/api/* docs/* *.md", "docs/api/x.md"), "NONE")

    def test_excluded_name_that_git_quotes(self):
        """git이 따옴표 치는 이름(한글)도 제외에 맞음"""
        self.assertEqual(self.state_after("* !src/*", "src/한글.txt"), "NONE")

    def test_only_excluded(self):
        """제외만 적으면 건너뛸 경로가 없음"""
        self.assertEqual(self.state_after("!src/*", "docs/a.md"), "NONE")

    def test_without_exclusion_as_before(self):
        """'!' 낱말이 없으면 따옴표 치는 이름의 판단도 전과 같음"""
        self.assertEqual(self.state_after("docs/* [!a]*.md", "docs/한글.md"), "NONE")


class TierCase(installed.CheckCase):
    """검사 명령마다 돈 것을 run.log에 한 줄씩 남긴다. 작업 worktree는 work, 기준은 main이다"""
    ROLE, TERMINAL, CACHE = "worker-3", "t33", "cache"

    def setUp(self):
        super().setUp()
        self.run_log, self.judge_log = self.tmp / "run.log", self.tmp / "judge.log"
        judge = self.write("judge.sh", JUDGE)
        judge.chmod(0o755)
        self.judge = '"%s {base} {files}"' % judge
        self.env.update(HERDR_HEAVY_DIR=str(self.tmp / "heavy"), HERDR_HEAVY_POLL="0.1")
        self.settings(HERDR_CHECK_CMD=self.step("light"), HERDR_CHECK_HEAVY_CMD=self.step("heavy"), HERDR_CHECK_FILE_CMD=self.step("file {files}"),
                      HERDR_CHECK_AFFECTED_CMD=self.step("affected {files}"), HERDR_CHECK_SKIP_PATHS='"docs/* *.md !docs/api/*"')
        self.base = self.commit(self.repo, {"a.sh": "# one\necho a\n", "b.sh": "# b\necho b\n", "docs/a.md": "a\n", "docs/old.md": "o\n"})
        self.work = self.worktree("work")

    def step(self, name, then="true"):
        return '"echo %s >>%s; %s"' % (name, self.run_log, then)

    def ran(self):
        return read(self.run_log).splitlines() if self.run_log.exists() else []

    def affected(self, base="main", code=0, **options):
        """관문 검사를 돌리고 (돈 것, 기록의 낱말)을 낸다"""
        found, _, err = self.check("--affected", base, cwd=self.work, **options)
        self.assertEqual(found, code, err)
        return self.ran(), self.check_state(cwd=self.work).split(" ")[0]

    def results(self, role=None):
        return [row[5] for row in self.ledger("checks")[1:] if row[2] == (role or self.ROLE)]

    def merged_check(self):
        """기본 브랜치 HEAD에서 병합 뒤 검사를 돌리고 이번에 돈 것을 낸다"""
        before = len(self.ran())
        code, _, err = self.check(HERDR_ROLE="merged")
        self.assertEqual(code, 0, err)
        return self.ran()[before:]


class DocsTest(TierCase):
    """문서만 단계"""

    def setUp(self):
        super().setUp()
        self.settings(HERDR_CHECK_DOCS_LIGHT="1")

    def test_only_file_check(self):
        """건너뛸 경로만 바뀌면 앞선 PASS가 없어도 빠른 파일 검사만 돌고 DOCS로 기록"""
        self.commit(self.work, {"docs/a.md": "b\n", "README.md": "r\n"})
        self.assertEqual(self.affected(), (["file README.md docs/a.md"], "DOCS"))
        self.assertEqual(self.results(), ["DOCS"])

    def test_without_file_command(self):
        """빠른 파일 검사가 없으면 아무것도 돌지 않고 DOCS로 기록"""
        self.settings(HERDR_CHECK_FILE_CMD="")
        self.commit(self.work, {"docs/a.md": "b\n"})
        self.assertEqual(self.affected(), ([], "DOCS"))

    def test_files_given(self):
        """빠른 파일 검사에는 지운 파일을 빼고 한글 이름은 그대로 넘김"""
        self.commit(self.work, {"docs/old.md": None, "docs/한글.md": "x\n"})
        self.assertEqual(self.affected(), (["file docs/한글.md"], "DOCS"))

    def test_file_check_failure(self):
        """빠른 파일 검사가 실패하면 FAIL"""
        self.settings(HERDR_CHECK_FILE_CMD='"false {files}"')
        self.commit(self.work, {"docs/a.md": "b\n"})
        self.assertEqual(self.affected(code=1), ([], "FAIL"))

    def test_not_run_twice(self):
        """같은 커밋을 다시 검사하지 않음"""
        self.commit(self.work, {"docs/a.md": "b\n"})
        self.affected()
        self.assertEqual(self.affected(), (["file docs/a.md"], "DOCS"))

    def assert_code(self, files):
        self.assertEqual(self.affected(), (["affected " + files], "AFFECTED"))

    def test_with_code(self):
        """코드가 하나라도 있으면 영향 검사"""
        self.commit(self.work, {"docs/a.md": "b\n", "a.sh": "echo c\n"})
        self.assert_code("a.sh docs/a.md")

    def test_code_in_an_earlier_commit(self):
        """앞 커밋에 코드가 있으면 마지막 커밋이 문서뿐이어도 영향 검사"""
        self.commit(self.work, {"a.sh": "echo c\n"})
        self.commit(self.work, {"docs/a.md": "b\n"})
        self.assert_code("a.sh docs/a.md")

    def test_deleted_code(self):
        """코드를 지우면 영향 검사"""
        self.commit(self.work, {"a.sh": None, "docs/a.md": "b\n"})
        self.assert_code("a.sh docs/a.md")

    def test_code_moved_into_docs(self):
        """코드를 건너뛸 경로로 옮기면 영향 검사"""
        git(self.work, "mv", "a.sh", "docs/a.sh")
        self.commit(self.work, {})
        self.assertEqual(self.affected()[1], "AFFECTED")

    def test_excluded_path(self):
        """제외한 경로를 바꾸면 영향 검사"""
        (self.work / "docs/api").mkdir()
        self.commit(self.work, {"docs/api/x.md": "x\n"})
        self.assert_code("docs/api/x.md")

    def test_hidden_submodule_change(self):
        """git 설정이 하위 모듈 변경을 숨겨도 코드 변경으로 봄"""
        git(self.repo, "config", "diff.ignoreSubmodules", "all")
        (self.work / "lib").mkdir()
        git(self.work, "update-index", "--add", "--cacheinfo", "160000,%s,lib" % self.base)
        (self.work / "docs/a.md").write_text("b\n")
        git(self.work, "commit", "-q", "-m", "bump", "docs/a.md", "-i")
        self.assertIn("lib", git(self.work, "ls-files"))
        self.assertEqual(self.affected()[1], "AFFECTED")

    def test_uncommitted_change(self):
        """커밋 안 된 변경이 있으면 적용하지 않음"""
        self.commit(self.work, {"docs/a.md": "b\n"})
        (self.work / "a.sh").write_text("echo c\n")
        self.assertEqual(self.check("--affected", "main", cwd=self.work)[0], 1)
        self.assertEqual((self.ran(), self.ledger("checks")), ([], []))

    def test_uncommitted_change_without_affected_command(self):
        """커밋 안 된 변경이 있고 영향 검사 명령이 없으면 전과 같이 전체 검사"""
        self.settings(HERDR_CHECK_AFFECTED_CMD="")
        self.commit(self.work, {"docs/a.md": "b\n"})
        (self.work / "a.sh").write_text("echo c\n")
        self.assertEqual(self.affected(), (["light", "heavy"], "PASS"))

    def test_nothing_changed(self):
        """바뀐 파일이 없으면 전과 같음"""
        self.assertEqual(self.affected(), ([], "AFFECTED"))

    def test_other_base(self):
        """가까운 기준의 DOCS 기록으로 더 먼 기준의 코드 변경을 건너뛰지 않음"""
        near = self.commit(self.work, {"a.sh": "echo c\n"})
        self.commit(self.work, {"docs/a.md": "b\n"})
        self.assertEqual(self.affected(near)[1], "DOCS")
        self.assertEqual(self.affected()[0][1:], ["affected a.sh docs/a.md"])

    def test_without_affected_command(self):
        """영향 검사 명령이 없어도 문서만이면 전체 검사를 돌지 않고, 코드면 돎"""
        self.settings(HERDR_CHECK_AFFECTED_CMD="")
        self.commit(self.work, {"docs/a.md": "b\n"})
        self.assertEqual(self.affected(), (["file docs/a.md"], "DOCS"))
        self.commit(self.work, {"a.sh": "echo c\n"})
        self.assertEqual(self.affected(), (["file docs/a.md", "light", "heavy"], "PASS"))

    def test_off(self):
        """설정이 비면 문서만 바뀌어도 영향 검사"""
        self.settings(HERDR_CHECK_DOCS_LIGHT="")
        self.commit(self.work, {"docs/a.md": "b\n"})
        self.assert_code("docs/a.md")


class CommentsTest(TierCase):
    """주석만 단계"""

    def setUp(self):
        super().setUp()
        self.settings(HERDR_CHECK_COMMENT_ONLY_CMD=self.judge)

    def test_only_light_steps(self):
        """주석만 바뀌면 가벼운 단계와 빠른 파일 검사만 돌고 COMMENTS로 기록"""
        self.commit(self.work, {"a.sh": "# two\necho a\n", "docs/a.md": "b\n"})
        self.assertEqual(self.affected(), (["light", "file a.sh docs/a.md"], "COMMENTS"))
        self.assertEqual(self.results(), ["COMMENTS"])
        self.assertEqual(lines(self.judge_log)[:-1], [self.base, "a.sh"])

    def test_code_changed(self):
        """판별 명령이 0이 아니면 영향 검사"""
        self.commit(self.work, {"a.sh": "# two\necho a\n", "b.sh": "# b\necho c\n"})
        self.assertEqual(self.affected(), (["affected a.sh b.sh"], "AFFECTED"))

    def test_judge_fails(self):
        """판별 명령을 부르지 못하면 영향 검사"""
        self.settings(HERDR_CHECK_COMMENT_ONLY_CMD='"no-such-command {files}"')
        self.commit(self.work, {"a.sh": "# two\necho a\n"})
        self.assertEqual(self.affected()[1], "AFFECTED")

    def test_judge_times_out(self):
        """판별 명령이 시간을 넘기면 영향 검사"""
        self.settings(HERDR_CHECK_COMMENT_ONLY_CMD='"sleep 30; true {files}"', HERDR_CHECK_TIMEOUT="1")
        self.commit(self.work, {"a.sh": "# two\necho a\n"})
        self.assertEqual(self.affected()[1], "AFFECTED")

    def assert_not_asked(self):
        """늘 주석만이라고 답하는 명령에도 묻지 않고 영향 검사를 돈다"""
        self.settings(HERDR_CHECK_COMMENT_ONLY_CMD='"echo asked >>%s; true {files}"' % self.judge_log)
        self.assertEqual(self.affected()[1], "AFFECTED")
        self.assertFalse(self.judge_log.exists())

    def test_added_file(self):
        """파일을 더하면 코드 변경"""
        self.commit(self.work, {"c.sh": "# c\n"})
        self.assert_not_asked()

    def test_deleted_file(self):
        """파일을 지우면 코드 변경"""
        self.commit(self.work, {"a.sh": "# two\necho a\n", "b.sh": None})
        self.assert_not_asked()

    def test_mode_change(self):
        """실행 권한만 바꿔도 코드 변경"""
        (self.work / "a.sh").chmod(0o755)
        self.commit(self.work, {})
        self.assert_not_asked()

    def test_docs_only(self):
        """문서만 단계를 켜지 않았으면 문서만 바뀐 작업은 전과 같음"""
        self.commit(self.work, {"docs/a.md": "b\n"})
        self.assert_not_asked()

    def test_light_step_fails(self):
        """가벼운 단계가 실패하면 FAIL이고 빠른 파일 검사는 돌지 않음"""
        self.settings(HERDR_CHECK_CMD=self.step("light", "false"))
        self.commit(self.work, {"a.sh": "# two\necho a\n"})
        self.assertEqual(self.affected(code=1), (["light"], "FAIL"))


class MergedCommentsTest(TierCase):
    """병합 뒤 검사의 이어받기(주석만)"""

    def setUp(self):
        super().setUp()
        self.settings(HERDR_CHECK_COMMENT_ONLY_CMD=self.judge)

    def test_inherits(self):
        """앞 PASS 뒤로 문서와 주석만 바뀌면 무거운 단계 없이 그 PASS를 이어받음"""
        self.merged_check()
        self.commit(self.repo, {"docs/a.md": "b\n"})
        head = self.commit(self.repo, {"a.sh": "# two\necho a\n"})
        self.assertEqual(self.merged_check(), ["light"])
        self.assertEqual(self.results("merged"), ["PASS", "INHERIT"])
        self.assertEqual(self.check_state("--status-of", head), "PASS %s 이어받음 %s" % (head, self.base[:12]))
        self.assertEqual(self.merged_check(), [])

    def test_code_between(self):
        """사이에 코드 변경이 있으면 전체 검사"""
        self.merged_check()
        self.commit(self.repo, {"b.sh": "# b\necho c\n"})
        self.commit(self.repo, {"a.sh": "# two\necho a\n"})
        self.assertEqual(self.merged_check(), ["light", "heavy"])

    def test_record_that_is_not_pass(self):
        """앞 기록이 COMMENTS·AFFECTED뿐이면 이어받지 않고 전체 검사"""
        self.commit(self.work, {"b.sh": "# b\necho c\n"})
        self.affected(HERDR_ROLE="merged")
        self.commit(self.work, {"a.sh": "# two\necho a\n"})
        self.check("--affected", "HEAD~1", cwd=self.work, HERDR_ROLE="merged")
        self.assertEqual(self.results("merged"), ["AFFECTED", "COMMENTS"])
        git(self.repo, "merge", "-q", "--ff-only", "work")
        self.commit(self.repo, {"a.sh": "# three\necho a\n"})
        self.assertEqual(self.merged_check(), ["light", "heavy"])

    def test_light_step_fails(self):
        """주석만 바뀌어도 가벼운 단계가 실패하면 FAIL"""
        self.merged_check()
        self.settings(HERDR_CHECK_CMD="false")
        head = self.commit(self.repo, {"a.sh": "# two\necho a\n"})
        self.assertEqual(self.check(HERDR_ROLE="merged")[0], 1)
        self.assertEqual(self.check_state(HERDR_ROLE="merged"), "FAIL " + head)

    def test_status_does_not_ask(self):
        """조회는 판별 명령을 부르지 않음"""
        self.merged_check()
        head = self.commit(self.repo, {"a.sh": "# two\necho a\n"})
        self.assertEqual(self.check_state(HERDR_ROLE="merged"), "NONE")
        self.assertEqual(self.check_state("--status-of", head, HERDR_ROLE="merged"), "NONE")
        self.assertFalse(self.judge_log.exists())


class GateTest(TierCase):
    """보고 관문에서 새 낱말의 다룸"""

    def setUp(self):
        super().setUp()
        self.settings(HERDR_CHECK_DOCS_LIGHT="1", HERDR_CHECK_COMMENT_ONLY_CMD=self.judge)

    def reported(self, message, *options, cwd=None):
        code, _, err = self.report(*options, message, cwd=cwd or self.work)
        self.assertEqual(code, 0, err)

    def docs(self):
        return self.commit(self.work, {"docs/a.md": "b\n"})

    def comments(self):
        return self.commit(self.work, {"a.sh": "# two\necho a\n"})

    def test_done(self):
        """[완료]: 문서만 검사 PASS를 붙여 보내고 보고 기록에 SHA를 남김"""
        head = self.docs()
        self.reported("[완료] T-01 x")
        self.assert_sent("t9", "[완료] T-01 x · 문서만 검사 PASS " + head)
        self.assertEqual(self.ran(), ["file docs/a.md"])
        self.assertEqual([row[4:7] for row in self.ledger("reports")[1:]], [["완료", "T-01", head]])

    def test_done_in_background(self):
        """[완료] --bg도 같음"""
        head = self.docs()
        self.reported("[완료] T-01 x", "--bg")
        self.background_done()
        self.assert_sent("t9", "[완료] T-01 x · 문서만 검사 PASS " + head)
        self.assertEqual(self.ran(), ["file docs/a.md"])

    def test_done_comments(self):
        """[완료]: 주석만 검사 PASS"""
        head = self.comments()
        self.reported("[완료] T-01 x")
        self.assert_sent("t9", "[완료] T-01 x · 주석만 검사 PASS " + head)
        self.assertEqual(self.ran(), ["light", "file a.sh"])

    def test_not_a_full_pass(self):
        """인자 없는 검사와 조회는 DOCS·COMMENTS를 전체 PASS로 치지 않음"""
        for word, commit in ("DOCS", self.docs), ("COMMENTS", self.comments):
            with self.subTest(word):
                near = git(self.work, "rev-parse", "HEAD").strip()
                head = commit()
                self.check("--affected", near, cwd=self.work)
                self.assertEqual(self.check_state("--status-of", head, HERDR_ROLE="orchestrator"), "%s %s" % (word, head))
                before = len(self.ran())
                self.assertEqual(self.check(cwd=self.work)[0], 0)
                self.assertEqual(self.ran()[before:], ["light", "heavy"])
                git(self.work, "reset", "-q", "--hard", near)

    def merge(self, commit):
        head = commit()
        self.affected()
        self.run_log.unlink()
        git(self.repo, "merge", "-q", "--ff-only", "work")
        self.reported("[병합완료] T-01 %s x" % head[:12], cwd=self.repo)
        self.background_done()
        return head

    def test_merged(self):
        """[병합완료]: 곧바로 보내고, 병합 뒤 검사의 앞 PASS가 없으면 전체 검사"""
        head = self.merge(self.docs)
        self.assert_sent("t9", "[병합완료] T-01 %s x · 문서만 검사 PASS %s · 전체 검사는 뒤에서" % (head[:12], head))
        self.assertEqual(self.ran(), ["light", "heavy"])
        self.assertEqual(self.check_state("--status-of", head, HERDR_ROLE="merged"), "PASS " + head)

    def test_merged_inherits(self):
        """[병합완료]: 병합 뒤 검사는 앞 PASS가 있으면 이어받아 생략"""
        self.merged_check()
        head = self.merge(self.docs)
        self.assertEqual(self.ran(), [])
        self.assertEqual(self.check_state("--status-of", head, HERDR_ROLE="merged"), "PASS %s 이어받음 %s" % (head, self.base[:12]))

    def test_merged_comments(self):
        """[병합완료]: 주석만이면 앞 PASS를 이어받아 가벼운 단계만"""
        self.merged_check()
        head = self.merge(self.comments)
        self.assert_sent("t9", "[병합완료] T-01 %s x · 주석만 검사 PASS %s · 전체 검사는 뒤에서" % (head[:12], head))
        self.assertEqual(self.ran(), ["light"])

    def test_merge_wait(self):
        """[병합대기]: DOCS로는 통과하지 않고 전체 검사 PASS를 기다려 보냄"""
        self.settings(HERDR_MERGE_MODE="user")
        head = self.docs()
        self.affected()
        self.reported("[병합대기] T-01 pr")
        wait_until("전체 검사를 거친 [병합대기]", lambda: self.sent("t9", "[병합대기]"))
        self.background_done()
        self.assert_sent("t9", "[병합대기] T-01 pr · 검사 PASS " + head)
        self.assertEqual(self.ran(), ["file docs/a.md", "light", "heavy"])


class QueueCodeTest(TierCase):
    """영향 검사 명령이 대기열의 끝 코드로 끝날 때"""

    def setUp(self):
        super().setUp()
        self.head = self.commit(self.work, {"a.sh": "echo c\n"})

    def ends(self, command, code):
        self.settings(HERDR_CHECK_AFFECTED_CMD="'%s'" % command)
        found, _, err = self.check("--affected", "main", cwd=self.work)
        self.assertEqual(found, code, err)
        return self.results(), self.check_state(cwd=self.work)

    def test_dropped(self):
        """75면 FAIL이 아니라 DROPPED"""
        self.assertEqual(self.ends("exit 75; : {files}", 7), (["DROPPED"], "NONE"))

    def test_superseded(self):
        """76이면 FAIL이 아니라 SUPERSEDED"""
        self.assertEqual(self.ends("exit 76; : {files}", 7), (["SUPERSEDED"], "NONE"))

    def test_failure_in_the_queue(self):
        """대기열을 거친 명령이 정말 실패하면 FAIL"""
        queue = self.project / ".agents/bin/herdr-queue"
        self.assertEqual(self.ends('"%s" run --role x --sha y -- bash -c "exit 1" _ {files}' % queue, 1), (["FAIL"], "FAIL " + self.head))

    def test_file_check_is_not_a_queue(self):
        """빠른 파일 검사의 75는 FAIL"""
        self.settings(HERDR_CHECK_FILE_CMD='"exit 75; : {files}"')
        self.assertEqual(self.check("--light", "main", cwd=self.work)[0], 1)
        self.assertEqual(self.results(), ["FAIL"])

    def test_done_in_background(self):
        """[완료] --bg: 실패가 아니라 검사 빠짐을 알리고 보고는 보내지 않음"""
        self.settings(HERDR_CHECK_AFFECTED_CMD='"exit 75; : {files}"')
        self.assertEqual(self.report("--bg", "[완료] T-01 x", cwd=self.work)[0], 0)
        self.background_done()
        self.assertEqual(len(self.sent("t33", "[검사 빠짐] T-01")), 1)
        self.assert_not_sent("FAIL")
        self.assertEqual([text for text in self.sent("t9") if text.startswith("[완료]")], [])


class SettingTest(unittest.TestCase):
    def test_empty_by_default(self):
        """harness.env에 빈 새 설정 칸"""
        env = lines(installed.project / ".agents/harness.env")
        self.assertIn("HERDR_CHECK_DOCS_LIGHT=", env)
        self.assertIn("HERDR_CHECK_COMMENT_ONLY_CMD=", env)


class FlowTest(FlowCase):
    """흐름 측정의 역할별 요약"""

    def roles(self, rows):
        self.ledgers(checks=ledger(CHECKS, rows))
        out = self.flow()
        start = next(n for n, line in enumerate(out) if line.startswith("역할"))
        return [line.split() for line in out[start:]]

    def test_new_words(self):
        """DOCS·COMMENTS가 있으면 그 칸을 보임"""
        head, *rows = self.roles(CHECK_ROWS + "3000 x worker-1 s sha4 DOCS 2\n3001 x worker-1 s sha5 COMMENTS 3\n3002 x worker-1 s sha6 COMMENTS 3\n")
        row = dict(zip(head, next(r for r in rows if r[0] == "worker-1")))
        self.assertEqual((row["검사"], row["문서만"], row["주석만"]), ("6", "1", "2"))

    def test_as_before(self):
        """없으면 전과 같은 칸"""
        self.assertEqual(self.roles(CHECK_ROWS)[0], "역할 검사 PASS FAIL 이어받음 경량 합계 평균 최대 대기열".split())


if __name__ == "__main__":
    unittest.main()
