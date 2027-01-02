"""설치된 role-guard hook이 Orchestrator에게 워커의 일(편집, 검사, 병합·이력 변경)만 막는지 확인한다.

실행: python3 -B tests/test_role_guard.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다).
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

import installed_project as installed


def setUpModule():
    installed.setUpModule()
    installed.set_setting(installed.project, "HERDR_MERGE_MODE", "")  # 방식마다 다른 커밋 규칙은 test_merge_mode와 test_pr_guard가 본다


def run_guard(role, text, **env):
    return subprocess.run([sys.executable, str(installed.project / ".agents/hooks/role-guard.py")], input=text,
                          env=dict(os.environ, HERDR_ROLE=role, **env), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          encoding="utf-8")


class RoleGuardTest(unittest.TestCase):
    """Orchestrator 역할 경계(role-guard)"""

    def guard(self, role, tool, target):
        key = "command" if tool in ("Bash", "apply_patch") else "file_path"
        return run_guard(role, json.dumps({"tool_name": tool, "cwd": str(installed.project), "tool_input": {key: target}},
                                          ensure_ascii=False))

    def blocks(self, tool, target):
        done = self.guard("orchestrator", tool, target)
        self.assertEqual((done.returncode, done.stdout), (2, ""), (target, done.stderr))
        self.assertTrue(done.stderr.startswith("role-guard: "), done.stderr)
        self.assertNotIn("hook이 고장", done.stderr)  # 고장 나도 편집은 끝 코드 2로 막는다

    def passes(self, tool, target, role="orchestrator"):
        done = self.guard(role, tool, target)
        self.assertEqual(done.returncode, 0, (target, done.stderr))

    def test_parent_of_state_docs(self):
        """역할 경계: docs/status/../.. 로 상태 문서 밖을 고치거나 쓰지 못함"""
        self.blocks("Edit", "docs/status/../../core/bin/x.sh")
        self.blocks("Bash", "echo x > docs/status/../../src/a.ts")
        self.passes("Edit", "docs/status/../progress/x.md")

    def test_git_global_options(self):
        """역할 경계: git 전역 옵션(--no-pager 등) 뒤의 병합·이력 변경도 막음"""
        self.blocks("Bash", "git --no-pager merge --ff-only b")
        self.blocks("Bash", "git -C . --no-pager rebase main")
        self.passes("Bash", "git --no-pager log -3")

    def test_code_and_design_edits(self):
        """역할 경계: 코드·방향 문서 편집 막음(Claude 편집, Codex patch, 셸 쓰기)"""
        self.blocks("Edit", "%s/src/a.go" % installed.project)
        self.blocks("Write", "%s/docs/design/x.md" % installed.project)
        self.blocks("apply_patch", "*** Begin Patch\n*** Update File: app/main.dart\n*** End Patch")
        self.blocks("Bash", "sed -i 's/a/b/' src/a.go")
        self.blocks("Bash", "echo x > src/a.ts")

    def test_checks_and_builds(self):
        """역할 경계: 검사·테스트·빌드 실행 막음"""
        for command in ("make check", "cd docs/.worktrees/x && go test ./...", "npx vitest run",
                        ".agents/bin/herdr-check --affected main", "herdr-verify A-01", "bash -c 'npm test'"):
            self.blocks("Bash", command)

    def test_history_changes(self):
        """역할 경계: 병합·이력 변경과 상태 문서 밖 커밋 막음"""
        for command in ("git merge --ff-only b", "git -C x rebase main", "git push", "git worktree remove docs/.worktrees/x",
                        "git add src/a.go && git commit -m x"):
            self.blocks("Bash", command)

    def test_state_docs_and_ledger(self):
        """역할 경계: 상태 문서·세션 장부·임시 파일 편집과 그 커밋은 통과"""
        self.passes("Edit", "%s/docs/status/status-board.md" % installed.project)
        self.passes("Write", "%s/docs/progress/2026-11-22--x.md" % installed.project)
        self.passes("Write", os.path.expanduser("~/.claude/herdr/handoff/demo/session-ledger.md"))
        self.passes("Bash", 'git add docs/status/work-plan.md && git commit -q -m "상태판"')
        self.passes("Bash", "H=~/.claude/herdr/handoff/demo; printf x >> $H/received.tsv")

    def test_reads_messages_and_help(self):
        """역할 경계: 조회, 지시 메시지 안의 명령 이름, 도움말은 통과"""
        self.passes("Bash", "herdr-check --status-of abc1234; herdr-verify --status A-01; herdr-verify --cancel --role worker-2 A-01; "
                            "git log -3; git merge-base --is-ancestor a main; git worktree list")
        self.passes("Bash", 'hc send t1 "[병합] herdr-check --affected main 뒤 git merge --ff-only"')
        self.passes("Bash", "herdr-verify -h")

    def test_macos_temp_folder_and_bsd_sed(self):
        """역할 경계: macOS 임시 폴더(/private/tmp)와 BSD sed -i '' 로 고치는 세션 장부는 통과(root-auth 보고)"""
        self.passes("Bash", "cat > /private/tmp/claude-501/p/s/scratchpad/h1.txt <<'EOF'\nx\nEOF")
        self.passes("Bash", "sed -i '' 's/| worker-1 | (띄우는 중) |/| worker-1 | t1m5 |/' ~/.claude/herdr/handoff/demo/session-ledger.md")
        self.blocks("Bash", "sed -i '' 's/a/b/' src/a.go")

    def test_unreadable_input(self):
        """역할 경계 고장(입력을 못 읽음): 편집은 막고 조회는 통과, 하네스 보고함에 남김"""
        with tempfile.TemporaryDirectory() as inbox:
            env = {"HERDR_PROJECT": "demo", "HERDR_HARNESS_INBOX": inbox, "HOME": inbox, "HERDR_NOTIFY": "0"}
            edit = run_guard("orchestrator", '{"tool_name":"Edit",', **env)
            self.assertEqual(edit.returncode, 2, edit.stderr)
            self.assertIn("role-guard: hook이 고장", edit.stderr)
            self.assertTrue(list(Path(inbox).glob("demo-role-guard-*.md")))
            read = run_guard("orchestrator", '{"tool_name":"Bash","tool_input":{"command":"git log', **env)
            self.assertEqual(read.returncode, 0, read.stderr)

    def test_other_roles(self):
        """역할 경계: 다른 역할은 보지 않음"""
        self.passes("Bash", "make check", role="worker-1")
        self.passes("Edit", "%s/src/a.go" % installed.project, role="commander")

    def test_switched_off(self):
        """역할 경계: HERDR_ROLE_GUARD=0이면 막지 않음"""
        config = installed.project / ".agents/harness.env"
        before = config.read_text(encoding="utf-8")
        self.addCleanup(config.write_text, before, encoding="utf-8")
        config.write_text(re.sub(r"(?m)^HERDR_ROLE_GUARD=.*", "HERDR_ROLE_GUARD=0", before), encoding="utf-8")
        self.passes("Bash", "make check")

    def test_registered_in_both_tools(self):
        """역할 경계: Claude·Codex 설정에 등록"""
        claude = json.loads((installed.project / ".claude/settings.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
        codex = json.loads((installed.project / ".codex/hooks.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
        for entries in ([e for e in claude if "Edit" in e["matcher"] and "Bash" in e["matcher"]],
                        [e for e in codex if e.get("matcher") is None]):
            commands = [hook["command"] for entry in entries for hook in entry["hooks"]]
            self.assertTrue([c for c in commands if c.endswith("role-guard.py")], commands)


if __name__ == "__main__":
    unittest.main()
