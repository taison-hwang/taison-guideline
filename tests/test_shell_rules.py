"""hook이 셸 명령·편집을 판정한 결과를 고정한다(role-guard, guard-kill, verify-agent의 writes).

기대값은 요구사항이 아니라 hook 코드가 내던 결과다. 구조를 바꿔도 판정이 그대로인지 보려는 것이라, 막아야 하는데 놓치는
경우(*_GAPS 표)도 그 결과대로 적었다. 결함을 고치면 그 줄의 기대값을 함께 바꾼다.
"""
import glob
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.dont_write_bytecode = True  # hook을 모듈로 읽을 때 core/ 아래에 __pycache__를 남기지 않는다
HOOKS = Path(__file__).resolve().parents[1] / "core/hooks"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HOOKS / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


role_guard = load("role_guard", "role-guard.py")
guard_kill = load("guard_kill", "guard-kill.py")
verify_agent = load("verify_agent", "verify-agent.py")
import herdr_lib  # noqa: E402  role-guard.py가 core/bin을 sys.path에 넣는다

CLASSIFY = [  # (명령, classify_command의 결과)
    ("echo x > src/a.ts", [("edit", "> src/a.ts")]),
    ("echo x >> src/a.ts", [("edit", "> src/a.ts")]),
    ("echo x >src/a.py", [("edit", "> src/a.py")]),
    ("echo x>src/a.py", [("edit", "> src/a.py")]),
    ("echo x 2> src/err.log", [("edit", "> src/err.log")]),
    ("echo x &> src/all.log", [("edit", "> src/all.log")]),
    ("echo x >| src/a.py", [("edit", "> src/a.py")]),
    ("echo x > docs/status/../../src/a.ts", [("edit", "> docs/status/../../src/a.ts")]),
    ("cat > src/a.py <<EOF\nx\nEOF", [("edit", "> src/a.py")]),
    ("F=src/a.py; echo x > $F", [("edit", "> $F")]),
    ("echo x > $HOME/proj/a.py", [("edit", "> $HOME/proj/a.py")]),
    ("cd src && echo x > a.py", [("edit", "> a.py")]),
    ("sed -i 's/a/b/' src/a.go", [("edit", "sed -i src/a.go")]),
    ("sed -i '' 's/a/b/' src/a.go", [("edit", "sed -i src/a.go")]),
    ("sed -i -e s/a/b/ src/a.go src/b.go", [("edit", "sed -i src/a.go"), ("edit", "sed -i src/b.go")]),
    ("sed --in-place s/a/b/ src/a.go", [("edit", "sed -i src/a.go")]),
    ("perl -pi -e 's/a/b/' src/a.go", [("edit", "perl -i src/a.go")]),
    ("tee src/a.txt", [("edit", "tee src/a.txt")]),
    ("echo x | tee -a src/a.txt docs/status/b.md", [("edit", "tee src/a.txt")]),
    ("cp docs/status/a.md src/a.md", [("edit", "cp src/a.md")]),
    ("mv a.txt b.txt", [("edit", "mv b.txt")]),
    ("rm -rf src", [("edit", "rm src")]),
    ("truncate -s 0 src/a.log", [("edit", "truncate 0"), ("edit", "truncate src/a.log")]),
    ("install -m 755 a /usr/local/bin/a", [("edit", "install /usr/local/bin/a")]),
    ("ln -s a src/b", [("edit", "ln src/b")]),
    ("gofmt -w .", [("edit", "gofmt -w")]),
    ("python3 -c \"open('src/a.py','w').write('x')\"", [("edit", "python 쓰기 src/a.py")]),
    ("python3 - <<'EOF'\nopen('src/a.py','w')\nEOF", [("edit", "python 쓰기 src/a.py")]),
    ("python3 - <<'EOF'\nfrom pathlib import Path\nPath('src/b.py').write_text('x')\nEOF", [("edit", "python 쓰기 src/b.py")]),
    ("python3 - <<'EOF'\nopen('src/a.py','w')\nEOF\npython3 x.py", [("edit", "python 쓰기 src/a.py")]),
    ("make check", [("check", "make check")]),
    ("make", [("check", "make")]),
    ("npx vitest run", [("check", "npx vitest run")]),
    ("npm test", [("check", "npm test")]),
    ("npm run build", [("check", "npm run build")]),
    ("go test ./...", [("check", "go test ./...")]),
    ("go vet ./...", [("check", "go vet ./...")]),
    ("cargo build", [("check", "cargo build")]),
    ("pytest -q", [("check", "pytest -q")]),
    ("ruff check .", [("check", "ruff check .")]),
    ("docker compose up -d", [("check", "docker compose up -d")]),
    ("docker build .", [("check", "docker build .")]),
    ("uv run pytest", [("check", "uv run pytest")]),
    ("python3 -m pytest -q", [("check", "python -m pytest")]),
    (".agents/bin/herdr-check --affected main", [("check", "herdr-check --affected main")]),
    ("herdr-check", [("check", "herdr-check ")]),
    ("herdr-verify A-01", [("check", "herdr-verify A-01")]),
    ("herdr-verify --bg A-01", [("check", "herdr-verify --bg A-01")]),
    ("herdr-queue run --role w -- make e2e", [("check", "herdr-queue run")]),
    ("herdr-scope A-01 -- npm test", [("check", "npm test")]),
    ("cd docs/.worktrees/x && go test ./...", [("check", "go test ./...")]),
    ("bash -c 'npm test'", [("check", "npm test")]),
    ("sh -c \"echo x > src/a.ts\"", [("edit", "> src/a.ts")]),
    ("timeout 60 make check", [("check", "make check")]),
    ("env FOO=1 make check", [("check", "make check")]),
    ("FOO=1 BAR=2 make check", [("check", "make check")]),
    ("nohup make check &", [("check", "make check")]),
    ("/usr/bin/make check", [("check", "make check")]),
    ("make --dry-run check", [("check", "make --dry-run check")]),
    ("git merge --ff-only b", [("git", "git merge --ff-only b")]),
    ("git -C x rebase main", [("git", "git rebase main")]),
    ("git push", [("git", "git push")]),
    ("git --no-pager merge --ff-only b", [("git", "git merge --ff-only b")]),
    ("git -C . --no-pager rebase main", [("git", "git rebase main")]),
    ("git worktree remove docs/.worktrees/x", [("git", "git worktree remove docs/.worktrees/x")]),
    ("git branch -d x", [("git", "git branch -d x")]),
    ("git stash push", [("git", "git stash push")]),
    ("git tag v1", [("git", "git tag v1")]),
    ("git checkout main", [("git", "git checkout main")]),
    ("git checkout -- src/a.py", [("git", "git checkout -- src/a.py")]),
    ("git reset --hard HEAD~1", [("git", "git reset --hard HEAD~1")]),
    ("git cherry-pick abc", [("git", "git cherry-pick abc")]),
    ("git revert abc", [("git", "git revert abc")]),
    ("git pull", [("git", "git pull")]),
    ("git rm src/a", [("git", "git rm src/a")]),
    ("git mv a b", [("git", "git mv a b")]),
    ("git clean -fd", [("git", "git clean -fd")]),
    ("git switch main", [("git", "git switch main")]),
    ("git restore src/a", [("git", "git restore src/a")]),
    ("git apply x.diff", [("git", "git apply x.diff")]),
    ("git am x.mbox", [("git", "git am x.mbox")]),
    ("git -c x=y push", [("git", "git push")]),
    ("timeout 5 git push", [("git", "git push")]),
    ("cat <<EOF\nEOF\ngit push", [("git", "git push")]),
    ("git add src/a.go && git commit -m x", [("git", "git commit (상태 문서 밖: src/a.go)")]),
    ("git add src/a.go src/b.go src/c.go src/d.go && git commit -m x", [("git", "git commit (상태 문서 밖: src/a.go, src/b.go, src/c.go)")]),
    ("git add docs/status/work-plan.md && git commit -q -m 상태판", []),
    ("git add docs/harness-errors/x.md && git commit -q -m 하네스-오류", []),
    ("git add -A && git commit -m x", []),
    ("git commit -am x", []),
    ("git add . && git commit -m x", []),
    ("sed -i s/a/b/ docs/status/board.md", []),
    ("sed -n 1p src/a.go", []),
    ("perl -e 'print 1'", []),
    ("cp src/a.md docs/status/a.md", []),
    ("gofmt -l .", []),
    ("python3 -c \"open('/tmp/a.txt','w')\"", []),
    ("python3 -c \"open('src/a.py').read()\"", []),
    ("python3 x.py", []),
    ("npm ls", []),
    ("go version", []),
    ("docker compose ps", []),
    ("docker ps", []),
    ("herdr-check --status-of abc1234", []),
    ("herdr-verify --status A-01", []),
    ("herdr-verify --cancel --role worker-2 A-01", []),
    ("herdr-verify -h", []),
    ("herdr-queue status", []),
    ("herdr-scope A-01", []),
    ("bash -c", []),
    ("make --help", []),
    ("make help", []),
    ("npm test --help", []),
    ("git --no-pager log -3", []),
    ("git worktree list", []),
    ("git worktree", []),
    ("git branch", []),
    ("git branch --show-current", []),
    ("git stash list", []),
    ("git tag", []),
    ("git tag -l", []),
    ("git -C x checkout --help", []),
    ("git fetch", []),
    ("git status", []),
    ("git log -3; git merge-base --is-ancestor a main", []),
    ("git", []),
    ("git --git-dir x", []),
    ("hc send t1 \"[병합] herdr-check --affected main 뒤 git merge --ff-only\"", []),
    ("git commit -m \"make check 통과\"", []),
    ("echo 'npm test'", []),
    ("H=~/.claude/herdr/handoff/demo; printf x >> $H/session-ledger.md", []),
    ("cat > /private/tmp/claude-501/p/s/scratchpad/h1.txt <<'EOF'\nx\nEOF", []),
    ("sed -i '' 's/a/b/' ~/.claude/herdr/handoff/demo/session-ledger.md", []),
    ("echo x > /dev/null", []),
    ("echo x 2>&1", []),
    ("echo x >&2", []),
    ("echo x > $UNKNOWN/a", []),
    ("echo x > `pwd`/a", []),
    ("cd /tmp && echo x > a.py", []),
    ("cd $X && echo x > docs/status/a.md", []),
    ("cd $X && echo x > a.py", []),
    ("echo 'unterminated", []),
]

CLASSIFY_GAPS = [  # 알려진 결함: 막아야 할 명령을 지금은 놓치거나(빈 목록) 잘못 막는다
    # B1 셸 예약어 뒤의 명령
    ("if true; then git push; fi", []),
    ("for i in 1; do git push; done", []),
    ("if true; then npm test; fi", []),
    # B2 옵션을 묶은 -c
    ("bash -lc 'git push origin main'", []),
    ("bash -lc 'npm test'", []),
    ("bash -lc 'echo x > src/a.py'", []),
    ("zsh -ic 'npm test'", []),
    # B3 래퍼의 옵션·목록에 없는 래퍼
    ("nice -n 5 git push", []),
    ("sudo -u x git push", []),
    ("env -u X git push", []),
    ("timeout -s KILL 5 git push", []),
    ("setsid git push", []),
    ("xargs git push", []),
    ("eval 'git push'", []),
    ("eval git push", []),
    ("busybox sh -c 'git push'", []),
    # B6 make -n 예외가 맞지 않아 막힌다
    ("make -n", [("check", "make -n")]),
    # B7 인자 없는 git stash
    ("git stash", []),
    # B8 worktree 안의 상대 경로 docs/status
    ("cd docs/.worktrees/x && echo x > docs/status/a.md", []),
    # B9 git commit <경로>
    ("git commit src/a.go -m x", []),
    ("git commit -m x -- src/a.go", []),
    # ${이름} 꼴로 적은 대상
    ("echo x > ${HOME}/proj/a.py", []),
    # python -m pytest 뒤의 -c
    ("python -m pytest -c pytest.ini", []),
    # 목록에 없는 쓰기 명령
    ("touch src/a.py", []),
    ("mkdir src/x", []),
    ("dd of=src/a.py", []),
    ("curl -o src/a.py http://x", []),
    ("patch -p1 < x.diff", []),
]

COMMIT = [  # (명령, 스테이징된 파일, 바뀐 모든 파일, 결과). hook이 git commit 때 넘기는 값
    ("git commit -m x", ["src/a.go"], ["src/a.go"], [("git", "git commit (상태 문서 밖: src/a.go)")]),
    ("git commit -m x", ["docs/status/board.md"], ["docs/status/board.md", "src/z.go"], []),
    ("git add -A && git commit -m x", [], ["src/z.go"], [("git", "git commit (상태 문서 밖: src/z.go)")]),
    ("git add . && git commit -m x", [], ["docs/progress/a.md"], []),
    ("git commit -am x", [], ["docs/status/a.md"], []),
    ("git commit -am x", [], ["src/z.go"], [("git", "git commit (상태 문서 밖: src/z.go)")]),
    ("git commit --all -m x", [], ["src/z.go"], [("git", "git commit (상태 문서 밖: src/z.go)")]),
    ("git commit --amend -m x", ["src/a.go"], [], [("git", "git commit (상태 문서 밖: src/a.go)")]),
    ("bash -c 'git commit -m x'", ["src/a.go"], ["src/a.go"], [("git", "git commit (상태 문서 밖: src/a.go)")]),
    ("git add docs/status/a.md && git commit -m x", ["docs/status/a.md", "src/b.go"], [], [("git", "git commit (상태 문서 밖: src/b.go)")]),
    ("git commit src/a.go -m x", [], ["src/z.go"], []),
]

EDITS = [  # (도구, 입력, classify_edit의 결과). {main}은 저장소 경로
    ("Edit", {"file_path": "{main}/src/a.go"}, [("edit", "{main}/src/a.go")]),
    ("Write", {"file_path": "{main}/docs/design/x.md"}, [("edit", "{main}/docs/design/x.md")]),
    ("MultiEdit", {"file_path": "src/a.go"}, [("edit", "src/a.go")]),
    ("NotebookEdit", {"notebook_path": "{main}/nb/a.ipynb"}, [("edit", "{main}/nb/a.ipynb")]),
    ("Edit", {"file_path": "docs/status/../../core/bin/x.sh"}, [("edit", "docs/status/../../core/bin/x.sh")]),
    ("Edit", {"file_path": "/etc/hosts"}, [("edit", "/etc/hosts")]),
    ("apply_patch", {"command": "*** Begin Patch\n*** Update File: app/main.dart\n*** End Patch"}, [("edit", "app/main.dart")]),
    ("apply_patch", {"input": "*** Begin Patch\n*** Add File: src/new.py\n+x\n*** Delete File: src/old.py\n*** End Patch"}, [("edit", "src/new.py"), ("edit", "src/old.py")]),
    ("apply_patch", {"patch": "*** Begin Patch\n*** Update File: docs/status/a.md\n*** Update File: src/b.py\n*** End Patch"}, [("edit", "src/b.py")]),
    ("Edit", {"file_path": "{main}/docs/status/status-board.md"}, []),
    ("Write", {"file_path": "{main}/docs/progress/2026-11-22--x.md"}, []),
    ("Edit", {"file_path": "docs/status/../progress/x.md"}, []),
    ("Write", {"file_path": "docs/harness-errors/2026-12-20T02-00-00+0900--x.md"}, []),
    ("Write", {"file_path": "docs/harness-errors/../../core/bin/x"}, [("edit", "docs/harness-errors/../../core/bin/x")]),
    ("Write", {"file_path": "docs/harness-errors-old/x.md"}, [("edit", "docs/harness-errors-old/x.md")]),
    ("Write", {"file_path": "~/.claude/herdr/handoff/demo/session-ledger.md"}, []),
    ("Write", {"file_path": "~/.claude/projects/p/memory/x.md"}, []),
    ("Write", {"file_path": "/tmp/x.txt"}, []),
    ("Edit", {"file_path": "$DIR/a.go"}, []),
    ("Edit", {}, []),
    ("Read", {"file_path": "{main}/src/a.go"}, []),
    ("Bash", {"command": "echo x > src/a.go"}, []),
    ("apply_patch", {"command": "*** Begin Patch\n*** Update File: docs/status/a.md\n*** Move to: src/a.py\n*** End Patch"}, []),
]

READS = [  # (도구, 입력, is_code_read)
    ("Read", {"file_path": "src/a.py"}, True),
    ("Read", {"file_path": "README.md"}, False),
    ("Bash", {"command": "cat src/a.go"}, True),
    ("Bash", {"command": "sed -n 1,5p src/a.ts"}, True),
    ("shell", {"command": "head -5 a.rs"}, True),
    ("Bash", {"command": "rg foo src/a.py"}, False),
    ("Bash", {"command": "cat <<EOF\nx.py\nEOF"}, False),
    ("Bash", {"command": ["cat", "a.py"]}, False),
    ("Bash", {"command": "cat 'a.py"}, False),
    ("Bash", {"command": "ls; /bin/cat lib/a.kt"}, True),
    ("Edit", {"file_path": "src/a.py"}, False),
]

PATHS = [  # (경로, 작업 위치를 아는가, allowed_path). None은 정할 수 없음
    ("src/a.go", True, False),
    ("docs/status/a.md", True, True),
    ("docs/progress/a.md", False, True),
    ("src/a.go", False, None),
    ("{main}/docs/status/a.md", True, True),
    ("{main}/docs/harness-errors/a.md", True, True),
    ("{main}/docs/.worktrees/x/docs/status/a.md", True, False),
    ("/tmp/a", True, True),
    ("/dev/null", True, True),
    ("/proc/self/x", True, True),
    ("/etc/hosts", True, False),
    ("~/.claude/herdr/handoff/demo/x", True, True),
    ("~/.claude/projects/p/memory/a.md", True, True),
    ("~/.claude/projects/p/a.jsonl", True, False),
    ("/other/repo/docs/status/a.md", True, True),
    ("/other/worktrees/x/docs/status/a.md", True, False),
    ("$X/a", True, None),
    ("`pwd`/a", True, None),
    ("", True, None),
]

MERGE_ACTS = [  # (명령, (git commit, [병합] 지시, 읽을 수 없는 hc send))
    ("git commit -m x", (True, False, False)),
    ("FOO=1 git commit", (True, False, False)),
    ("git -C x commit -m y", (True, False, False)),
    ("git log", (False, False, False)),
    ("hc send t1 '[병합] T-1'", (False, True, False)),
    ("herdr-tell worker '[병합] T-1'", (False, True, False)),
    ("hc send t1 \"$msg\"", (False, False, True)),
    ("hc send t1 \"$(cat msg)\"", (False, False, True)),
    ("hc send t1 '[배정] T-1 본문에 [병합] 언급'", (False, False, False)),
    ("ls | xargs hc send t1", (False, False, True)),
    ("git commit -m x && hc send t1 '[병합] T-1'", (True, True, False)),
    ("hc ls", (False, False, False)),
    ("echo 'git commit'", (False, False, False)),
    ("echo 'unterminated", (False, False, False)),
]

MERGE_ACTS_GAPS = [  # 알려진 결함: 커밋·[병합] 지시를 놓친다
    # B3 래퍼의 옵션
    ("timeout 5 git commit -m x", (False, False, False)),
    ("nice -n 5 git commit -m x", (False, False, False)),
    ("env -u X git commit -m x", (False, False, False)),
    ("timeout 5 hc send t1 '[병합] T-1'", (False, False, False)),
    # B2 셸 -c 본문
    ("bash -c 'git commit -m x'", (False, False, False)),
    # B1 셸 예약어 뒤의 명령
    ("if true; then git commit -m x; fi", (False, False, False)),
]

MERGE_RULE = [  # (명령, 병합 방식, 막는 이유). None은 막지 않음
    ("git commit -m x", "user", "병합 방식이 user라 하네스는 기본 브랜치에 커밋하지 않는다. 상태 문서는 고치기만 하고 커밋은 사용자가 정한다."),
    ("git commit -m x", "auto", None),
    ("git commit -m x", "approve", None),
    ("git commit -m x", None, "harness.env의 HERDR_MERGE_MODE가 모르는 값이라 커밋과 [병합] 지시를 막는다. auto·approve·user 중 하나로 고친다."),
    ("hc send t1 '[병합] T-1'", "approve", "병합 방식이 approve라 [병합]에 \"승인: <사용자 승인 근거>\" 줄이 있어야 한다. 먼저 [승인요청]으로 사용자 승인을 받는다."),
    ("hc send t1 '[병합] T-1\n승인: 사용자 확인'", "approve", None),
    ("hc send t1 '[병합] T-1'", "auto", None),
    ("hc send t1 '[병합] T-1'", "user", None),
    ("hc send t1 '[병합] T-1'", None, "harness.env의 HERDR_MERGE_MODE가 모르는 값이라 커밋과 [병합] 지시를 막는다. auto·approve·user 중 하나로 고친다."),
    ("hc send t1 \"$msg\"", "approve", "병합 방식이 approve라 hc send의 메시지를 변수·명령 치환 없이 글로 적는다([병합]에 승인 줄이 있는지 봐야 한다)."),
    ("hc send t1 \"$msg\"", "auto", None),
    ("hc send t1 \"$msg\"", None, None),
    ("ls", "user", None),
]

KILLS = [  # (작업 위치, 명령, guard-kill verdict). {main}·{wt}는 메인 체크아웃·linked worktree
    ("main", "pkill -f \"herdr-queue run --role\"", "pkill: 패턴이 다른 세션의 프로세스나 세션 자체의 명령줄(첫 임무 원문 포함)에도 맞을 수 있다"),
    ("wt", "cd app && pkill -f \"make app-it\"", "pkill: 패턴이 다른 세션의 프로세스나 세션 자체의 명령줄(첫 임무 원문 포함)에도 맞을 수 있다"),
    ("main", "killall node", "killall: killall은 이름이 같은 모든 프로세스를 죽인다"),
    ("main", "killall -l", None),
    ("main", "killall5", "killall5: killall5는 모든 프로세스를 죽인다"),
    ("main", "pkill -9 -u $USER", "pkill: pkill -u/-U는 그 사용자의 모든 프로세스에 맞는다"),
    ("main", "sleep 1; pkill chrome", "pkill: 패턴이 다른 세션의 프로세스나 세션 자체의 명령줄(첫 임무 원문 포함)에도 맞을 수 있다"),
    ("main", "kill $(pgrep -f vite)", "pgrep·pidof·ps로 고른 프로세스를 kill에 넘기는 명령은 패턴에 맞는 모든 프로세스를 죽인다"),
    ("main", "pgrep -f vite | xargs kill -9", "pgrep·pidof·ps로 고른 프로세스를 kill에 넘기는 명령은 패턴에 맞는 모든 프로세스를 죽인다"),
    ("main", "ps aux | grep vite | awk \"{print \\$2}\" | xargs kill", "pgrep·pidof·ps로 고른 프로세스를 kill에 넘기는 명령은 패턴에 맞는 모든 프로세스를 죽인다"),
    ("main", "pgrep vite | while read p; do kill $p; done", "pgrep·pidof·ps로 고른 프로세스를 kill에 넘기는 명령은 패턴에 맞는 모든 프로세스를 죽인다"),
    ("main", "for p in $(pgrep vite); do kill $p; done", "pgrep·pidof·ps로 고른 프로세스를 kill에 넘기는 명령은 패턴에 맞는 모든 프로세스를 죽인다"),
    ("main", "pkill -f \"{main}/frontend\"", "pkill: 패턴이 다른 세션의 프로세스나 세션 자체의 명령줄(첫 임무 원문 포함)에도 맞을 수 있다"),
    ("main", "pkill -f \"{main}\"", "pkill: 패턴이 다른 세션의 프로세스나 세션 자체의 명령줄(첫 임무 원문 포함)에도 맞을 수 있다"),
    ("wt", "pkill -f \"{wt}\"", "pkill: 패턴이 다른 세션의 프로세스나 세션 자체의 명령줄(첫 임무 원문 포함)에도 맞을 수 있다"),
    ("main", "timeout 5 pkill -f vite", "pkill: 패턴이 다른 세션의 프로세스나 세션 자체의 명령줄(첫 임무 원문 포함)에도 맞을 수 있다"),
    ("main", "bash -c 'pkill -f vite'", "pkill: 패턴이 다른 세션의 프로세스나 세션 자체의 명령줄(첫 임무 원문 포함)에도 맞을 수 있다"),
    ("main", "kill -9 -1", "kill -1(PID -1)은 이 사용자의 모든 프로세스를 죽인다"),
    ("main", "kill -s KILL -1", "kill -1(PID -1)은 이 사용자의 모든 프로세스를 죽인다"),
    ("main", "kill -- -1", "kill -1(PID -1)은 이 사용자의 모든 프로세스를 죽인다"),
    ("main", "kill -1", "kill -1(PID -1)은 이 사용자의 모든 프로세스를 죽인다"),
    ("main", "FOO=1 pkill node", "pkill: 패턴이 다른 세션의 프로세스나 세션 자체의 명령줄(첫 임무 원문 포함)에도 맞을 수 있다"),
    ("main", "/usr/bin/pkill node", "pkill: 패턴이 다른 세션의 프로세스나 세션 자체의 명령줄(첫 임무 원문 포함)에도 맞을 수 있다"),
    ("main", "pkill -P 4242 node", "pkill: 패턴이 다른 세션의 프로세스나 세션 자체의 명령줄(첫 임무 원문 포함)에도 맞을 수 있다"),
    ("main", "kill 12345", None),
    ("main", "sleep 100 & kill -9 $!", None),
    ("main", "kill -TERM $pid; wait $pid", None),
    ("main", "kill -1 12345", None),
    ("main", "kill -HUP 12345", None),
    ("wt", "pkill -f \"{wt}/node_modules/.bin/vite\"", None),
    ("wt", "pkill -f \"$PWD/app/build\"", None),
    ("wt", "pk\\ill -f {wt}/server", None),  # 원문에 kill 글자가 없어도 이 worktree로 좁힌 것은 알아본다
    ("wt", "pk''ill -f \"$PWD/app/build\"", None),
    ("wt", "kill $(pgrep -f \"{wt}/server\")", None),
    ("main", "pkill -f \"$PWD/app/build\"", "pkill: 패턴이 다른 세션의 프로세스나 세션 자체의 명령줄(첫 임무 원문 포함)에도 맞을 수 있다"),
    ("main", "pkill -P 4242", None),
    ("main", "pkill -P4242", None),
    ("main", "pkill", None),
    ("main", "git commit -m \"pkill -f x 금지\"", None),
    ("main", "grep -n pkill README.md", None),
    ("main", "echo killall", None),
    ("main", "git commit -m \"stop; pkill -f vite\"", None),
    ("main", "grep -rn \"kill $(pgrep\" docs/", None),
    ("main", "git commit -F - <<EOF\npkill -f x\nEOF", None),
    ("main", "ls -la", None),
]

KILL_GAPS = [  # 알려진 결함: 넓은 패턴 kill을 놓친다
    # B3 래퍼의 옵션·목록에 없는 래퍼
    ("sudo -u root pkill -f herdr", None),
    ("nice -n 5 pkill -f herdr", None),
    ("timeout -s KILL 5 pkill -f herdr", None),
    ("ionice pkill -f herdr", None),
    ("env -i pkill node", None),
    ("xargs pkill -f herdr", None),
    ("eval pkill -f herdr", None),
    ("eval 'pkill -f herdr'", None),
    # B2 옵션을 묶은 -c
    ("bash -lc 'pkill -f herdr'", None),
    # B1 셸 예약어 뒤의 명령
    ("if true; then pkill node; fi", None),
    ("while true; do pkill node; done", None),
]

WRITES = [  # (명령, verify-agent writes)
    ("tee target.tsv", True),
    ("echo x > target.tsv", True),
    ("echo x >> target.tsv", True),
    ("cp a target.tsv", True),
    ("mv a b", True),
    ("rm target.tsv", True),
    ("ln -s a b", True),
    ("touch a", True),
    ("truncate -s 0 a", True),
    ("dd if=a of=b", True),
    ("install a b", True),
    ("perl -e 1", True),
    ("ruby -e 1", True),
    ("node -e 1", True),
    ("jq . a.json", True),
    ("python3 x.py", True),
    ("python3.12 -c pass", True),
    ("sed -i s/a/b/ target.tsv", True),
    ("sed --in-place s/a/b/ a", True),
    ("awk -i inplace 1 a", True),
    ("gawk -i inplace 1 a", True),
    ("bash -c 'echo x > target.tsv'", True),
    ("sh -c 'rm a'", True),
    ("eval 'rm a'", True),
    ("eval rm a", True),
    ("env FOO=1 cp a b", True),
    ("FOO=1 cp a b", True),
    ("nohup cp a b", True),
    ("cat a; rm b", True),
    ("cat a | tee b", True),
    ("echo 'unterminated", True),
    ("cat target.tsv", False),
    ("echo x > /dev/null", False),
    ("echo x 2>&1", False),
    ("echo x >&2", False),
    ("sed -n 1p a", False),
    ("awk 1 a", False),
    ("grep -c x target.tsv", False),
    ("bash -c 'cat a'", False),
    ("bash script.sh", False),
    ("cat <<EOF\nrm a\nEOF", False),
    ("echo 'rm a'", False),
    ("ls -la", False),
]

WRITE_GAPS = [  # 알려진 결함: 쓰는 명령을 놓친다
    # B3 래퍼의 옵션·목록에 없는 래퍼
    ("timeout 5 tee target.tsv", False),
    ("nice -n 5 cp a target.tsv", False),
    ("setsid cp a target.tsv", False),
    ("xargs rm target.tsv", False),
    # B2 옵션을 묶은 -c
    ("bash -lc 'echo x > target.tsv'", False),
    # B1 셸 예약어 뒤의 명령
    ("if true; then rm target.tsv; fi", False),
    # 목록에 없는 쓰기 명령
    ("git -C somedir checkout x", False),
    ("find somedir -delete", False),
    ("sort -o target.tsv target.tsv", False),
]


class Repo(unittest.TestCase):
    """메인 체크아웃과 linked worktree가 있는 임시 저장소. HOME은 임시 폴더 밖의 없는 경로로 둔다(임시 폴더 아래는 어디든 써도 된다)"""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.tmp = os.path.realpath(tmp.name)
        cls.main, cls.wt = cls.tmp + "/main", cls.tmp + "/wt"
        git = ["git", "-c", "user.email=t@t", "-c", "user.name=t"]
        subprocess.run(git + ["init", "-q", "-b", "main", cls.main], check=True)
        subprocess.run(git + ["-C", cls.main, "commit", "-q", "--allow-empty", "-m", "i"], check=True)
        subprocess.run(git + ["-C", cls.main, "worktree", "add", "-q", cls.wt, "-b", "wt"], check=True, capture_output=True)
        env = patch.dict(os.environ, {"HOME": "/nonexistent/home"})
        env.start()
        cls.addClassCleanup(env.stop)

    def fill(self, v):
        if isinstance(v, str):
            return v.replace("{main}", self.main).replace("{wt}", self.wt)
        if isinstance(v, dict):
            return {k: self.fill(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return type(v)(self.fill(x) for x in v)
        return v


class RoleGuardTest(Repo):
    def test_shell_command_is_classified_as_out_of_scope_write_check_run_or_history_change(self):
        for cmd, want in CLASSIFY + CLASSIFY_GAPS:
            with self.subTest(cmd=cmd):
                self.assertEqual(role_guard.classify_command(cmd, self.main), want)

    def test_commit_is_judged_by_the_staged_and_changed_files_the_hook_passes(self):
        for cmd, staged, changed, want in COMMIT:
            with self.subTest(cmd=cmd, staged=staged, changed=changed):
                self.assertEqual(role_guard.classify_command(cmd, self.main, staged, changed=changed), want)

    def test_edit_tool_call_is_reported_when_its_path_is_outside_state_documents(self):
        for tool, tool_input, want in EDITS:
            with self.subTest(tool=tool, tool_input=tool_input):
                self.assertEqual(role_guard.classify_edit(tool, self.fill(tool_input), self.main), self.fill(want))

    def test_apply_patch_with_a_list_command_raises_and_so_takes_the_broken_hook_path(self):
        # 알려진 결함 B5: check-edit.sh는 배열도 받지만 role-guard는 고장으로 처리해 막는다
        with self.assertRaises(TypeError):
            role_guard.classify_edit("apply_patch", {"command": ["apply_patch", "*** Update File: docs/status/a.md"]}, self.main)

    def test_reading_a_code_file_directly_is_recognised(self):
        for tool, tool_input, want in READS:
            with self.subTest(tool=tool, tool_input=tool_input):
                self.assertEqual(role_guard.is_code_read(tool, tool_input), want)

    def test_orchestrator_may_write_only_state_documents_ledger_memory_and_temp(self):
        for path, has_cwd, want in PATHS:
            with self.subTest(path=path, has_cwd=has_cwd):
                self.assertEqual(role_guard.allowed_path(self.fill(path), self.main if has_cwd else None), want)

    def test_commit_and_merge_order_are_found_in_a_command(self):
        for cmd, want in MERGE_ACTS + MERGE_ACTS_GAPS:
            with self.subTest(cmd=cmd):
                self.assertEqual(role_guard.merge_acts(cmd), want)

    def test_merge_mode_decides_whether_commit_and_merge_order_are_blocked(self):
        for cmd, mode, want in MERGE_RULE:
            with self.subTest(cmd=cmd, mode=mode), patch.object(herdr_lib, "merge_mode", lambda *a, **k: mode):
                self.assertEqual(role_guard.merge_rule(cmd), want)

    def test_names_that_other_files_read_from_role_guard_stay(self):
        # verify-agent.py의 writes와 herdr-usage --audit가 role-guard.py를 모듈로 읽어 이 이름들을 쓴다
        for name in ("classify_command", "classify_edit", "is_code_read", "tokens_of", "strip_heredocs", "segments",
                     "REDIRECTS", "WRAPPERS"):
            with self.subTest(name=name):
                self.assertTrue(hasattr(role_guard, name))


class ImportCostTest(unittest.TestCase):
    """hook은 도구 호출마다 뜬다. herdr_lib는 가져오는 데 hook 시작 시간의 절반이 들고, UTF-8이 아닌 로캘에서는
    가져올 때 프로세스를 다시 띄워 표준 입력을 읽은 뒤에는 가져올 수 없다."""

    def imported(self, args, role=""):
        env = dict(os.environ, HERDR_ROLE=role, HERDR_NOTIFY="0")
        run = subprocess.run([sys.executable, "-B", "-X", "importtime", *map(str, args)], env=env, text=True,
                             input='{"tool_name": "Bash", "tool_input": {"command": "ls"}}', capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr[-300:])
        return {line.rsplit("|", 1)[1].strip() for line in run.stderr.splitlines() if line.startswith("import time:")}

    def test_role_guard_ends_before_its_imports_in_other_roles(self):
        for role in ("", "commander", "worker-1"):
            with self.subTest(role=role):
                self.assertFalse({"herdr_lib", "herdr_shell", "subprocess"} & self.imported([HOOKS / "role-guard.py"], role))

    def test_guard_kill_judges_without_harness_modules(self):
        self.assertFalse({"herdr_lib", "herdr_shell"} & self.imported([HOOKS / "guard-kill.py"], "worker-1"))

    def test_herdr_shell_does_not_pull_herdr_lib(self):
        code = "import sys; sys.path.insert(0, sys.argv[1]); import herdr_shell"
        got = self.imported(["-c", code, HOOKS.parent / "bin"])
        self.assertIn("herdr_shell", got)
        self.assertNotIn("herdr_lib", got)


class GuardKillTest(Repo):
    def test_kill_by_name_or_pattern_is_blocked_unless_narrowed_to_this_worktree(self):
        for where, cmd, want in KILLS + [("main", c, w) for c, w in KILL_GAPS]:
            with self.subTest(where=where, cmd=cmd):
                self.assertEqual(guard_kill.verdict(self.fill(cmd), getattr(self, where)), want)


class VerifyAgentWritesTest(unittest.TestCase):
    def test_command_that_writes_a_file_is_recognised(self):
        for cmd, want in WRITES + WRITE_GAPS:
            with self.subTest(cmd=cmd):
                self.assertEqual(verify_agent.writes(cmd), want)


class HookRunTest(Repo):
    """hook을 실제로 띄워 끝 코드와 막는 글을 본다"""

    def run_hook(self, file, stdin, **env):
        inbox = tempfile.mkdtemp(dir=self.tmp)
        base = {"PATH": os.environ["PATH"], "HOME": self.tmp + "/home", "HERDR_PROJECT": "demo", "HERDR_HARNESS_INBOX": inbox,
                "HERDR_NOTIFY": "0", "HERDR_TESTING": "1"}
        p = subprocess.run([sys.executable, "-B", str(HOOKS / file)], input=stdin.encode(), env=dict(base, **env),
                           capture_output=True)
        reports = [Path(f).read_text(encoding="utf-8") for f in sorted(glob.glob(inbox + "/*.md"))]
        return p.returncode, p.stdout.decode(), p.stderr.decode(), reports

    def call(self, tool, **tool_input):
        return json.dumps({"tool_name": tool, "cwd": self.main, "tool_input": tool_input})

    def test_role_guard_blocks_orchestrator_with_exit_2_and_names_what_it_found(self):
        rc, out, err, _ = self.run_hook("role-guard.py", self.call("Bash", command="echo x > src/a.ts"), HERDR_ROLE="orchestrator")
        self.assertEqual((rc, out), (2, ""))
        self.assertTrue(err.startswith("role-guard: > src/a.ts — Orchestrator는 "), err)
        self.assertTrue(err.endswith(" 정말 필요하면 [차단]으로 Commander에 올린다.\n"), err)
        rc, _, err, _ = self.run_hook("role-guard.py", self.call("Edit", file_path=self.main + "/src/a.go"), HERDR_ROLE="orchestrator")
        self.assertEqual(rc, 2)
        self.assertTrue(err.startswith("role-guard: %s/src/a.go — " % self.main), err)

    def test_role_guard_lets_state_documents_other_roles_and_the_off_switch_pass(self):
        edit = self.call("Edit", file_path=self.main + "/src/a.go")
        cases = [(self.call("Edit", file_path=self.main + "/docs/status/board.md"), {"HERDR_ROLE": "orchestrator"}),
                 (self.call("Bash", command="git log -3"), {"HERDR_ROLE": "orchestrator"}),
                 (edit, {"HERDR_ROLE": "worker-1"}), (edit, {}), (edit, {"HERDR_ROLE": "orchestrator", "HERDR_ROLE_GUARD": "0"})]
        for stdin, env in cases:
            with self.subTest(stdin=stdin, env=env):
                self.assertEqual(self.run_hook("role-guard.py", stdin, **env)[:3], (0, "", ""))

    def test_broken_role_guard_blocks_only_edits_and_history_changes_and_files_a_report(self):
        rc, _, err, reports = self.run_hook("role-guard.py", '{"tool_name":"Edit",', HERDR_ROLE="orchestrator")
        self.assertEqual(rc, 2)
        self.assertIn("role-guard: hook이 고장 나 이 편집·git 변경을 확인하지 못했다.", err)
        self.assertEqual(len(reports), 1)
        self.assertTrue(reports[0].startswith("# 하네스 고장: role-guard\n"), reports[0])
        self.assertIn('입력 앞부분: {"tool_name":"Edit",', reports[0])
        rc, _, err, reports = self.run_hook("role-guard.py", '{"tool_name":"Bash","tool_input":{"command":"git log', HERDR_ROLE="orchestrator")
        self.assertEqual((rc, err, len(reports)), (0, "", 1))

    def test_guard_kill_blocks_a_role_session_with_exit_2_and_tells_what_to_do_instead(self):
        rc, out, err, _ = self.run_hook("guard-kill.py", self.call("Bash", command="pkill -f vite"), HERDR_ROLE="worker-1")
        self.assertEqual((rc, out), (2, ""))
        self.assertTrue(err.startswith("막음: pkill: "), err)
        self.assertIn("herdr-queue cancel", err)

    def test_guard_kill_lets_pid_kills_other_tools_and_sessions_without_a_role_pass(self):
        kill = self.call("Bash", command="pkill -f vite")
        for stdin, env in [(self.call("Bash", command="kill 12345"), {"HERDR_ROLE": "worker-1"}), ("{}", {"HERDR_ROLE": "worker-1"}), (kill, {})]:
            with self.subTest(stdin=stdin, env=env):
                self.assertEqual(self.run_hook("guard-kill.py", stdin, **env), (0, "", "", []))

    def test_broken_guard_kill_blocks_only_kill_commands_and_files_a_report(self):
        rc, _, err, reports = self.run_hook("guard-kill.py", "not json; pkill -f vite", HERDR_ROLE="worker-1")
        self.assertEqual(rc, 2)
        self.assertIn("막음: guard-kill hook이 고장 나 이 kill 명령을 확인하지 못했다.", err)
        self.assertEqual(len(reports), 1)
        self.assertTrue(reports[0].startswith("# 하네스 고장: guard-kill\n"), reports[0])
        self.assertIn("입력 앞부분: not json; pkill -f vite", reports[0])
        rc, _, err, reports = self.run_hook("guard-kill.py", "not json", HERDR_ROLE="worker-1")
        self.assertEqual((rc, err, len(reports)), (0, "", 1))


if __name__ == "__main__":
    unittest.main()
