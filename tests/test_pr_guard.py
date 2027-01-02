"""병합 방식 pr에서 직접 하는 승인·병합·기본 브랜치 push·강제 push를 bash-guard hook이 막고, 그 밖의 명령과 다른 방식은 막지 않는지 확인한다.

실행: python3 -B tests/test_pr_guard.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed
from installed_project import git

setUpModule = installed.setUpModule

REVIEWS = [
    "gh pr review 7 --approve",
    "gh pr review -a",
    "gh pr review 7 -ab ok",
    "gh -R o/r pr review 7 --approve=true",
    "gh pr review 7 --request-changes -b '고친다'",
    "gh pr review 7 -r --body-file f.md",
]
MERGES = [
    "gh pr merge 7",
    "gh pr merge 7 --merge --match-head-commit abc",
    "gh pr merge --squash --admin",
    "gh pr merge 7 --auto",
    "gh -R o/r pr merge 7",
    "gh pr -R o/r merge 7",
    "cd . && gh pr merge 7",
    "git fetch; gh pr merge 7 | cat",
    "GH_TOKEN=x gh pr merge 7",
    "timeout 30 gh pr merge 7",
    "env A=1 nice -n 5 /opt/homebrew/bin/gh pr merge 7",
    "bash -lc 'gh pr merge 7'",
    "eval 'gh pr merge 7'",
    'echo "$(gh pr merge 7)"',
    "n=$(gh pr merge 7)",
    "echo 7 | xargs -n 1 gh pr merge",
    "herdr-queue run --role worker-1 -- gh pr merge 7",
    "if gh pr merge 7; then echo ok; fi",
]
API = [
    "gh api repos/o/r/pulls/7/reviews -f event=APPROVE",
    "gh api repos/o/r/pulls/7/reviews -f event=REQUEST_CHANGES -f body=x",
    "gh api -X POST /repos/o/r/pulls/7/reviews --input body.json",
    "gh api repos/o/r/pulls/7/reviews/5/events -f event=APPROVE",
    "gh api -XPUT repos/o/r/pulls/7/merge",
    "gh api --method=PUT repos/{owner}/{repo}/pulls/7/merge -f merge_method=squash",
    "gh api repos/o/r/merges -f base=main -f head=pr1",
    "gh api -X PATCH repos/o/r/git/refs/heads/main -f sha=abc",
    "gh api -X PATCH repos/o/r/git/refs/heads/pr1 -f sha=abc -F force=true",
    "gh api -X PUT repos/o/r/contents/a.txt -f message=m -f content=eA==",
    "gh api -X PUT repos/o/r/contents/a.txt -f branch=main -f content=eA==",
    "gh api graphql -f query='mutation { mergePullRequest(input: {pullRequestId: \"x\"}) { clientMutationId } }'",
    "gh api graphql -f query='mutation { addPullRequestReview(input: {event: APPROVE}) { clientMutationId } }'",
    "gh api graphql -f query='mutation { enablePullRequestAutoMerge(input: {}) { clientMutationId } }'",
]
PUSHES = [
    "git push origin main",
    "git push origin HEAD:main",
    "git push origin pr1:refs/heads/main",
    "git push origin pr1 main",
    "git push origin :main",
    "git push origin --delete main",
    "git push --all",
    "git push --mirror",
    "git -C ../main push",
    "cd ../main && git push",
    "git push --force",
    "git push -f origin pr1",
    "git push -fu origin pr1",
    "git push --force-with-lease origin pr1",
    "git push --force-with-lease=pr1:abc origin pr1",
    "git push origin +pr1",
    "git add -A && git commit -q -m x && git push origin HEAD:main",
]
ALLOWED = [
    "git push",
    "git push origin",
    "git push -u origin pr1",
    "git push origin HEAD",
    "git push origin HEAD:pr1",
    "git push origin pr1:feature/main-menu",
    "git push --dry-run origin main",
    "git -C ../main status",
    "git fetch -f origin main",
    "gh pr create --base main --title 'gh pr merge 정리' --body-file b.md",
    "gh pr view 7 --json state",
    "gh pr list",
    "gh pr diff 7",
    "gh pr checks 7",
    "gh pr comment 7 --body '승인은 herdr-review가 한다'",
    "gh pr review 7 --comment -b 'approve -a'",
    "gh pr merge --help",
    "gh api repos/o/r/pulls/7/reviews",
    "gh api repos/o/r/pulls/7/reviews --jq '.[].state'",
    "gh api -X GET repos/o/r/pulls/7/reviews -f per_page=5",
    "gh api repos/o/r/pulls/7/comments -f body=x",
    "gh api repos/o/r/pulls -f title=t -f head=pr1 -f base=main",
    "gh api -X PUT repos/o/r/contents/a.txt -f branch=pr1 -f content=eA==",
    "gh api graphql -f query='query { viewer { login } }'",
    "herdr-review T-1",
    "herdr-review --bg T-1",
    "git commit -m 'gh pr merge 를 막는다'",
    "herdr-report '[진행] T-1 `gh pr merge` 대신 herdr-review를 쓴다'",
    "echo 'git push origin main'",
    "grep -rn 'gh pr review --approve' docs",
    "cat <<'X' >b.md\ngh pr merge 7\nX",
]


class PrGuardTest(installed.CheckCase):
    """병합 방식 pr의 셸 명령 막기"""

    def setUp(self):
        super().setUp()
        self.settings(HERDR_MERGE_MODE="pr")
        remote = self.tmp / "remote.git"
        git(self.tmp, "init", "-q", "--bare", "-b", "main", str(remote))
        git(self.repo, "remote", "add", "origin", str(remote))
        git(self.repo, "push", "-q", "-u", "origin", "main")
        self.work = self.worktree("pr1")
        git(self.work, "push", "-q", "-u", "origin", "pr1")

    def guard(self, command, role="worker-1", cwd=None):
        folder = cwd or self.work
        return self.hook("bash-guard.sh", {"tool_name": "Bash", "cwd": str(folder), "tool_input": {"command": command}}, cwd=folder,
                         HERDR_ROLE=role, SHELL="/bin/bash")

    def blocks(self, commands, reason, **options):
        for command in commands:
            with self.subTest(command):
                code, out, err = self.guard(command, **options)
                self.assertEqual((code, out), (2, ""), err)
                self.assertIn(reason, err)
                self.assertIn("herdr-review", err)

    def passes(self, commands, **options):
        for command in commands:
            with self.subTest(command):
                self.assertEqual(self.guard(command, **options), (0, "", ""))

    def test_reviews(self):
        """pr: 워커가 직접 하는 승인·변경 요청을 막고 herdr-review를 알림"""
        self.blocks(REVIEWS, "승인")

    def test_merges(self):
        """pr: 워커가 직접 하는 gh pr merge를 막음(감싼 명령·명령 치환 포함)"""
        self.blocks(MERGES, "병합")

    def test_api(self):
        """pr: 승인·병합·기본 브랜치 쓰기와 같은 일을 하는 gh api 쓰기를 막음"""
        self.blocks(API, "gh api")

    def test_pushes(self):
        """pr: 기본 브랜치 push와 강제 push를 막음"""
        self.blocks(PUSHES, "push")

    def test_upstream_is_main(self):
        """pr: 인자 없는 push가 기본 브랜치로 가면(메인 체크아웃, upstream이 main) 막음"""
        self.blocks(["git push", "git push origin", "git push origin HEAD"], "push", cwd=self.repo)
        git(self.work, "branch", "-q", "--set-upstream-to=origin/main")
        git(self.work, "config", "push.default", "upstream")
        self.blocks(["git push"], "push")

    def test_other_default_branch(self):
        """pr: 기본 브랜치의 이름은 저장소에서 읽음"""
        git(self.repo, "branch", "-q", "-m", "main", "trunk")
        git(self.repo, "push", "-q", "-u", "origin", "trunk")
        git(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
        self.blocks(["git push origin HEAD:trunk"], "push")
        self.blocks(["gh api -X PATCH repos/o/r/git/refs/heads/trunk -f sha=abc"], "gh api")
        self.passes(["git push origin HEAD:main"])

    def test_allowed(self):
        """pr: 작업 브랜치의 일반 push, PR 만들기, 읽기, 리뷰 실행 명령, 글 속의 명령은 막지 않음"""
        self.passes(ALLOWED)

    def test_roles(self):
        """pr: Orchestrator도 막고, 역할이 없는 단일 세션과 Commander는 막지 않음"""
        direct = ["gh pr merge 7", "gh pr review 7 --approve", "git push origin main"]
        self.blocks(direct, "herdr-review", role="orchestrator")
        self.passes(direct, role="commander")
        self.passes(direct, role="")

    def test_other_modes(self):
        """pr이 아닌 병합 방식(빈 값·auto·approve·user)에서는 이 규칙이 걸리지 않음"""
        for mode in "", "auto", "approve", "user":
            self.settings(HERDR_MERGE_MODE=mode)
            self.passes(["gh pr merge 7", "gh pr review 7 --approve", "git push origin main", "git push -f origin pr1"])


class StateCommitTest(installed.CheckCase):
    """pr에서 Orchestrator의 커밋(role-guard)"""
    ROLE = "orchestrator"

    def guard(self, command):
        return self.hook("role-guard.py", {"tool_name": "Bash", "cwd": str(self.project), "tool_input": {"command": command}})

    def test_commit(self):
        """역할 경계 pr: 상태판도 커밋하지 않음([병합] 지시와 읽기는 통과)"""
        self.settings(HERDR_MERGE_MODE="pr")
        code, out, err = self.guard("git add docs/status/work-plan.md && git commit -q -m s")
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("role-guard: 병합 방식이 pr"), err)
        self.assertIn("herdr-state-docs carry", err)
        for command in 'hc send t1 "[병합] A-01 순서 1"', "git log --grep commit -3":
            self.assertEqual(self.guard(command), (0, "", ""), command)


if __name__ == "__main__":
    unittest.main()
