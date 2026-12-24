"""설치된 herdr-verify의 판정이 그 작업·그 [배정] 원문·그 패치에만 묶이는지 확인한다.

실행: python3 -B tests/test_verify_integrity.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed
from installed_project import git, read

setUpModule = installed.setUpModule


class IntegrityTest(installed.DirectVerifyCase):
    def branch(self, name, files):
        """main에서 갈라진 새 worktree(self.work)에서 파일을 고쳐 커밋한 SHA"""
        self.work = self.worktree(name)
        return self.commit(self.work, files)

    def judged(self, task, answer):
        """그 판정으로 끝난 검증. 검증 도구를 한 번 띄웠다"""
        before = self.verifications()
        self.answer(answer)
        code, out, err = self.judge(task)
        self.assertEqual(code, self.EXIT[answer], out + err)
        self.assertEqual(self.verifications(), before + 1)
        self.assertEqual(self.status(task), answer)

    def assert_not_judged(self, code, *args):
        """그 끝 코드로 끝나고, 검증 도구를 띄우지도 판정 줄을 남기지도 않는다"""
        before = self.verifications(), self.ledger("verdicts")
        done = self.verify(*args)
        self.assertEqual(done[0], code, done)
        self.assertEqual((self.verifications(), self.ledger("verdicts")), before)
        return done[1] + done[2]

    def assigned_with_easy_criteria(self):
        """원문이 저장된 R-02와, 그 원문보다 느슨한 수용 기준 파일"""
        self.work = self.worktree("r2")
        self.assign("R-02", self.work)
        self.commit(self.work, {"r2.txt": "r2\n"})
        self.answer("PASS")
        easy = self.write("easy.txt", "목표: 느슨한 기준 EASY-02\n")
        self.assertIn("--criteria를 쓰지 않는다", self.assert_not_judged(2, "--criteria", easy, "R-02"))

    def test_bad_task(self):
        """작업 ID에 탭·줄바꿈·CR·역슬래시가 있으면 검증하지 않고 끝 코드 2"""
        self.branch("r1", {"r1.txt": "r1\n"})
        self.answer("PASS")
        for task in "R-01\tX", "R-01\nX", "R-01\rX", "R-01\\X":
            with self.subTest(task):
                self.assertIn("작업 ID에", self.assert_not_judged(2, "--criteria", self.criteria, task))

    def test_trailing_dot(self):
        """작업 ID 끝의 점은 그대로 받음"""
        self.branch("r1", {"r1.txt": "r1\n"})
        self.judged("R-01.2", "PASS")
        self.assertEqual(len(self.verdicts("R-01.2")), 1)

    def test_criteria_refused(self):
        """[배정] 원문이 있으면 --criteria를 거부하고 검증하지 않음"""
        self.assigned_with_easy_criteria()
        self.assertEqual(self.status("R-02"), "NONE")

    def test_assignment_used(self):
        """원문으로는 검증함(프롬프트에 원문, 느슨한 기준 없음)"""
        self.assigned_with_easy_criteria()
        self.judged("R-02", "PASS")
        self.assertIn("수용 기준: 저장 뒤 다시 읽힌다", self.prompt())
        self.assertNotIn("EASY-02", self.prompt())

    def test_indentation(self):
        """들여쓰기만 바꾼 커밋은 새 패치로 다시 검증"""
        self.branch("r3", {"f.py": "if x:\n    y = 1\n    return y\n"})
        self.judged("R-03", "PASS")
        self.commit(self.work, {"f.py": "if x:\n    y = 1\nreturn y\n"})
        self.judged("R-03", "ISSUES")

    def test_diff_settings(self):
        """diff 설정이 있어도 커밋마다 패치 값이 달라 앞 판정을 다시 쓰지 않음"""
        self.work = self.worktree("r4")
        git(self.work, "config", "color.ui", "always")
        git(self.work, "config", "diff.external", "/usr/bin/true")
        self.commit(self.work, {"r4.txt": "a\n"})
        self.judged("R-04", "PASS")
        self.commit(self.work, {"r4.txt": "a\nb\n"})
        self.judged("R-04", "ISSUES")
        patches = [row[6] for row in self.verdicts("R-04")]
        self.assertEqual((len(set(patches)), "empty" in patches), (2, False), patches)

    def test_nothing_to_verify(self):
        """기본 브랜치와 같은 커밋은 범위가 없어 검증하지 않음(끝 코드 2), 조회는 NONE"""
        self.work = self.repo
        self.answer("PASS")
        self.assert_not_judged(2, "--criteria", self.criteria, "R-05")
        self.assertEqual(self.status("R-05"), "NONE")

    def test_moved_lines(self):
        """rebase로 줄 번호만 밀린 패치는 앞 판정을 그대로 씀"""
        numbers = ["%d\n" % n for n in range(1, 31)]
        self.branch("r6", {"r6.txt": "".join(numbers)})
        git(self.repo, "merge", "-q", "--ff-only", "r6")
        numbers[24] = "25x\n"
        self.commit(self.work, {"r6.txt": "".join(numbers)})
        self.judged("R-06", "PASS")
        self.commit(self.repo, {"r6.txt": "n1\nn2\nn3\n" + read(self.repo / "r6.txt")})
        git(self.work, "rebase", "-q", "main")
        self.assertEqual(self.status("R-06"), "PASS")
        self.assert_not_judged(0, "--criteria", self.criteria, "R-06")


if __name__ == "__main__":
    unittest.main()
