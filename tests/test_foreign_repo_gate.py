"""설치된 herdr-report·herdr-check·편집 hook이 자기 저장소(worktree 포함)의 것만 검사하고 다른 저장소의 것은 건드리지 않는지 확인한다.

실행: python3 -B tests/test_foreign_repo_gate.py
시험마다 임시 폴더에 하네스를 깐 저장소 둘(own, foreign)과 own의 worktree를 쓴다. hc 자리에는 부른 것만 적는 명령을 둔다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import os
import shutil
import subprocess
import unittest

import installed_project as installed
from installed_project import isolated_env, read, set_setting


def git(folder, *args):
    identity = ["-c", "user.email=t@example.invalid", "-c", "user.name=t"]
    return subprocess.run(["git", "-C", str(folder), *identity, *args], check=True, stdout=subprocess.PIPE, encoding="utf-8").stdout


class TwoRepositoriesCase(installed.HarnessCase):
    """다른 저장소에서는 이 프로젝트의 관문을 돌리지 않음"""

    def setUp(self):
        super().setUp()
        self.sent = self.tmp / "hc.log"
        self.write("stub/hc", '#!/bin/sh\necho "$*" >>"%s"\necho \'{"terminals":[]}\'\n' % self.sent).chmod(0o755)
        self.env = isolated_env(self.tmp / "home", HERDR_ROLE="worker-1", PATH="%s:%s" % (self.tmp / "stub", os.environ["PATH"]))
        self.own, self.foreign = self.repository("own"), self.repository("foreign")
        self.worktree = self.own / "docs/.worktrees/w"
        git(self.own, "worktree", "add", "-q", str(self.worktree), "-b", "w")

    def repository(self, name):
        """검사 명령이 저장소의 윗폴더에 ran-<이름>을 남기는 프로젝트"""
        folder = self.tmp / name
        subprocess.run(["git", "init", "-q", "-b", "main", str(folder)], check=True)
        self.harness("init", folder)
        set_setting(folder, "HERDR_CHECK_CMD", '"touch ../ran-%s"' % name)
        git(folder, "add", "-A")
        git(folder, "commit", "-q", "-m", "init")
        return folder

    def run_in(self, folder, *command, stdin="", **env):
        """명령의 끝 코드와, 표준 출력·오류를 합친 글"""
        done = subprocess.run([str(part) for part in command], cwd=str(folder), env=dict(self.env, **env), input=stdin,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8")
        return done.returncode, done.stdout


class GateTest(TwoRepositoriesCase):
    """전체 검사와 병합 보고"""

    def setUp(self):
        super().setUp()
        self.env["HERDR_PROJECT"] = "own"

    def ran(self):
        """검사 명령이 돈 자리"""
        return sorted(path.relative_to(self.tmp).as_posix() for path in self.tmp.rglob("ran-*"))

    def report_from_foreign(self):
        head = git(self.foreign, "rev-parse", "--short", "HEAD").strip()
        return self.run_in(self.foreign, self.own / ".agents/bin/herdr-report", "[병합완료] X-01 %s x" % head)

    def check_foreign(self):
        return self.run_in(self.foreign, self.own / ".agents/bin/herdr-check")

    def check_worktree(self):
        return self.run_in(self.worktree, self.own / ".agents/bin/herdr-check")

    def assert_refused(self, result):
        code, said = result
        self.assertEqual(code, 2, said)
        self.assertIn("자기 하네스가 있는 다른 프로젝트다", said)
        self.assertEqual(self.ran(), [])

    def test_report(self):
        """하네스가 따로 있는 다른 저장소의 [병합완료]는 이 프로젝트의 검사를 돌리지 않고 거절(끝 코드 2)"""
        self.assert_refused(self.report_from_foreign())
        self.assertFalse(self.sent.exists(), "거절한 보고를 보냈다")

    def test_check(self):
        """herdr-check도 다른 저장소에서는 검사하지 않고 거절(끝 코드 2)"""
        self.report_from_foreign()
        self.assert_refused(self.check_foreign())

    def test_own_worktree(self):
        """같은 저장소의 worktree에서는 그대로 검사"""
        code, said = self.check_worktree()
        self.assertEqual(code, 0, said)
        self.assertEqual(self.ran(), ["own/docs/.worktrees/ran-own"])

    def test_foreign_check(self):
        """그 저장소의 herdr-check로는 그 저장소의 검사 명령을 돌림"""
        self.report_from_foreign()
        self.check_foreign()
        self.check_worktree()
        code, said = self.run_in(self.foreign, self.foreign / ".agents/bin/herdr-check")
        self.assertEqual(code, 0, said)
        self.assertEqual([path for path in self.ran() if "/" not in path], ["ran-foreign"])


class EditCheckTest(TwoRepositoriesCase):
    """편집 직후의 빠른 검사. 검사 명령은 돈 자리를 tops에 적고 BAD가 든 파일이면 실패한다"""

    def setUp(self):
        super().setUp()
        self.tops = self.write("tops.log", "")
        set_setting(self.own, "HERDR_CHECK_FILE_CMD", '"pwd -P >>%s; ! grep -n BAD {files}"' % self.tops)
        self.outside_file = self.write("out-bad.txt", "BAD\n")
        self.foreign_file = self.write("foreign/bad.txt", "BAD\n")
        self.worktree_file = self.write("own/docs/.worktrees/w/bad.txt", "BAD\n")
        self.own_file = self.write("own/bad.txt", "BAD\n")
        self.good_file = self.write("own/ok.txt", "ok\n")

    def checked_tops(self):
        """검사 명령이 지금까지 돈 자리. 읽고 비운다"""
        tops = read(self.tops).splitlines()
        self.tops.write_text("")
        return tops

    def hook(self, payload, project=None, **env):
        return self.run_in(self.tmp, (project or self.own) / ".agents/hooks/check-edit.sh", stdin=json.dumps(payload), **env)

    def edit(self, path, project=None, **env):
        return self.hook({"tool_name": "Edit", "tool_input": {"file_path": str(path)}}, project, **env)

    def quick_check(self, path, **env):
        return self.run_in(self.tmp, self.own / ".agents/bin/herdr-check", "--files", path, **env)

    def assert_fails_at(self, tops, result, code=2):
        """그 최상위들에서 검사가 돌아 실패를 알렸다"""
        self.assertEqual(result[0], code, result[1])
        self.assertIn("1:BAD", result[1])
        self.assertEqual(self.checked_tops(), [os.path.realpath(str(top)) for top in tops])

    def assert_not_checked(self, path, checked=None, project=None, **env):
        """검사하지 않았다. hook은 고장 나도 조용히 0으로 끝나므로, 같은 환경에서 볼 파일(checked)은 검사하는지도 본다"""
        self.assertEqual(self.edit(path, project, **env), (0, ""))
        self.assertEqual(self.checked_tops(), [])
        checked, top = checked or (self.own_file, self.own)
        self.assert_fails_at([top], self.edit(checked, project, **env))

    def test_outside_git(self):
        """편집 hook: git 저장소 밖 파일은 검사하지 않음(끝 코드 0, 출력 없음)"""
        self.assert_not_checked(self.outside_file)

    def test_foreign_file(self):
        """편집 hook: 다른 저장소의 파일은 검사하지 않음"""
        self.edit(self.outside_file)  # 앞의 편집까지 합쳐 검사 명령이 한 번도 돌지 않았는지 본다
        self.assert_not_checked(self.foreign_file)

    def test_worktree_file(self):
        """편집 hook: 같은 저장소 worktree의 파일은 검사(실패하면 끝 코드 2)"""
        self.assert_fails_at([self.worktree], self.edit(self.worktree_file))

    def test_patch_over_two_trees(self):
        """편집 hook: 한 patch가 본체와 worktree를 함께 고치면 각자의 최상위에서 검사"""
        patch = "*** Begin Patch\n*** Update File: ok.txt\n*** Update File: docs/.worktrees/w/bad.txt\n*** End Patch"
        result = self.hook({"tool_name": "apply_patch", "cwd": str(self.own), "tool_input": {"command": patch}})
        self.assert_fails_at([self.own, self.worktree], result)

    def test_relative_command(self):
        """herdr-check --files: 상대 경로로 불러도 herdr-timeout을 찾음"""
        self.assertEqual(self.run_in(self.own / "docs", "../.agents/bin/herdr-check", "--files", self.good_file), (0, ""))
        self.assertEqual(self.checked_tops(), [os.path.realpath(str(self.own))])

    def test_inherited_git_dir_outside(self):
        """편집 hook: 물려받은 GIT_DIR·GIT_WORK_TREE가 있어도 저장소 밖 파일·다른 저장소의 파일은 검사하지 않음"""
        self.assert_not_checked(self.outside_file, GIT_DIR=str(self.own / ".git"), GIT_WORK_TREE=str(self.own))
        self.assert_not_checked(self.foreign_file, GIT_DIR=str(self.foreign / ".git"))

    def test_inherited_git_dir_worktree(self):
        """편집 hook: 다른 저장소를 가리키는 GIT_DIR을 물려받아도 같은 저장소 worktree의 파일은 검사"""
        self.assert_fails_at([self.worktree], self.edit(self.worktree_file, GIT_DIR=str(self.foreign / ".git")))

    def test_inherited_ceiling(self):
        """편집 hook: 물려받은 GIT_CEILING_DIRECTORIES가 저장소 최상위를 가려도 이 저장소의 파일은 검사"""
        below = self.write("own/sub/bad.txt", "BAD\n")  # git은 시작 폴더를 언제나 보므로 하위 폴더의 파일로 본다
        self.assert_fails_at([self.own], self.edit(below, GIT_CEILING_DIRECTORIES=str(self.own)))

    def test_chooser_fails(self):
        """herdr-check --files: 볼 파일을 고르는 명령이 실행에 실패하면 통과로 끝내지 않고 끝 코드 1과 이유(임시 파일을 남기지 않음)"""
        temporary = self.tmp / "check-tmp"
        temporary.mkdir()
        (self.own / ".agents/bin/herdr-check-files").chmod(0o644)
        code, said = self.quick_check(self.worktree_file, TMPDIR=str(temporary))
        self.assertEqual(code, 1, said)
        self.assertIn("herdr-check-files", said)
        self.assertEqual(self.checked_tops(), [])
        self.assertEqual(os.listdir(str(temporary)), [])

    def test_exit_codes_without_leftovers(self):
        """herdr-check --files: 볼 파일이 없으면 끝 코드 0, 검사가 실패하면 1(어느 쪽도 임시 파일을 남기지 않음)"""
        temporary = self.tmp / "check-tmp"
        temporary.mkdir()
        self.assertEqual(self.quick_check(self.outside_file, TMPDIR=str(temporary)), (0, ""))
        self.assertEqual(self.checked_tops(), [])
        self.assert_fails_at([self.worktree], self.quick_check(self.worktree_file, TMPDIR=str(temporary)), code=1)
        self.assertEqual(os.listdir(str(temporary)), [])

    def without_git(self):
        """own의 하네스를 그대로 옮긴, git 저장소가 아닌 프로젝트"""
        folder = self.tmp / "nogit"
        shutil.copytree(str(self.own / ".agents"), str(folder / ".agents"), symlinks=True)
        return folder

    def test_project_without_git_outside_file(self):
        """편집 hook: 하네스 프로젝트가 git 저장소가 아니어도 git 저장소 밖 파일은 검사하지 않음"""
        self.assert_not_checked(self.outside_file, (self.foreign_file, self.foreign), self.without_git())

    def test_project_without_git(self):
        """편집 hook: 하네스 프로젝트가 git 저장소가 아니면 파일의 저장소를 가리지 않고 검사"""
        self.assert_fails_at([self.foreign], self.edit(self.foreign_file, self.without_git()))


if __name__ == "__main__":
    unittest.main()
