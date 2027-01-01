"""설치된 herdr-state-docs가 메인 체크아웃의 상태 문서를 작업 브랜치에 싣고(carry), PR 병합 뒤 메인 체크아웃을 원격에 맞추면서 그 사이
고친 상태 문서를 남기는지(sync) 확인한다(병합 방식 pr).

실행: python3 -B tests/test_state_docs.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 원격은 임시 bare 저장소다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import os
import re
import shlex
import subprocess
import unittest

import installed_project as installed
from installed_project import git, read

setUpModule = installed.setUpModule

BOARD, PLAN, OLD = "docs/status/board.md", "docs/status/plan.md", "docs/progress/old.md"
TEN = "".join("%d\n" % n for n in range(10))
# 안내한 명령을 셸이나 git이 이름 그대로 읽지 않으면 다른 파일을 가리키게 되는 이름들
ODD = ["docs/status/" + name for name in ("notes src.txt", "it's \"인용\".md", "-q.md", "한글 기록.md", "*.md", "$(touch x);#.md")]
GIT_COMMAND = re.compile(r"(?<!')\bgit (?:-C \S+ )?(?:add|apply|cat-file|checkout|clean|commit|diff|reset|restore|rm|stash|switch)\b(?!:)")


class StateDocsCase(installed.CheckCase):
    """상태 문서가 커밋돼 있고 원격 main과 같은 메인 체크아웃 repo와, 거기서 갈라진 작업 worktree(브랜치 pr1)"""

    def setUp(self):
        super().setUp()
        self.remote = self.tmp / "remote.git"
        git(self.tmp, "init", "-q", "--bare", "-b", "main", str(self.remote))
        git(self.repo, "remote", "add", "origin", str(self.remote))
        self.put(self.repo, {BOARD: TEN, PLAN: "plan\n", OLD: "old\n", "src.txt": "src\n"})
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "docs")
        git(self.repo, "push", "-q", "-u", "origin", "main")
        self.work = self.worktree("pr1")
        for key, value in {"user.name": "t", "user.email": "t@example.invalid"}.items():
            git(self.repo, "config", key, value)

    def put(self, folder, files):
        """파일을 쓴다(None이면 지운다). 커밋하지 않는다"""
        for name, text in files.items():
            path = folder / name
            if text is None:
                path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")

    def state_docs(self, step, folder, **env):
        code, out, err = self.call("bin/herdr-state-docs", step, cwd=folder, **env)
        self.assertNotRegex(re.sub(r"(?m)^  git .*$", "", out + err), GIT_COMMAND, "실행할 명령은 따로 한 줄에 적는다")
        return code, out, err

    def files(self, *but):
        """메인 체크아웃의 파일마다 색인에 있는 것과 작업 파일의 내용(추적 안 된 파일 포함). but은 뺀다"""
        staged = dict(reversed(row.split("\t", 1)) for row in git(self.repo, "ls-files", "-s", "-z").split("\0") if row)
        found = {os.path.relpath(os.path.join(top, name), self.repo) for top, folders, names in os.walk(self.repo) for name in names}
        return {name: (staged.get(name), read(self.repo / name) if (self.repo / name).is_file() else None)
                for name in found | set(staged) if not name.startswith(".git/") and name not in but}

    def beside(self, *names):
        """상태 문서 옮기기와 무관한 사용자 것: stage한 뒤 더 고친 파일들과 추적 안 된 파일"""
        for text in "staged only\n", "other draft\n":
            self.put(self.repo, dict.fromkeys(names, text))
            if text.startswith("staged"):
                git(self.repo, "--literal-pathspecs", "add", "--", *names)
        self.put(self.repo, {"mine.txt": "사용자 파일\n"})

    def follow(self, err, *targets):
        """안내에 적힌 명령을 차례대로 다른 폴더에서 그대로 실행한다. 명령 이름 → 출력들. targets 밖의 파일은 색인까지 그대로여야 한다"""
        before, said = self.files(*targets), {}
        for row in re.findall(r"(?m)^  (git .*)$", err):
            words = shlex.split(row)
            done = subprocess.run(words, cwd=self.tmp, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
            self.assertEqual(done.returncode, 0, row + done.stderr)
            said.setdefault(next(w for w in words[3:] if not w.startswith("-")), []).append(done.stdout)
        self.assertEqual(self.files(*targets), before, err)
        return said

    def carry(self):
        code, out, err = self.state_docs("carry", self.work)
        self.assertEqual(code, 0, out + err)
        return out

    def sync(self, folder=None):
        code, out, err = self.state_docs("sync", folder or self.repo)
        self.assertEqual(code, 0, out + err)
        return out

    def dirty(self, folder=None):
        """커밋된 것과 다른 파일들"""
        return git(folder or self.repo, "status", "--porcelain", "-uall").splitlines()

    def snapshot(self, folder):
        """HEAD, 색인·작업 파일의 상태, 파일 내용"""
        return git(folder, "rev-parse", "HEAD"), self.dirty(folder), git(folder, "ls-files", "-s"), installed.tree(folder)

    def merged(self):
        """작업 브랜치를 올려 원격 main에 병합 커밋으로 넣는다(GitHub의 병합)"""
        git(self.work, "push", "-q", "-u", "origin", "pr1")
        on_remote = ["--git-dir", str(self.remote), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        tree = git(self.tmp, *on_remote, "merge-tree", "--write-tree", "main", "pr1").split("\n")[0]
        made = git(self.tmp, *on_remote, "commit-tree", tree, "-p", "main", "-p", "pr1", "-m", "merge").strip()
        git(self.tmp, *on_remote, "update-ref", "refs/heads/main", made)
        return made

    def assert_refused(self, step, folder, *reasons):
        """까닭을 알리고 아무것도 바꾸지 않는다"""
        before = self.snapshot(self.repo), self.snapshot(self.work)
        code, out, err = self.state_docs(step, folder)
        self.assertEqual((code, out), (1, ""), err)
        for reason in reasons:
            self.assertIn(reason, err)
        self.assertEqual((self.snapshot(self.repo), self.snapshot(self.work)), before)


class CarryTest(StateDocsCase):
    """작업 브랜치에 싣기(carry)"""

    def test_one_commit(self):
        """메인 체크아웃의 상태 문서 변경(고침·새 파일·지움)만 한 커밋으로 싣고 메인 체크아웃은 그대로 둠"""
        mine = self.commit(self.work, {"code.py": "x\n"})
        self.put(self.repo, {BOARD: TEN + "new\n", "docs/harness-errors/e.md": "한글\n", OLD: None, "src.txt": "사용자 변경\n", "docs/other.md": "x\n"})
        before = self.snapshot(self.repo)
        self.assertIn(BOARD, self.carry())
        self.assertEqual(git(self.work, "rev-parse", "HEAD~1").strip(), mine)
        self.assertEqual(git(self.work, "show", "--no-renames", "--name-status", "--format=", "HEAD").splitlines(),
                         ["A\tdocs/harness-errors/e.md", "D\t" + OLD, "M\t" + BOARD])
        self.assertEqual((read(self.work / BOARD), read(self.work / "docs/harness-errors/e.md")), (TEN + "new\n", "한글\n"))
        self.assertEqual((self.dirty(self.work), self.snapshot(self.repo)), ([], before))

    def test_nothing(self):
        """옮길 상태 문서가 없으면 커밋하지 않음"""
        head = git(self.work, "rev-parse", "HEAD")
        self.carry()
        self.assertEqual(git(self.work, "rev-parse", "HEAD"), head)

    def test_again(self):
        """실은 뒤 같은 줄을 더 고쳤거나 되돌렸으면 다시 불러 지금 내용으로 맞춤"""
        self.put(self.repo, {BOARD: TEN.replace("5", "다섯"), PLAN: "잘못\n"})
        self.carry()
        self.put(self.repo, {BOARD: TEN.replace("5", "오"), PLAN: "plan\n"})
        self.carry()
        self.assertEqual((read(self.work / BOARD), read(self.work / PLAN)), (TEN.replace("5", "오"), "plan\n"))

    def test_again_on_worker_change(self):
        """작업 브랜치도 고친 문서는 실은 뒤 더 고치거나 일부를 취소해도 다시 부르면 메인 체크아웃의 지금 변경만 남음"""
        self.commit(self.work, {BOARD: TEN.replace("1", "하나")})
        self.put(self.repo, {BOARD: TEN.replace("5", "다섯").replace("8", "여덟")})
        self.carry()
        for latest in TEN.replace("8", "팔"), TEN:
            self.put(self.repo, {BOARD: latest})
            self.carry()
            self.assertEqual(read(self.work / BOARD), latest.replace("1", "하나"))

    def test_worker_changed_other_lines(self):
        """작업 브랜치도 고친 문서면 두 변경을 합침"""
        self.commit(self.work, {BOARD: TEN.replace("1", "하나")})
        self.put(self.repo, {BOARD: TEN.replace("8", "여덟")})
        self.carry()
        self.assertEqual(read(self.work / BOARD), TEN.replace("1", "하나").replace("8", "여덟"))

    def test_deleted_link(self):
        """링크인 상태 문서를 지운 것을 실으면 링크만 지우고 링크가 가리키는 파일은 남김"""
        link = self.repo / "docs/status/link.md"
        link.symlink_to("../../src.txt")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "link")
        git(self.work, "merge", "-q", "--ff-only", "main")
        link.unlink()
        self.carry()
        self.assertEqual((read(self.work / "src.txt"), self.dirty(self.work)), ("src\n", []))
        self.assertEqual(git(self.work, "show", "--format=", "--name-status").split(), ["D", "docs/status/link.md"])

    def test_commit_refused(self):
        """사용자의 hook이 커밋을 거절하면 까닭을 알리고, 메인 체크아웃과 작업 브랜치의 커밋은 그대로 둠"""
        self.put(self.repo, {PLAN: "new\n"})
        self.beside("src.txt")
        hook = self.repo / ".git/hooks/pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\necho 커밋 거절 >&2\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
        before, head = self.snapshot(self.repo), git(self.work, "rev-parse", "HEAD")
        code, out, err = self.state_docs("carry", self.work)
        self.assertEqual((code, out, self.snapshot(self.repo), git(self.work, "rev-parse", "HEAD")), (1, "", before, head), err)
        self.assertIn("커밋 거절", err)
        self.assertEqual(self.dirty(self.work), ["M  " + PLAN])

    def test_conflict(self):
        """작업 브랜치가 같은 줄을 다르게 고쳤으면 싣지 않고 멈춤"""
        self.commit(self.work, {BOARD: TEN.replace("1", "하나")})
        self.put(self.repo, {BOARD: TEN.replace("1", "일"), PLAN: "new\n"})
        self.assert_refused("carry", self.work, BOARD)

    def test_not_ready(self):
        """메인 체크아웃에서 부르거나, 커밋 안 된 변경이 있거나, 기본 브랜치보다 뒤처진 브랜치면 싣지 않음"""
        self.put(self.repo, {PLAN: "new\n"})
        self.assert_refused("carry", self.repo, "worktree")
        self.put(self.work, {"dirty.txt": "x\n"})
        self.assert_refused("carry", self.work, "커밋 안 된")
        self.put(self.work, {"dirty.txt": None})
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "ahead")
        self.assert_refused("carry", self.work, "기본 브랜치")

    def test_usage(self):
        """모르는 인자면 사용법을 내고 끝 코드 2"""
        self.assertEqual(self.state_docs("move", self.work)[0], 2)


class SyncTest(StateDocsCase):
    """병합 뒤 메인 체크아웃 맞추기(sync)"""

    def test_only_new_edits_remain(self):
        """병합 뒤 메인 체크아웃이 원격 main과 다른 것은 실은 뒤 새로 고친 상태 문서뿐"""
        self.commit(self.work, {"code.py": "x\n"})
        self.put(self.repo, {BOARD: TEN.replace("5", "다섯"), PLAN: "실은 것\n", "docs/progress/new.md": "실은 새 기록\n", OLD: None})
        self.carry()
        self.put(self.repo, {BOARD: TEN.replace("5", "오"), "docs/progress/late.md": "그 뒤 기록\n"})
        made = self.merged()
        self.sync()
        self.assertEqual(git(self.repo, "rev-parse", "HEAD").strip(), made)
        self.assertEqual(self.dirty(), [" M " + BOARD, "?? docs/progress/late.md"])
        self.assertEqual((read(self.repo / BOARD), read(self.repo / PLAN), read(self.repo / "code.py")), (TEN.replace("5", "오"), "실은 것\n", "x\n"))
        self.assertEqual(git(self.repo, "stash", "list"), "")

    def test_undone_after_carry(self):
        """실은 뒤 취소한 것(고침·새 파일·지움)은 병합돼도 메인 체크아웃에 되살아나지 않고, 다음에 다시 실으면 원격에서도 취소됨"""
        self.commit(self.work, {"code.py": "x\n"})
        self.put(self.repo, {BOARD: TEN + "취소할 줄\n", PLAN: "남길 것\n", "docs/progress/new.md": "취소할 기록\n", OLD: None})
        self.carry()
        self.put(self.repo, {BOARD: TEN, "docs/progress/new.md": None, OLD: "old\n"})
        made = self.merged()
        self.assertIn(BOARD, self.sync())
        self.assertEqual(git(self.repo, "rev-parse", "HEAD").strip(), made)
        self.assertEqual((read(self.repo / BOARD), read(self.repo / PLAN), read(self.repo / OLD), read(self.repo / "code.py")), (TEN, "남길 것\n", "old\n", "x\n"))
        self.assertFalse((self.repo / "docs/progress/new.md").exists())
        self.assertEqual(self.dirty(), [" D docs/progress/new.md", " M " + BOARD, "?? " + OLD])
        git(self.work, "merge", "-q", "--ff-only", "main")
        self.carry()
        self.merged()
        self.sync()
        self.assertEqual((self.dirty(), read(self.repo / BOARD), read(self.repo / OLD)), ([], TEN, "old\n"))

    def test_rewritten_after_carried_delete(self):
        """지운 것을 실은 뒤 다시 쓴 기록은 병합돼도 메인 체크아웃에 남음"""
        self.put(self.repo, {OLD: None})
        self.carry()
        self.put(self.repo, {OLD: "다시 쓴 것\n"})
        self.merged()
        self.sync()
        self.assertEqual((self.dirty(), read(self.repo / OLD)), (["?? " + OLD], "다시 쓴 것\n"))

    def test_undone_on_worker_change(self):
        """작업도 고친 문서면 작업의 변경만 들어오고, 실은 뒤 메인 체크아웃에서 취소한 줄은 돌아오지 않음"""
        for latest in TEN.replace("8", "여덟"), TEN:
            with self.subTest(latest):
                self.tearDown(), self.doCleanups(), self.setUp()
                self.commit(self.work, {BOARD: TEN.replace("1", "하나")})
                self.put(self.repo, {BOARD: TEN.replace("5", "다섯").replace("8", "여덟")})
                self.carry()
                self.put(self.repo, {BOARD: latest})
                self.merged()
                self.sync()
                self.assertEqual(read(self.repo / BOARD), latest.replace("1", "하나"))

    def test_lost_carried_content(self):
        """실을 때의 메인 체크아웃 내용을 저장소에서 잃었으면 짐작해 합치지 않고 멈춤"""
        self.commit(self.work, {BOARD: TEN.replace("1", "하나")})
        latest = TEN.replace("8", "여덟")
        self.put(self.repo, {BOARD: latest})
        self.carry()
        blob = git(self.repo, "hash-object", BOARD).strip()
        self.put(self.repo, {BOARD: TEN})
        self.merged()
        (self.repo / ".git/objects" / blob[:2] / blob[2:]).unlink()
        self.assert_refused("sync", self.repo, BOARD)
        aligned = latest.replace("1", "하나")
        self.put(self.repo, {BOARD: aligned})
        self.sync()
        self.assertEqual((self.dirty(), read(self.repo / BOARD)), ([], aligned))

    def while_merging(self, script):
        """메인 체크아웃을 병합하는 사이(post-merge hook) 일어날 일"""
        hook = self.repo / ".git/hooks/post-merge"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\n%s\n" % script, encoding="utf-8")
        hook.chmod(0o755)

    def undone_deletes(self):
        """두 문서의 지움을 실어 병합한 뒤 메인 체크아웃에서 둘 다 되살려 다시 쓴 상태"""
        self.commit(self.work, {"code.py": "x\n"})
        self.put(self.repo, {BOARD: None, OLD: None})
        self.carry()
        self.put(self.repo, {BOARD: "되살린 것\n", OLD: "다시 쓴 것\n"})
        return self.merged()

    def undone_delete_and_both_changed(self):
        """OLD는 지움을 실은 뒤 되살려 다시 썼고, BOARD는 작업과 메인 체크아웃이 다른 줄을 고친 상태"""
        self.commit(self.work, {BOARD: TEN.replace("1", "하나")})
        self.put(self.repo, {OLD: None})
        self.carry()
        self.put(self.repo, {BOARD: TEN.replace("8", "여덟"), OLD: "다시 쓴 것\n"})
        return self.merged()

    def refuse_to_move(self, script):
        """git이 작업 폴더와 색인을 바꾼 뒤 HEAD를 옮기기 직전에 script를 하고 거절한다"""
        hook = self.repo / ".git/hooks/reference-transaction"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\ngrep -q ' refs/heads/main$' || exit 0\n[ \"$1\" = prepared ] || exit 0\n%s\nexit 1\n" % script, encoding="utf-8")
        hook.chmod(0o755)
        return hook

    def merge_by_hand(self, patch):
        """안내한 git diff의 출력을 지금 작업 파일에 합친다"""
        subprocess.run(["git", "-C", str(self.repo), "apply"], input=patch, encoding="utf-8", check=True)

    def docs(self):
        """docs 아래의 파일 이름과 내용"""
        return {str(p.relative_to(self.repo)): read(p) for p in (self.repo / "docs").rglob("*") if p.is_file()}

    def assert_kept_aside(self, code, err, text):
        """끝 코드 1이고, 되돌리지 못한 문서의 내용이 안내에 적힌 자리에 그대로 있다"""
        self.assertEqual(code, 1, err)
        kept = [name for name, found in self.docs().items() if found == text]
        self.assertEqual(len(kept), 1, self.docs())
        self.assertIn(kept[0], err)

    def test_files_beside_undone_delete(self):
        """지움을 실은 뒤 되살린 문서 옆의 커밋 안 한 파일은 이름이 무엇이든 그대로 남음"""
        made = self.undone_deletes()
        drafts = {name + end: "초안 %s\n" % end for name in (BOARD, OLD) for end in (".herdr-sync", ".herdr-sync-1", ".tmp", "~")}
        self.put(self.repo, drafts)
        self.sync()
        self.assertEqual(self.docs(), {BOARD: "되살린 것\n", OLD: "다시 쓴 것\n", PLAN: "plan\n", **drafts})
        self.assertEqual(git(self.repo, "rev-parse", "HEAD").strip(), made)

    def test_cannot_set_aside(self):
        """되살린 문서 가운데 하나라도 치우지 못하면 이미 치운 것을 되돌리고 아무것도 바꾸지 않음"""
        self.undone_deletes()
        folder = self.repo / "docs/status"
        folder.chmod(0o555)
        self.addCleanup(folder.chmod, 0o755)
        self.assert_refused("sync", self.repo, "docs/status")

    def test_second_move_fails(self):
        """둘째 문서를 옮기는 순간 실패해도 아무것도 바꾸지 않고, 제자리에 있는 문서를 잃은 것처럼 알리지 않음"""
        self.undone_deletes()
        broken = self.tmp / "broken"
        self.put(broken, {"sitecustomize.py": "import os\nmove, calls = os.rename, []\n\ndef rename(*a, **k):\n    calls.append(a)\n"
                                              "    if len(calls) == 2:\n        raise OSError('옮기기 고장')\n    return move(*a, **k)\n\nos.rename = rename\n"})
        before = self.snapshot(self.repo)
        code, out, err = self.call("bin/herdr-state-docs", "sync", cwd=self.repo, PYTHONPATH=str(broken))
        self.assertEqual((code, out, self.snapshot(self.repo)), (1, "", before), err)
        self.assertIn("옮기기 고장", err)
        self.assertNotIn("되돌리지 못했다", err)

    def test_recreated_while_merging(self):
        """병합하는 사이 같은 이름의 새 파일이 생겼으면 덮지 않고, 되살린 문서가 있는 자리를 알림. 다른 문서는 되돌림"""
        made = self.undone_deletes()
        self.beside("src.txt")
        self.while_merging("echo 새로 > " + BOARD)
        code, _, err = self.state_docs("sync", self.repo)
        self.assert_kept_aside(code, err, "되살린 것\n")
        self.assertEqual(self.follow(err), {"cat-file": ["되살린 것\n"]})
        self.assertEqual((read(self.repo / BOARD), read(self.repo / OLD), read(self.repo / "code.py")), ("새로\n", "다시 쓴 것\n", "x\n"))
        self.assertEqual(git(self.repo, "rev-parse", "HEAD").strip(), made)

    def test_cannot_put_back(self):
        """되살린 문서를 되돌리지 못하면 지우지 않고 있는 자리를 알림. 작업의 변경과 합칠 다른 문서는 끝까지 맞춤"""
        made = self.undone_delete_and_both_changed()
        self.beside("src.txt")
        self.while_merging("chmod 555 docs/progress")
        self.addCleanup((self.repo / "docs/progress").chmod, 0o755)
        code, _, err = self.state_docs("sync", self.repo)
        self.assert_kept_aside(code, err, "다시 쓴 것\n")
        self.assertEqual(self.follow(err), {"cat-file": ["다시 쓴 것\n"]})
        self.assertEqual((git(self.repo, "rev-parse", "HEAD").strip(), read(self.repo / BOARD)), (made, TEN.replace("1", "하나").replace("8", "여덟")))

    def test_cannot_put_back_deleted_by_worker(self):
        """실은 문서를 작업이 지웠는데 되돌리지 못하면, 그 문서를 알린 뒤에도 다른 문서는 끝까지 맞춤"""
        self.put(self.repo, {OLD: "실은 것\n"})
        self.carry()
        self.commit(self.work, {BOARD: TEN.replace("1", "하나")})
        git(self.work, "rm", "-q", OLD)
        git(self.work, "commit", "-q", "-m", "delete")
        self.put(self.repo, {BOARD: TEN.replace("8", "여덟")})
        self.merged()
        self.while_merging("chmod 555 docs/progress")
        self.addCleanup((self.repo / "docs/progress").chmod, 0o755)
        code, _, err = self.state_docs("sync", self.repo)
        self.assert_kept_aside(code, err, "실은 것\n")
        self.assertEqual(err.count(OLD + ": "), 1, err)
        self.assertEqual(self.follow(err), {"cat-file": ["실은 것\n"]})
        self.assertEqual(read(self.repo / BOARD), TEN.replace("1", "하나").replace("8", "여덟"))

    def sync_with(self, broken):
        """broken을 먼저 실행하는 파이썬으로 부른 sync"""
        folder = self.tmp / "broken"
        self.put(folder, {"sitecustomize.py": broken})
        return self.call("bin/herdr-state-docs", "sync", cwd=self.repo, PYTHONPATH=str(folder))

    def two_docs_to_merge(self):
        """BOARD와 PLAN은 작업과 메인 체크아웃이 다른 줄을 고쳤고, OLD는 지움을 실은 뒤 되살려 다시 쓴 상태"""
        self.commit(self.repo, {PLAN: TEN})
        git(self.repo, "push", "-q", "origin", "main")
        git(self.work, "merge", "-q", "--ff-only", "main")
        self.commit(self.work, {BOARD: TEN.replace("1", "하나"), PLAN: TEN.replace("1", "하나")})
        self.put(self.repo, {OLD: None})
        self.carry()
        self.put(self.repo, {BOARD: TEN.replace("8", "여덟"), PLAN: TEN.replace("8", "여덟"), OLD: "다시 쓴 것\n"})
        return self.merged()

    def test_set_aside_lost(self):
        """치워 둔 자리를 볼 수 없거나 그 자리가 사라져도 성공으로 끝내지 않고, 되돌리지 못한 문서를 모두 알리며 내용을 꺼낼 수 있음"""
        for script in "chmod 000 docs/*/.herdr-sync-*", "rm -rf docs/*/.herdr-sync-*", "rm docs/*/.herdr-sync-*/*":
            with self.subTest(script):
                self.tearDown(), self.doCleanups(), self.setUp()
                made = self.undone_deletes()
                self.beside("src.txt")
                self.while_merging(script)
                code, out, err = self.state_docs("sync", self.repo)
                places = list(self.repo.glob("docs/*/.herdr-sync-*"))
                for place in places:
                    place.chmod(0o755)
                self.assertEqual((code, out), (1, ""), err)
                self.assertEqual((git(self.repo, "rev-parse", "HEAD").strip(), read(self.repo / "code.py")), (made, "x\n"))
                self.assertEqual({name: sorted(said) for name, said in self.follow(err).items()}, {"cat-file": ["다시 쓴 것\n", "되살린 것\n"]})
                for name in BOARD, OLD:
                    self.assertIn(name, err)
                if script.startswith("chmod"):
                    self.assertEqual(len(places), 2)
                    for place in places:
                        self.assertIn(str(place), err)

    def test_one_doc_not_merged(self):
        """작업의 변경을 합치지 못한 문서가 있으면 그것을 알리고, 나머지 문서는 끝까지 맞춤"""
        merged, mine = TEN.replace("1", "하나").replace("8", "여덟"), TEN.replace("8", "여덟")
        for script, left in ("chmod 000 %s", mine), ("echo 새로 >> %s", mine + "새로\n"), ("rm %s", None):
            with self.subTest(script):
                self.tearDown(), self.doCleanups(), self.setUp()
                made = self.two_docs_to_merge()
                self.beside("src.txt")
                self.while_merging(script % BOARD)
                code, out, err = self.state_docs("sync", self.repo)
                if left:
                    (self.repo / BOARD).chmod(0o644)
                self.assertEqual((code, out), (1, ""), err)
                self.assertEqual(self.docs(), {PLAN: merged, OLD: "다시 쓴 것\n", **({BOARD: left} if left else {})})
                self.assertEqual(git(self.repo, "rev-parse", "HEAD").strip(), made)
                self.assertIn(BOARD, err)
                self.assertNotIn(PLAN, err)
                self.assertNotIn("Traceback", err)
                said = self.follow(err)
                self.assertEqual((set(said), said["cat-file"]), ({"cat-file", "diff"}, [mine]))
                if not left:
                    self.put(self.repo, {BOARD: said["cat-file"][0]})
                self.merge_by_hand(*said["diff"])
                self.assertEqual(read(self.repo / BOARD), (left or mine).replace("1", "하나"))

    def test_write_fails_midway(self):
        """합친 내용을 쓰다가 실패해도 고치던 문서가 비거나 잘리지 않음"""
        self.two_docs_to_merge()
        self.beside("src.txt")
        code, _, err = self.sync_with("import builtins\nreal = builtins.open\n\ndef opened(path, mode='r', *a, **k):\n    f = real(path, mode, *a, **k)\n"
                                      "    if mode == 'wb' and str(path).endswith('/board.md'):\n        f.close()\n        raise OSError(28, '디스크가 찼다')\n"
                                      "    return f\n\nbuiltins.open = opened\n")
        self.assertEqual(code, 1, err)
        self.assertEqual(self.docs(), {BOARD: TEN.replace("8", "여덟"), PLAN: TEN.replace("1", "하나").replace("8", "여덟"), OLD: "다시 쓴 것\n"})
        self.assertIn("디스크가 찼다", err)
        said = self.follow(err)
        self.assertEqual(said["cat-file"], [TEN.replace("8", "여덟")])
        self.merge_by_hand(*said["diff"])
        self.assertEqual(read(self.repo / BOARD), TEN.replace("1", "하나").replace("8", "여덟"))

    def test_mode_kept(self):
        """합친 내용을 써도 문서의 실행 권한과 읽기 권한이 그대로임"""
        self.two_docs_to_merge()
        (self.repo / BOARD).chmod(0o640)
        self.sync()
        self.assertEqual((self.repo / BOARD).stat().st_mode & 0o777, 0o640)

    def test_linked_doc(self):
        """메인 체크아웃이 링크로 바꿔 둔 문서: 작업의 변경은 링크 너머에 합치고, 작업이 지웠으면 링크만 지움"""
        mine = TEN.replace("8", "여덟")
        for change, shared, linked in (TEN.replace("1", "하나"), mine.replace("1", "하나"), True), (None, TEN, False):
            with self.subTest(change):
                self.tearDown(), self.doCleanups(), self.setUp()
                self.put(self.work, {BOARD: change})
                git(self.work, "commit", "-q", "-a", "-m", "worker")
                self.put(self.repo, {BOARD: None, "shared.md": mine if change else TEN})
                (self.repo / BOARD).symlink_to("../../shared.md")
                self.merged()
                self.sync()
                self.assertEqual((read(self.repo / "shared.md"), (self.repo / BOARD).is_symlink()), (shared, linked))

    def test_head_unreadable(self):
        """병합이 막힌 뒤 HEAD를 확인할 수 없으면 짐작하지 않고, 처음 까닭과 색인을 맞출 명령을 알림"""
        self.undone_delete_and_both_changed()
        code, _, err = self.sync_with("import subprocess\nreal, merging = subprocess.run, []\n\ndef run(args, *a, **k):\n"
                                      "    if 'merge' in args:\n        merging.append(1)\n"
                                      "    return real(['git', 'no-such-command'] if merging else args, *a, **k)\n\nsubprocess.run = run\n")
        self.assertEqual(code, 1, err)
        self.assertEqual(self.docs(), {BOARD: TEN.replace("8", "여덟"), OLD: "다시 쓴 것\n", PLAN: "plan\n"})
        self.assertIn("git merge:", err)
        self.follow(err, BOARD, OLD)
        self.assertEqual(self.dirty(), [" M " + OLD, " M " + BOARD])

    def lose_head(self):
        """병합이 HEAD를 옮기지 못하고 막힌 뒤 HEAD를 읽을 수 없는 sync. HEAD를 되살린 뒤 안내를 낸다"""
        hook = self.refuse_to_move("mv .git/HEAD .git/HEAD.saved")
        code, out, err = self.state_docs("sync", self.repo, GIT_CEILING_DIRECTORIES=str(self.repo.parent))
        (self.repo / ".git/HEAD.saved").rename(self.repo / ".git/HEAD")
        hook.unlink()
        self.assertEqual((code, out), (1, ""), err)
        return err

    def test_head_unreadable_without_docs(self):
        """맞출 상태 문서가 없으면 HEAD를 확인할 수 없어도 색인을 되돌리라고 하지 않고, 안내를 따라도 사용자가 stage한 것이 그대로임"""
        self.commit(self.work, {"code.py": "x\n"})
        self.merged()
        self.beside("src.txt")
        err = self.lose_head()
        self.assertEqual(self.follow(err), {})
        self.assertEqual(git(self.repo, "show", ":src.txt"), "staged only\n")

    def both_changed(self, names):
        """names의 문서마다 작업과 메인 체크아웃이 다른 줄을 고쳤고, 그 이름을 잘못 읽으면 걸릴 사용자 파일이 옆에 있는 상태"""
        self.commit(self.work, dict.fromkeys(names, TEN))
        self.merged()
        self.sync()
        self.commit(self.work, dict.fromkeys(names, TEN.replace("1", "하나")))
        self.put(self.repo, dict.fromkeys(names, TEN.replace("8", "여덟")))
        self.beside("src.txt", "docs/status/mine.md")
        return self.merged()

    def test_head_unreadable_odd_names(self):
        """이름에 빈칸·따옴표·하이픈·한글·글롭이 든 문서여도 안내대로 하면 그 문서들의 색인만 맞고, 무관한 파일은 그대로임"""
        self.both_changed(ODD)
        err = self.lose_head()
        said = self.follow(err, *ODD)
        self.assertEqual(set(said), {"reset", "diff"})
        self.assertEqual(git(self.repo, "show", ":src.txt"), "staged only\n")
        self.assertEqual(set(git(self.repo, "--literal-pathspecs", "diff", "--name-only", "-z", "--", *ODD).split("\0")), {*ODD, ""})
        self.assertEqual(git(self.repo, "--literal-pathspecs", "diff", "--cached", "--name-only", "--", *ODD), "")

    def test_head_unreadable_after_moving(self):
        """HEAD가 새 커밋으로 옮겨진 뒤 확인할 수 없게 됐어도 안내대로 하면 작업의 변경까지 합칠 수 있음"""
        made = self.undone_delete_and_both_changed()
        self.beside("src.txt")
        code, _, err = self.sync_with("import subprocess\nreal, merging = subprocess.run, []\n\ndef run(args, *a, **k):\n"
                                      "    done = real(['git', 'no-such-command'] if merging else args, *a, **k)\n"
                                      "    if 'merge' in args:\n        merging.append(1)\n        done.returncode = 1\n"
                                      "    return done\n\nsubprocess.run = run\n")
        self.assertEqual((code, git(self.repo, "rev-parse", "HEAD").strip()), (1, made), err)
        said = self.follow(err, BOARD, OLD)
        self.assertEqual(self.dirty(), [" M " + BOARD, "MM src.txt", "?? " + OLD, "?? mine.txt"])
        self.merge_by_hand("diff --git" + next(part for part in said["diff"][0].split("diff --git") if BOARD in part))
        self.assertEqual(read(self.repo / BOARD), TEN.replace("1", "하나").replace("8", "여덟"))

    def test_head_moved_elsewhere(self):
        """병합이 막힌 사이 HEAD가 다른 커밋으로 옮겨졌으면 옛 커밋으로 짐작해 물러나지 않고 멈춤. 안내대로 하면 색인이 지금 HEAD와 맞음"""
        self.undone_delete_and_both_changed()
        self.beside("src.txt")
        other = self.worktree("other")
        moved = self.commit(other, {BOARD: TEN.replace("3", "셋")})
        code, _, err = self.sync_with("import subprocess\nreal = subprocess.run\n\ndef run(args, *a, **k):\n    if 'merge' not in args:\n        return real(args, *a, **k)\n"
                                      "    real(['git', '-C', %r, 'update-ref', 'refs/heads/main', %r], check=True)\n"
                                      "    return real(['git', 'no-such-command'], *a, **k)\n\nsubprocess.run = run\n" % (str(self.repo), moved))
        self.assertEqual((code, git(self.repo, "rev-parse", "HEAD").strip()), (1, moved), err)
        self.assertIn(moved[:12], err)
        self.follow(err, BOARD, OLD)
        self.assertEqual(self.dirty(), [" M " + OLD, " M " + BOARD, "MM src.txt", "?? mine.txt"])
        self.assertEqual(read(self.repo / BOARD), TEN.replace("8", "여덟"))

    def test_docs_not_merged_odd_names(self):
        """이상한 이름의 문서들을 합치지 못해도 안내한 명령이 그 문서의 사본과 작업의 변경을 하나씩 냄"""
        self.both_changed(ODD)
        self.while_merging("chmod 000 " + " ".join(map(shlex.quote, ODD)))
        code, _, err = self.state_docs("sync", self.repo)
        for name in ODD:
            (self.repo / name).chmod(0o644)
        self.assertEqual(code, 1, err)
        said = self.follow(err)
        self.assertEqual((len(said["diff"]), said["cat-file"]), (len(ODD), [TEN.replace("8", "여덟")] * len(ODD)))
        for patch in said["diff"]:
            self.merge_by_hand(patch)
        self.assertEqual({read(self.repo / name) for name in ODD}, {TEN.replace("1", "하나").replace("8", "여덟")})

    def test_odd_names_shown(self):
        """안내에 적은 문서 이름과 치워 둔 자리를 셸에 붙여 넣으면 그 파일 하나를 가리킴"""
        name = "docs/status/notes src.txt"
        self.put(self.repo, {name: "앞\n"})
        self.carry()
        self.merged()
        self.sync()
        git(self.work, "merge", "-q", "--ff-only", "main")
        self.put(self.repo, {name: None})
        self.carry()
        self.put(self.repo, {name: "되살린 것\n"})
        self.merged()
        self.while_merging("echo 새로 > " + shlex.quote(name))
        code, _, err = self.state_docs("sync", self.repo)
        self.assertEqual(code, 1, err)
        kept = [str((self.repo / found).resolve()) for found, text in self.docs().items() if text == "되살린 것\n"]
        self.assertEqual(len(kept), 1)
        words = shlex.split(err, comments=False)
        self.assertIn(kept[0], words)
        self.assertIn(name + ":", words)

    def test_odd_name_keeps_staged_docs(self):
        """글롭처럼 생긴 이름의 문서를 맞춰도 옆 문서에 stage해 둔 내용은 그대로임"""
        self.both_changed(["docs/status/*.md"])
        self.sync()
        self.assertEqual((git(self.repo, "show", ":docs/status/mine.md"), read(self.repo / "docs/status/mine.md")), ("staged only\n", "other draft\n"))

    def assert_staged_kept(self, name):
        """name에 stage한 뒤 더 고친 내용이 있어 아무것도 바꾸지 않고 멈춘다. 안내한 명령은 사라질 내용을 보이기만 한다"""
        self.assert_refused("sync", self.repo, shlex.quote(name), "stage")
        before = self.snapshot(self.repo)
        err = self.state_docs("sync", self.repo)[2]
        self.assertIn(shlex.quote(name), err.split("\n")[0])
        said = self.follow(err)
        self.assertEqual((set(said), self.snapshot(self.repo)), ({"diff"}, before))
        self.assertIn("-stage한 것\n", *said["diff"])

    def test_staged_then_edited(self):
        """맞출 상태 문서에 stage한 뒤 더 고친 것이 있으면 아무것도 바꾸지 않고 멈춤. stage를 작업 파일에 맞추면 다시 맞출 수 있음"""
        for name in [PLAN, *ODD]:
            with self.subTest(name):
                self.tearDown(), self.doCleanups(), self.setUp()
                self.both_changed([name])
                mine = read(self.repo / name)
                self.put(self.repo, {name: mine + "stage한 것\n"})
                git(self.repo, "--literal-pathspecs", "add", "--", name)
                self.put(self.repo, {name: mine})
                self.assert_staged_kept(name)
                git(self.repo, "--literal-pathspecs", "add", "--", name)
                self.sync()
                self.assertEqual(read(self.repo / name), mine.replace("1", "하나"))

    def test_staged_then_undone(self):
        """실은 문서에 stage한 뒤 작업 파일을 커밋된 내용으로 되돌렸거나 지웠어도, stage한 내용을 잃지 않고 멈춤"""
        for latest in TEN, None:
            with self.subTest(latest):
                self.tearDown(), self.doCleanups(), self.setUp()
                self.put(self.repo, {BOARD: TEN + "실은 것\n"})
                self.carry()
                self.merged()
                self.put(self.repo, {BOARD: TEN + "stage한 것\n"})
                git(self.repo, "add", BOARD)
                self.put(self.repo, {BOARD: latest})
                self.assert_staged_kept(BOARD)

    def test_staged_as_is(self):
        """stage한 것이 작업 파일과 같은 문서는 멈추지 않고 작업의 변경과 합침"""
        self.both_changed([PLAN])
        git(self.repo, "add", PLAN)
        self.sync()
        self.assertEqual(read(self.repo / PLAN), TEN.replace("1", "하나").replace("8", "여덟"))

    def test_user_hooks_unaffected(self):
        """싣고 맞추는 사이 도는 사용자의 hook 안에서 git의 글롭이 평소대로 통함"""
        for name in "pre-commit", "post-merge":
            self.while_merging("git ls-files 'sr*.txt' >> %s/seen" % shlex.quote(str(self.tmp)))
            (self.repo / ".git/hooks/post-merge").rename(self.repo / ".git/hooks" / name)
        self.put(self.repo, {BOARD: "실은 것\n"})
        self.carry()
        self.merged()
        self.sync()
        self.assertEqual(read(self.tmp / "seen"), "src.txt\n" * 2)

    def test_git_killed_after_moving(self):
        """git이 HEAD를 옮긴 뒤 죽어도 옛 커밋으로 되돌리려 하지 않고 끝까지 맞추되, 성공으로 끝내지 않음"""
        made = self.undone_delete_and_both_changed()
        self.while_merging("kill -KILL $PPID")
        code, out, err = self.state_docs("sync", self.repo)
        self.assertEqual((code, out), (1, ""), err)
        self.assertEqual(git(self.repo, "rev-parse", "HEAD").strip(), made)
        self.assertEqual(self.docs(), {BOARD: TEN.replace("1", "하나").replace("8", "여덟"), OLD: "다시 쓴 것\n", PLAN: "plan\n"})
        self.assertEqual(self.dirty(), [" M " + BOARD, "?? " + OLD])

    def test_half_merged(self):
        """git이 파일 일부만 바꾸고 멈추면 문서는 되돌리고 바뀐 파일을 알림. 안내대로 되돌리면 다시 맞출 수 있음"""
        self.commit(self.repo, {"sub/keep.txt": "k\n"})
        git(self.repo, "push", "-q", "origin", "main")
        git(self.work, "merge", "-q", "--ff-only", "main")
        self.commit(self.work, {"a.txt": "a\n", "src.txt": "작업\n", "sub/n.txt": "n\n"})
        self.put(self.repo, {OLD: None})
        self.carry()
        self.put(self.repo, {OLD: "다시 쓴 것\n"})
        self.beside("staged.txt")
        made, old = self.merged(), git(self.repo, "rev-parse", "HEAD")
        (self.repo / "sub").chmod(0o555)
        self.addCleanup((self.repo / "sub").chmod, 0o755)
        code, _, err = self.state_docs("sync", self.repo)
        self.assertEqual((code, git(self.repo, "rev-parse", "HEAD"), read(self.repo / OLD)), (1, old, "다시 쓴 것\n"), err)
        for name in "sub/n.txt", "a.txt", "src.txt":
            self.assertIn(name, err)
        self.assertNotIn("mine.txt", err)
        (self.repo / "sub").chmod(0o755)
        self.follow(err, "src.txt", "a.txt")
        self.sync()
        self.assertEqual((git(self.repo, "rev-parse", "HEAD").strip(), self.dirty()), (made, ["AM staged.txt", "?? " + OLD, "?? mine.txt"]))

    def test_half_merged_odd_names(self):
        """git이 색인까지 바꾼 뒤 막혀도, 이상한 이름의 바뀐 파일들만 안내대로 되돌아가고 다시 맞출 수 있음"""
        added, changed, deleted = ["새 파일 src.txt", "*.txt"], ["-q.txt", "it's.txt"], ["지울 것 src.txt"]
        self.commit(self.work, dict.fromkeys(changed + deleted, "앞\n"))
        self.merged()
        self.sync()
        self.commit(self.work, {**dict.fromkeys(changed, "뒤\n"), **dict.fromkeys(added, "새\n"), **dict.fromkeys(deleted)})
        made = self.merged()
        self.beside("src.txt", "staged.txt")
        hook = self.refuse_to_move("")
        before = self.snapshot(self.repo)
        code, _, err = self.state_docs("sync", self.repo)
        hook.unlink()
        self.assertEqual(code, 1, err)
        self.follow(err, *added, *changed, *deleted)
        self.assertEqual(self.snapshot(self.repo), before)
        self.sync()
        self.assertEqual(git(self.repo, "rev-parse", "HEAD").strip(), made)

    def test_half_merged_only_new(self):
        """색인을 쓰지 못한 채 새 파일만 생겼어도 안내를 따르면 그 파일만 지움. 읽을 수 없는 것이 있으면 그것만 빼고 안내함"""
        for unreadable in False, True:
            with self.subTest(unreadable):
                self.tearDown(), self.doCleanups(), self.setUp()
                self.commit(self.work, {"a.txt": "a\n", "b.txt": "b\n"})
                self.merged()
                self.beside("src.txt")
                self.refuse_to_move("git reset -q -- a.txt b.txt" + ("\nchmod 000 a.txt" if unreadable else ""))
                code, _, err = self.state_docs("sync", self.repo)
                if unreadable:
                    (self.repo / "a.txt").chmod(0o644)
                self.assertEqual(code, 1, err)
                self.assertIn("a.txt", err)
                self.assertNotIn("Traceback", err)
                self.follow(err, "a.txt", "b.txt")
                self.assertEqual([(self.repo / name).exists() for name in ("a.txt", "b.txt")], [unreadable, False])

    def test_half_merged_then_edited(self):
        """git이 바꾼 뒤 사용자가 더 고친 파일은 되돌리는 명령에 넣지 않고 이름만 알림. 안내를 따라도 그 내용이 남음"""
        self.commit(self.work, {"a.txt": "a\n", "b.txt": "b\n", "src.txt": "작업\n"})
        self.merged()
        self.refuse_to_move("echo 사용자 >> a.txt\necho 사용자 >> src.txt")
        code, _, err = self.state_docs("sync", self.repo)
        self.assertEqual(code, 1, err)
        self.follow(err, "b.txt")
        self.assertEqual((read(self.repo / "a.txt"), read(self.repo / "src.txt"), (self.repo / "b.txt").exists()), ("a\n사용자\n", "작업\n사용자\n", False))
        for name in "a.txt", "src.txt":
            self.assertIn(name, err)

    def test_cannot_back_out(self):
        """HEAD를 옮기지 못해 물러날 때 색인도 되돌리지 못하면, 처음 까닭과 색인을 맞출 명령을 모두 알림"""
        self.undone_delete_and_both_changed()
        old = git(self.repo, "rev-parse", "HEAD")
        self.refuse_to_move("echo 옮기지 못하게 함 >&2\n: > .git/index.lock")
        code, _, err = self.state_docs("sync", self.repo)
        self.assertEqual((code, git(self.repo, "rev-parse", "HEAD")), (1, old), err)
        self.assertEqual(self.docs(), {BOARD: TEN.replace("8", "여덟"), OLD: "다시 쓴 것\n", PLAN: "plan\n"})
        self.assertIn("옮기지 못하게 함", err)
        (self.repo / ".git/index.lock").unlink()
        self.follow(err, BOARD, OLD)
        self.assertEqual(self.dirty(), [" M " + OLD, " M " + BOARD])

    def test_cannot_back_out_odd_names(self):
        """이상한 이름의 문서들이어도 색인을 맞출 명령이 그 문서들만 맞춤"""
        self.both_changed(ODD)
        before = self.snapshot(self.repo)
        self.refuse_to_move(": > .git/index.lock")
        code, _, err = self.state_docs("sync", self.repo)
        (self.repo / ".git/index.lock").unlink()
        self.assertEqual(code, 1, err)
        self.follow(err, *ODD)
        self.assertEqual(self.snapshot(self.repo), before)

    def test_cannot_look_back(self):
        """물러나면서 git이 바꾼 파일을 확인하지 못하면, 바뀐 파일이 있을 수 있다는 것과 HEAD가 그대로인 것을 알림"""
        self.commit(self.work, {"a.txt": "a\n"})
        self.merged()
        self.beside("src.txt")
        self.refuse_to_move("")
        old = git(self.repo, "rev-parse", "HEAD")
        code, out, err = self.sync_with("import subprocess\nreal, merging = subprocess.run, []\n\ndef run(args, *a, **k):\n"
                                        "    done = real(['git', 'no-such-command'] if merging and 'rev-parse' not in args else args, *a, **k)\n"
                                        "    if 'merge' in args:\n        merging.append(1)\n    return done\n\nsubprocess.run = run\n")
        self.assertEqual((code, out, git(self.repo, "rev-parse", "HEAD")), (1, "", old), err)
        for said in "aborted by hook", "git이 이미 바꾼 파일이 있는지 확인하지 못했다", old[:12]:
            self.assertIn(said, err)
        self.assertEqual(self.follow(err), {})

    def test_cannot_start(self):
        """고치던 내용의 사본을 남기지 못하거나 색인이 잠겨 있으면 아무것도 바꾸지 않음"""
        self.undone_deletes()
        before = self.snapshot(self.repo)
        code, out, err = self.sync_with("import subprocess\nreal = subprocess.run\n\ndef run(args, *a, **k):\n"
                                        "    return real(['git', 'no-such-command'] if 'hash-object' in args else args, *a, **k)\n\nsubprocess.run = run\n")
        self.assertEqual((code, out, self.snapshot(self.repo)), (1, "", before), err)
        lock = self.repo / ".git/index.lock"
        lock.touch()
        self.addCleanup(lock.unlink)
        self.assert_refused("sync", self.repo, "index.lock")

    def test_terminated_while_merging(self):
        """병합하는 사이 끝내라는 신호가 오면 반쯤 바꾼 채 두지 않고, 맞추기를 마친 뒤 그 신호로 끝남"""
        made = self.undone_delete_and_both_changed()
        self.while_merging("kill -TERM $(ps -o ppid= -p $PPID)")
        code, _, err = self.state_docs("sync", self.repo)
        self.assertIn(code, (-15, 143), err)
        self.assertEqual(self.docs(), {BOARD: TEN.replace("1", "하나").replace("8", "여덟"), OLD: "다시 쓴 것\n", PLAN: "plan\n"})
        self.assertEqual(git(self.repo, "rev-parse", "HEAD").strip(), made)

    def test_stopped_with_undone(self):
        """취소한 상태 문서가 있어도 병합이 막히면 아무것도 바꾸지 않음"""
        self.commit(self.work, {"src.txt": "작업\n"})
        self.put(self.repo, {BOARD: "실은 것\n", OLD: None})
        self.carry()
        self.put(self.repo, {BOARD: TEN, OLD: "old\n", "src.txt": "사용자 변경\n"})
        self.merged()
        self.assert_refused("sync", self.repo, "src.txt")

    def test_everything_carried(self):
        """실은 뒤 더 고친 것이 없으면 메인 체크아웃이 원격 main과 같아짐. 작업 worktree에서 불러도 같음"""
        self.put(self.repo, {BOARD: "실은 것\n", "docs/progress/new.md": "새 기록\n"})
        self.carry()
        made = self.merged()
        self.sync(self.work)
        self.assertEqual((git(self.repo, "rev-parse", "HEAD").strip(), self.dirty()), (made, []))
        self.sync()  # 이미 맞춘 뒤 다시 불러도 그대로다

    def test_not_carried(self):
        """싣지 않은 작업의 병합: 고친 상태 문서는 그대로 남고 나머지만 앞으로 감"""
        self.commit(self.work, {"code.py": "x\n"})
        self.put(self.repo, {BOARD: "고치는 중\n"})
        git(self.repo, "add", BOARD)
        self.merged()
        self.sync()
        self.assertEqual((read(self.repo / BOARD), read(self.repo / "code.py")), ("고치는 중\n", "x\n"))

    def test_worker_changed_other_lines(self):
        """작업이 직접 고친 상태 문서면 메인 체크아웃의 변경과 합침"""
        self.commit(self.work, {BOARD: TEN.replace("1", "하나")})
        self.put(self.repo, {BOARD: TEN.replace("8", "여덟")})
        self.merged()
        self.sync()
        self.assertEqual(read(self.repo / BOARD), TEN.replace("1", "하나").replace("8", "여덟"))
        self.assertEqual(self.dirty(), [" M " + BOARD])

    def test_conflict(self):
        """작업이 같은 줄을 다르게 고쳤으면 아무것도 바꾸지 않고 겹친 파일을 알림"""
        self.commit(self.work, {BOARD: TEN.replace("1", "하나"), PLAN: "p\n"})
        self.put(self.repo, {BOARD: TEN.replace("1", "일")})
        self.merged()
        self.assert_refused("sync", self.repo, BOARD)

    def test_new_file_on_both_sides(self):
        """메인 체크아웃의 새 기록과 같은 이름의 다른 기록이 병합됐으면 덮지 않고 멈춤"""
        self.commit(self.work, {"docs/progress/n.md": "작업\n"})
        self.put(self.repo, {"docs/progress/n.md": "메인\n"})
        self.merged()
        self.assert_refused("sync", self.repo, "docs/progress/n.md")

    def test_other_change_in_the_way(self):
        """상태 문서 밖의 고친 파일이 병합과 겹치면 색인까지 그대로 두고 멈춤"""
        self.commit(self.work, {"src.txt": "작업\n", BOARD: TEN.replace("1", "하나")})
        self.put(self.repo, {"src.txt": "사용자 변경\n", BOARD: TEN.replace("8", "여덟")})
        self.merged()
        self.assert_refused("sync", self.repo, "src.txt")

    def test_local_commits(self):
        """메인 체크아웃에 원격에 없는 커밋이 있으면 맞추지 않음"""
        self.commit(self.work, {"code.py": "x\n"})
        self.merged()
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "local")
        self.assert_refused("sync", self.repo, "원격에 없는 커밋")

    def test_other_branch(self):
        """메인 체크아웃이 기본 브랜치가 아니면 맞추지 않음"""
        git(self.repo, "switch", "-q", "-c", "side")
        self.assert_refused("sync", self.repo, "side")


class LightWorkTest(StateDocsCase):
    """경량 기준"""
    ORDER = '<hc from="t1">[배정] T-1 등급: 경량 — 문구'

    def setUp(self):
        super().setUp()
        self.settings(HERDR_LIGHT_MAX_LINES="3", HERDR_CHECK_CMD="true", HERDR_CHECK_FILE_CMD="true")
        self.assertIsNone(self.turn("start", self.ORDER))
        self.commit(self.work, {"a.txt": "a\n"})

    def label(self):
        code, _, err = self.report("[완료] T-1 문구", cwd=self.work)
        self.assertEqual(code, 0, err)
        return self.sent("t9")[-1]

    def test_carried_lines(self):
        """실은 상태 문서의 줄은 경량 기준의 바뀐 줄에 세지 않음"""
        self.put(self.repo, {BOARD: "".join("줄 %d\n" % n for n in range(300))})
        self.carry()
        self.assertIn("(경량)", self.label())

    def test_own_lines(self):
        """작업이 직접 고친 상태 문서와, 상태 문서 밖을 고친 커밋은 꼬리가 있어도 셈"""
        self.put(self.work, {BOARD: TEN * 2, "b.txt": TEN})
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", "상태\n\nHerdr-State-Docs: carried")
        self.assertIn("경량 기준 초과", self.label())


if __name__ == "__main__":
    unittest.main()
