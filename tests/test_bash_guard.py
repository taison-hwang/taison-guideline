"""설치된 프로젝트의 셸 명령 hook(bash-guard.sh·guard-kill.py)과 herdr-timeout이 막을 것만 막는지 확인한다.

실행: python3 -B tests/test_bash_guard.py
HERDR_TEST_PROJECT가 있으면 그 설치본을 부르고(tests/smoke.sh), 없으면 임시 폴더에 새로 깐다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLAUDE_TRANSCRIPT = "/home/u/.claude/projects/p/s.jsonl"
CODEX_TRANSCRIPT = "/home/u/.codex/sessions/s.jsonl"
IDEOGRAPHIC_SPACE, NO_BREAK_SPACE = "\u3000", "\u00a0"
project = None


def setUpModule():
    global project
    given = os.environ.get("HERDR_TEST_PROJECT")
    if given:
        project = Path(given)
        return
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    os.environ["HERDR_HARNESS_INBOX"] = str(Path(tmp.name) / "inbox")  # 고장 보고가 실제 보고함에 가지 않게
    project = Path(tmp.name) / "demo"
    subprocess.run([sys.executable, "-B", str(ROOT / "bin/harness"), "init", str(project)], check=True,
                   stdout=subprocess.DEVNULL)


def run_hook(name, payload, **env):
    """env의 값이 None이면 그 변수를 지운다"""
    merged = {k: v for k, v in dict(os.environ, **env).items() if v is not None}
    return subprocess.run([str(project / ".agents/hooks" / name)], input=json.dumps(payload, ensure_ascii=False), env=merged,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")


class GuardCase(unittest.TestCase):
    def assert_passes(self, done):
        self.assertEqual(done.returncode, 0, done.stderr)

    def assert_blocks(self, done):
        self.assertEqual((done.returncode, done.stdout), (2, ""), done.stderr)
        self.assertTrue(done.stderr.startswith("bash-guard: "), done.stderr)

    def guard(self, shell, command, background=False, tool="Bash"):
        return run_hook("bash-guard.sh", {"tool_name": tool, "tool_input": {"command": command, "run_in_background": background}},
                        SHELL=shell)

    def passes(self, shell, command, **options):
        self.assert_passes(self.guard(shell, command, **options))

    def blocks(self, shell, command, **options):
        self.assert_blocks(self.guard(shell, command, **options))


class ShellCommandTest(GuardCase):
    """셸 명령 막기(bash-guard)"""

    def claude(self, command, **extra):
        """transcript가 .claude 아래인 Claude Code의 입력"""
        payload = {"tool_name": "Bash", "transcript_path": CLAUDE_TRANSCRIPT,
                   "tool_input": {"command": command, "run_in_background": True, "description": "d"}}
        return run_hook("bash-guard.sh", dict(payload, **extra), SHELL="/bin/zsh")

    def fixed(self, command):
        """막지 않고 돌려준 명령. 권한 판단은 하지 않고 다른 입력 칸은 그대로여야 한다"""
        done = self.claude(command)
        self.assert_passes(done)
        output = json.loads(done.stdout)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "PreToolUse")
        self.assertNotIn("permissionDecision", output)
        self.assertIn("bash-guard", output["additionalContext"])
        updated = output["updatedInput"]
        self.assertEqual(updated, {"command": updated["command"], "run_in_background": True, "description": "d"})
        return updated["command"]

    def blocks_claude_command_alone(self, command):
        self.assert_blocks(run_hook("bash-guard.sh", {"tool_name": "Bash", "transcript_path": "/h/.claude/projects/p/s.jsonl",
                                                      "tool_input": {"command": command}}, SHELL="/bin/zsh"))

    def test_zsh_unquoted_equals_word(self):
        """zsh: 따옴표 없는 ==== 막음"""
        self.blocks("/bin/zsh", "echo ====")

    def test_zsh_double_equals_in_single_brackets(self):
        """zsh: [ a == b ] 막음"""
        self.blocks("/bin/zsh", '[ "$a" == 1 ] && echo ok')

    def test_zsh_harmless_equals(self):
        """zsh: 따옴표 안, [[ ]], $(( )), a==b, 히어독 본문은 통과"""
        self.passes("/bin/zsh", 'echo "===="; [[ $a == 1 ]]; echo $((1 == 1)) a==b --x=y')
        self.passes("/bin/zsh", "cat <<EOF\n====\nEOF")

    def test_bash_equals_word(self):
        """bash에서는 ==== 통과"""
        self.passes("/bin/bash", "echo ====")

    def test_claude_gets_escaped_word(self):
        r"""zsh(Claude): 따옴표 없는 = 낱말은 막지 않고 \= 로 고쳐 돌려줌(권한 판단은 그대로)"""
        self.assertEqual(self.fixed("echo ===="), r"echo \====")
        self.assertEqual(self.fixed('[ "$a" == 1 ] && echo ok'), r'[ "$a" \== 1 ] && echo ok')

    def test_claude_fix_leaves_quoted_text(self):
        """zsh(Claude): 따옴표·a==b·--x=y·여러 줄 따옴표 안은 그대로 두고 밖의 낱말만 고침"""
        self.assertEqual(self.fixed(r'echo "====" \=x; echo ===; echo a==b --x=y'),
                         r'echo "====" \=x; echo \===; echo a==b --x=y')
        self.assertEqual(self.fixed("echo 'a\n==b'\necho =="), "echo 'a\n==b'\necho \\==")

    def test_claude_fixed_command_runs_in_zsh(self):
        """zsh(Claude): 고친 명령은 zsh에서 원래 뜻대로 돈다"""
        done = subprocess.run(["zsh", "-fc", self.fixed("echo ==== && [ x == x ] && echo same")],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8")
        self.assertEqual(done.stdout.rstrip("\n"), "====\nsame")

    def test_codex_and_unknown_tool_are_blocked(self):
        """zsh: Codex(turn_id·.codex 기록)와 어느 쪽인지 모르는 입력은 고치지 않고 막음"""
        self.assert_blocks(self.claude("echo ====", turn_id="t"))
        self.assert_blocks(self.claude("echo ====", transcript_path=CODEX_TRANSCRIPT))
        self.blocks("/bin/zsh", "echo ====")

    def test_claude_unfixable_position(self):
        """zsh(Claude): 고칠 자리를 찾지 못하면(]] 뒤에 붙은 =) 그대로 돌려주지 않고 막음"""
        self.assert_blocks(self.claude("true;[[ -n x ]]=b"))
        self.blocks_claude_command_alone("true;[[ -n x ]]=b")

    def test_claude_other_rule_wins(self):
        """zsh(Claude): 다른 규칙에도 걸리면 고치지 않고 막음"""
        self.blocks_claude_command_alone("echo ==== && git commit --no-verify -m x")

    def test_report_under_timeout(self):
        """timeout으로 감싼 herdr-report 막음"""
        self.blocks("/bin/zsh", 'timeout 60 herdr-report "[완료] A-01 x"')

    def test_background_report(self):
        """백그라운드 herdr-report 막음(도구 옵션, &)"""
        self.blocks("/bin/zsh", 'herdr-report "[완료] A-01 x"', background=True)
        self.blocks("/bin/zsh", 'herdr-report "[완료] A-01 x" &')

    def test_foreground_report(self):
        """앞에서 보내는 herdr-report·--bg는 통과"""
        self.passes("/bin/zsh", 'herdr-report "[완료] A-01 x"')
        self.passes("/bin/zsh", 'herdr-report --bg "[완료] A-01 x" && echo sent')

    def test_recorded_false_positives(self):
        """실제 기록의 오탐: 2>&1, 큰따옴표 안 작은따옴표, merge-base 파이프는 통과"""
        self.passes("/bin/zsh", 'herdr-report "[진행] A-01 x" 2>&1 | tail -3')
        self.passes("/bin/zsh", 'herdr-report "[진행] A-01 it\'s (<16)" && echo ok')
        self.passes("/bin/zsh", "git merge-base main b | cut -c1-7")

    def test_commit_hook_bypass(self):
        """커밋 검사 건너뛰기 막음"""
        self.blocks("/bin/zsh", "git -c core.hooksPath=/dev/null commit -qm x")
        self.blocks("/bin/zsh", "git commit --no-verify -m x")

    def test_no_verify_inside_message(self):
        """메시지 안의 --no-verify는 통과"""
        self.passes("/bin/zsh", 'git commit -m "--no-verify 금지 규칙 추가"')

    def test_piped_merge_then_and(self):
        """병합 출력을 파이프로 넘기고 &&로 이으면 막음"""
        self.blocks("/bin/zsh", "git merge --ff-only b | tail -3 && git branch -d b")
        self.blocks("/bin/zsh", "git rebase main 2>&1 | tail -2 && git log -1")
        self.passes("/bin/zsh", "git rebase main 2>&1 | tail -2; git status")
        self.passes("/bin/zsh", "git merge --ff-only b && git branch -d b")

    def test_plain_screen_into_jq(self):
        """화면 평문(herdr pane read, hc read)을 jq로 넘기면 막음"""
        self.blocks("/bin/zsh", "herdr pane read w4:pW | jq .")
        self.blocks("/bin/zsh", "herdr pane read w4:pW --lines 20 2>&1 | jq -r .x")
        self.blocks("/bin/zsh", "hc read t13x | jq .")

    def test_json_screen_into_jq(self):
        """JSON 출력·평문 그대로 읽기는 통과"""
        self.passes("/bin/zsh", "hc read t13x --json | jq -r .screen")
        self.passes("/bin/zsh", "herdr pane process-info --pane w4:pW | jq .result")
        self.passes("/bin/zsh", "herdr pane read w4:pW --lines 5 2>&1 | tail -3")
        self.passes("/bin/zsh", "herdr pane read w4:pW; hc ls | jq .")
        self.passes("/bin/zsh", 'echo "herdr pane read x | jq"')

    def test_not_a_harness_session(self):
        """하네스 밖 세션과 HERDR_HEAVY_GUARD=0은 막지 않음"""
        payload = {"tool_name": "Bash", "tool_input": {"command": "make check"}}
        self.assert_passes(run_hook("bash-guard.sh", payload, HERDR_PROJECT=None))
        self.assert_passes(run_hook("bash-guard.sh", payload, HERDR_PROJECT="demo", HERDR_HEAVY_GUARD="0"))

    def test_apply_patch_body(self):
        """apply_patch 본문은 보지 않음"""
        self.passes("/bin/zsh", r"*** Add File: x\n+git commit --no-verify", tool="apply_patch")

    def test_registered_in_both_tools(self):
        """Claude·Codex 설정에 PreToolUse 등록"""
        claude = json.loads((project / ".claude/settings.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
        codex = json.loads((project / ".codex/hooks.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
        for entries in ([e for e in claude if e.get("matcher") == "Bash"], codex):
            commands = [hook["command"] for entry in entries for hook in entry["hooks"]]
            self.assertTrue([c for c in commands if c.endswith("bash-guard.sh")], commands)


def unfixable_construct_test(command):
    def test(self):
        self.assert_blocks(self.claude(command))
        self.blocks("/bin/zsh", command)
    test.__doc__ = "zsh(Claude): $( · ` · ${ · (( · [[ · =( 가 있으면 고치지 않고 막음(작은따옴표 없는 입력): " + command
    return test


# 이 구문들 안에서는 따옴표 판정을 믿을 수 없어 고친 명령의 뜻이 바뀌거나 문법 오류가 난다
for number, unfixable in enumerate((
        'echo "$(echo " =a ")"',
        "echo `echo =a`",
        "a=(p q); print -r -- ${(j: =:)a}",
        "(( (1+1) ==2 )) && echo ok",
        "a=(1 2); [[ ${a[1]} == 1 ]] && echo ok",
        "cat =(echo hi)"), 1):
    setattr(ShellCommandTest, "test_claude_unfixable_construct_%d" % number, unfixable_construct_test(unfixable))


class HeavyCommandTest(GuardCase):
    """셸 명령 막기(bash-guard): 무거운 실행은 하네스 세션(HERDR_PROJECT)에서만 막는다"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name)
        (self.cwd / ".verify").mkdir()
        (self.cwd / ".verify/run.sh").write_text("cd frontend\nnpx playwright test e2e/a.spec.ts\n")
        (self.cwd / ".verify/q.sh").write_text("herdr-queue run --role w -- npx playwright test\n")

    def heavy(self, command):
        return run_hook("bash-guard.sh", {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(self.cwd)},
                        HERDR_PROJECT="demo", SHELL="/bin/bash")

    def test_outside_queue(self):
        """무거운 명령을 대기열 밖에서 돌리면 막음"""
        for command in ("cd frontend && npx playwright test --project=chromium e2e/a.spec.ts", "make check",
                        "make e2e E2E_ARGS=x", "cd backend && go test -race ./...", "npx vitest run 2>&1 | tail -8",
                        "pnpm test", "flutter test", "./gradlew assembleDebug"):
            self.assert_blocks(self.heavy(command))

    def test_script_with_heavy_command(self):
        """무거운 명령을 담은 스크립트 실행도 막음"""
        self.assert_blocks(self.heavy("bash .verify/run.sh"))
        self.assert_blocks(self.heavy("./.verify/run.sh >log 2>&1"))
        self.assert_passes(self.heavy("bash .verify/q.sh"))

    def test_queued_or_focused(self):
        """대기열 아래·집중 실행·목록 조회·문자열은 통과"""
        for command in ("herdr-queue run --role worker-1 -- make e2e", "npx playwright test --list e2e/a.spec.ts",
                        "npx vitest run src/a/ 2>&1", "go test ./e2e -run TestX", "flutter test test/a_test.dart",
                        "npm test -- src/a.test.ts", "make lint", 'git commit -m "make check 통과"'):
            self.assert_passes(self.heavy(command))


class MisjudgedCommandTest(GuardCase):
    """셸 명령 hook의 잘못 막기·못 막기"""

    def guard_kill(self, command):
        return run_hook("guard-kill.py", {"tool_name": "Bash", "cwd": str(project), "tool_input": {"command": command}},
                        HERDR_ROLE="worker-1").returncode

    def test_multiline_quotes(self):
        """zsh: 여러 줄 따옴표 안의 ==는 통과(awk, python3 -c)"""
        self.passes("/bin/zsh", "awk '\n$1 == \"x\" { print }\n' f.txt")
        self.passes("/bin/zsh", "python3 -c '\nif a == 1:\n    print(a)\n'")
        self.blocks("/bin/zsh", "echo 'a'\necho ====")

    def test_short_no_verify(self):
        """git commit -n(--no-verify의 짧은 꼴)도 막고 git push -n(dry-run)은 통과"""
        self.blocks("/bin/zsh", "git commit -n -m x")
        self.blocks("/bin/zsh", "git commit -anm x")
        self.passes("/bin/zsh", "git push -n origin main")
        self.passes("/bin/zsh", 'git commit -m "-n 옵션 설명"')

    def test_kill_minus_one(self):
        """kill -1 <PID>(SIGHUP)는 통과하고, PID 자리의 -1은 막음"""
        for command, code in (("kill -1 12345", 0), ("kill -HUP 12345", 0), ("kill -9 -1", 2), ("kill -s KILL -1", 2),
                              ("kill -- -1", 2), ("kill -1", 2)):
            self.assertEqual(self.guard_kill(command), code, command)


class ReviewFindingTest(GuardCase):
    """리뷰 반영: bash-guard 따옴표 해석, commit -n 오탐, herdr-timeout 0초·단위"""

    def test_unpaired_quote_does_not_hide_bypass(self):
        """주석·이스케이프의 짝 없는 작은따옴표 뒤의 커밋 검사 건너뛰기도 막음"""
        self.blocks("/bin/bash", "# don't skip\ngit commit --no-verify -m 'x'")
        self.blocks("/bin/bash", r"echo it\'s; git commit --no-verify -m x")
        self.blocks("/bin/bash", r"echo $'a\'b'; git commit -n -m x")

    def test_other_n_options(self):
        """commit 밖의 -n과 -u<모드>의 n은 막지 않음"""
        self.passes("/bin/zsh", "git log --grep=commit -n 5")
        self.passes("/bin/zsh", "git commit -uno -m x")
        self.blocks("/bin/zsh", "git -C x commit -qn -m y")

    def test_unicode_space_before_hash(self):
        """유니코드 공백(U+3000·NBSP) 뒤의 #는 셸에서 주석이 아니라 뒤 명령을 봄"""
        self.blocks("/bin/zsh", "echo x" + IDEOGRAPHIC_SPACE + "#; git commit --no-verify -m x")
        self.blocks("/bin/zsh", "echo x" + NO_BREAK_SPACE + "#; timeout 5 herdr-report x")
        self.passes("/bin/zsh", "echo x #; git commit --no-verify -m x")

    def test_many_redirections_are_fast(self):
        """N>&M이 많은 명령도 hook 시간 제한(10초) 안에 끝남"""
        started = int(time.time())
        self.passes("/bin/zsh", "git merge a" + " 2>&1" * 30 + " x")
        self.assertLess(int(time.time()) - started, 3)

    def test_quoted_directory_before_commit(self):
        """따옴표로 감싼 -C 경로·--no-pager 뒤의 commit -n도 막음"""
        self.blocks("/bin/zsh", 'git -C "$wt" commit -n -m x')
        self.blocks("/bin/zsh", "git -C 'my dir' commit -n -m x")
        self.blocks("/bin/zsh", "git --no-pager commit -n -m x")
        self.passes("/bin/zsh", 'echo "a"=b')
        self.passes("/bin/zsh", 'echo "===="')

    def test_timeout_units(self):
        """herdr-timeout: 0초는 제한 없음, 30s·1m 같은 단위를 받음"""
        for limit in ("0", "30s", "1m"):
            done = subprocess.run([str(project / ".agents/bin/herdr-timeout"), limit, "true"])
            self.assertEqual(done.returncode, 0, limit)


if __name__ == "__main__":
    unittest.main()
