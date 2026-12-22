"""설치된 herdr-report가 일반 작업을 영향 검사로 거르고, 병합 뒤 기본 브랜치 HEAD의 전체 검사를 뒤에서 한 번만 돌리는지 확인한다.

실행: python3 -B tests/test_affected_check.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed
from installed_project import git, lines, read, wait_until

setUpModule = installed.setUpModule

# 받은 파일을 적고, cfg.lock이 있으면 범위를 정할 수 없다(4), BAD가 든 파일이 있으면 실패
AFFECTED = '''#!/usr/bin/env bash
printf '%s\\n' "$@" >>"$(dirname "$0")/affected.log"
for f; do [ "$f" = cfg.lock ] && exit 4; [ -f "$f" ] && grep -q BAD "$f" && exit 1; done
exit 0
'''


class AffectedCheckTest(installed.CheckCase):
    """영향 검사와 병합 뒤 전체 검사. 영향 검사는 받은 파일을 affected.log에, 전체 검사는 돈 것을 full.log에 남긴다"""
    ROLE, TERMINAL = "worker-12", "t12"
    CACHE = "cache"

    def setUp(self):
        super().setUp()
        script = self.write("affected.sh", AFFECTED)
        script.chmod(0o755)
        self.affected_log, self.full_log = self.tmp / "affected.log", self.tmp / "full.log"
        self.full_check = '"echo full >>%s"' % self.full_log
        self.settings(HERDR_CHECK_CMD=self.full_check, HERDR_CHECK_AFFECTED_CMD='"%s {files}"' % script)
        self.commit(self.repo, {"old.txt": "o\n", "keep.txt": "k\n"})

    def done(self, task, work, files, *options):
        """그 파일을 커밋해 [완료]를 보내고 (worktree, SHA)를 낸다"""
        head = self.commit(work, files)
        code, _, err = self.report(*options, "[완료] %s x" % task, cwd=work)
        self.assertEqual(code, 0, err)
        return work, head

    def refused(self):
        """영향 검사가 실패해 [완료]가 막힌 AF-01의 (worktree, 까닭)"""
        work = self.worktree("a1")
        self.commit(work, {"y.txt": "BAD\n"})
        code, _, err = self.report("[완료] AF-01 x", cwd=work)
        self.assertEqual(code, 1)
        return work, err

    def affected_pass(self):
        """막힌 뒤 그 파일을 없애고, 파일 하나를 지우고 하나를 더해 영향 검사만 거친 AF-01"""
        work, _ = self.refused()
        self.affected_log.unlink()
        return self.done("AF-01", work, {"y.txt": None, "old.txt": None, "x.txt": "x\n"})

    def test_setting(self):
        """harness.env에 영향 검사 설정 칸"""
        self.assertIn("HERDR_CHECK_AFFECTED_CMD", [line.split("=")[0] for line in lines(installed.project / ".agents/harness.env")])

    def test_failure(self):
        """영향 검사가 실패하면 [완료]를 막음"""
        _, err = self.refused()
        self.assertIn("검사가 실패해 [완료]를 보내지 않았다", err)
        self.assert_not_sent("AF-01")

    def test_affected_only(self):
        """일반 [완료]는 영향 검사만 돌리고 영향 검사 PASS를 붙임"""
        work, head = self.affected_pass()
        self.assert_sent("t9", "[완료] AF-01 x · 영향 검사 PASS " + head)
        self.assertFalse(self.full_log.exists())
        self.assertEqual(self.check_state(cwd=work), "AFFECTED " + head)

    def test_given_files(self):
        """영향 검사에는 기본 브랜치와 갈라진 뒤 바뀐 파일만, 지운 파일도 넘김"""
        self.affected_pass()
        self.assertEqual(sorted(read(self.affected_log).splitlines()), ["old.txt", "x.txt"])

    def test_unknown_scope(self):
        """영향 범위를 정할 수 없으면(끝 코드 4) 전체 검사"""
        _, head = self.done("AF-02", self.worktree("a2"), {"cfg.lock": "l\n"})
        self.assert_sent("t9", "[완료] AF-02 x · 검사 PASS " + head)
        self.assertTrue(self.full_log.exists())

    def test_background(self):
        """--bg도 영향 검사로 [완료]를 보냄"""
        _, head = self.done("AF-03", self.worktree("a3"), {"z.txt": "z\n"}, "--bg")
        wait_until("영향 검사의 [완료]", lambda: self.sent("t9", "AF-03 x · 영향 검사 PASS"))
        self.background_done()
        self.assert_sent("t9", "[완료] AF-03 x · 영향 검사 PASS " + head)
        self.assertFalse(self.full_log.exists())

    def merge(self):
        """AF-01을 기본 브랜치에 넣고 그 위에 다른 커밋이 하나 더 들어간 뒤 [병합완료]를 보낸다. (병합한 SHA, 기본 브랜치 HEAD)"""
        _, merged = self.affected_pass()
        git(self.repo, "merge", "-q", "--ff-only", "a1")
        head = self.commit(self.repo, {"m2.txt": "m\n"})
        self.report_merged(merged, "x")
        return merged, head

    def report_merged(self, merged, note):
        code, _, err = self.report("[병합완료] AF-01 %s %s" % (merged[:12], note))
        self.assertEqual(code, 0, err)

    def merged_records(self):
        """병합 뒤 검사의 기록(결과, SHA). 앞서 있던 다른 저장소의 기록은 뺀다"""
        return [line.split()[:2] for line in read(self.handoff / ".merged.check").splitlines()][1:]

    def merge_and_check(self):
        """병합 뒤 전체 검사까지 끝낸다. 검사 폴더에는 다른 저장소의 worktree가, 기록에는 그 저장소의 FAIL이 남아 있다"""
        other, folder = self.repository("other"), self.tmp / "cache/herdr/check/demo/_merged"
        git(other, "worktree", "add", "-q", "--detach", str(folder), "HEAD")
        self.settings(HERDR_CHECK_CMD="false")
        self.assertEqual(self.check(cwd=other, HERDR_ROLE="merged")[0], 1)
        self.settings(HERDR_CHECK_CMD=self.full_check)
        merged, head = self.merge()
        wait_until("병합 뒤 전체 검사의 기록", self.merged_records)
        self.background_done()
        return merged, head

    def test_merged(self):
        """영향 검사만 거친 SHA의 [병합완료]는 곧바로 보냄"""
        merged, _ = self.merge()
        self.assert_sent("t9", "[병합완료] AF-01 %s x · 영향 검사 PASS %s · 전체 검사는 뒤에서" % (merged[:12], merged))

    def test_full_check_of_main(self):
        """병합 뒤 전체 검사는 그때의 기본 브랜치 HEAD를 검사(역할 merged에 기록)"""
        _, head = self.merge_and_check()
        self.assertEqual(self.merged_records(), [["PASS", head]])
        self.assertEqual(read(self.full_log), "full\n")

    def test_other_role_reads_the_record(self):
        """다른 역할도 기본 브랜치 SHA의 전체 검사 기록을 조회"""
        _, head = self.merge_and_check()
        self.assertEqual(self.check_state("--status-of", head, HERDR_ROLE="orchestrator"), "PASS " + head)

    def test_checked_head_is_skipped(self):
        """이미 전체 검사한 기본 브랜치 HEAD는 검사용 worktree도 맞추지 않고 생략"""
        merged, _ = self.merge_and_check()
        self.report_merged(merged, "again")
        out = self.handoff / (".worker-12.merged-%s.out" % merged[:12])
        wait_until("생략을 알림", lambda: "병합 뒤 전체 검사 생략" in read(out))
        self.background_done()
        self.assertEqual(read(self.full_log), "full\n")


if __name__ == "__main__":
    unittest.main()
