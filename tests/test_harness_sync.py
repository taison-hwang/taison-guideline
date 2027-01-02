"""bin/harness sync가 프로젝트의 글·설정·hook을 지키면서 하네스 것만 새 판으로 맞추는지, 설치본에 적는 판 번호가 맞는지 확인한다.

실행: python3 -B tests/test_harness_sync.py
시험마다 자기 임시 폴더에 새로 깐 프로젝트를 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import re
import subprocess
import unittest

import installed_project as installed
from installed_project import ROOT, count, lines, read

BEGIN, END = "<!-- harness:begin -->", "<!-- harness:end -->"


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], check=True, stdout=subprocess.PIPE, encoding="utf-8").stdout


def append(path, text):
    with open(str(path), "a", encoding="utf-8") as f:
        f.write(text)


class KeepProjectContentTest(installed.HarnessCase):
    """갱신은 프로젝트 내용을 보존"""

    def setUp(self):
        super().setUp()
        self.project = self.installed()
        self.agents, self.env = self.project / "AGENTS.md", self.project / ".agents/harness.env"
        append(self.agents, "- 고유 규칙 ABC\n")
        append(self.env, "HERDR_MAX_WORKERS=9\n")
        self.skill = self.write("demo/.agents/skills/my-own/SKILL.md", "x\n")

    def sync_twice(self):
        for _ in range(2):
            self.harness("sync", self.project)

    def outside_block(self):
        text = read(self.agents)
        return text[:text.index(BEGIN)], text[text.rindex(END):]

    def test_own_rules(self):
        """고유 규칙 유지"""
        before = self.outside_block()
        self.sync_twice()
        self.assertEqual(self.outside_block(), before)
        self.assertIn("- 고유 규칙 ABC", lines(self.agents))

    def test_single_block(self):
        """블록 중복 없음"""
        self.sync_twice()
        self.assertEqual(count("하네스 기본 규칙", self.agents), 1)

    def test_own_settings(self):
        """환경 값 유지"""
        self.sync_twice()
        self.assertIn("HERDR_MAX_WORKERS=9", lines(self.env))

    def test_own_skill(self):
        """전용 스킬 유지"""
        self.sync_twice()
        self.assertEqual(read(self.skill), "x\n")


class NewSettingsTest(installed.HarnessCase):
    """새 설정 칸은 sync가 끝에 추가"""

    def setUp(self):
        super().setUp()
        self.project = self.installed()
        self.env = self.project / ".agents/harness.env"
        text = re.sub(r"(?m)^HERDR_(VERIFY_MAX_ROUNDS|CHECK_SKIP_PATHS)=.*\n", "", read(self.env))
        text = re.sub(r"(?m)^HERDR_CHECK_TIMEOUT=.*", "HERDR_CHECK_TIMEOUT=1800", text)
        self.env.write_text(text + "HERDR_MAX_VERIFIERS=1\n", encoding="utf-8")
        self.said = self.harness("sync", self.project)
        self.harness("sync", self.project)

    def values(self, key):
        return [line for line in lines(self.env) if line.startswith(key + "=")]

    def line_above(self, line):
        rows = lines(self.env)
        return rows[rows.index(line) - 1]

    def test_defaults(self):
        """빠진 설정을 기본값으로 추가"""
        self.assertIn("HERDR_VERIFY_MAX_ROUNDS=3", lines(self.env))
        self.assertIn("HERDR_CHECK_SKIP_PATHS=", lines(self.env))

    def test_descriptions(self):
        """추가한 설정의 설명도 함께"""
        self.assertIn("같은 작업을 검증할 수 있는 횟수", self.line_above("HERDR_VERIFY_MAX_ROUNDS=3"))
        self.assertIn("예: HERDR_CHECK_SKIP_PATHS", self.line_above("HERDR_CHECK_SKIP_PATHS="))

    def test_existing_value(self):
        """있는 값은 바꾸지 않음"""
        self.assertEqual(self.values("HERDR_CHECK_TIMEOUT"), ["HERDR_CHECK_TIMEOUT=1800"])

    def test_added_once(self):
        """다시 sync해도 중복 없음"""
        for key in ("HERDR_VERIFY_MAX_ROUNDS", "HERDR_CHECK_SKIP_PATHS"):
            self.assertEqual(len(self.values(key)), 1, key)

    def test_announced(self):
        """추가한 칸을 알림"""
        self.assertIn("harness.env에 새 설정 추가: HERDR_VERIFY_MAX_ROUNDS HERDR_CHECK_SKIP_PATHS", self.said)

    def test_obsolete(self):
        """더 쓰지 않는 설정은 알리기만 하고 지우지 않음"""
        self.assertIn("더 쓰지 않는 설정: HERDR_MAX_VERIFIERS", self.said)
        self.assertEqual(self.values("HERDR_MAX_VERIFIERS"), ["HERDR_MAX_VERIFIERS=1"])


class MergeModeTest(installed.HarnessCase):
    """병합 방식 칸(HERDR_MERGE_MODE)"""

    def setUp(self):
        super().setUp()
        self.project = self.installed()
        self.env = self.project / ".agents/harness.env"

    def values(self):
        return [line for line in lines(self.env) if line.startswith("HERDR_MERGE_MODE=")]

    def after_sync(self, line):
        """그 줄(None이면 칸 없음)을 두고 sync한 뒤의 칸"""
        self.env.write_text(re.sub(r"(?m)^HERDR_MERGE_MODE=.*\n", "" if line is None else line + "\n", read(self.env)), encoding="utf-8")
        self.said = self.harness("sync", self.project)
        self.harness("sync", self.project)
        return self.values()

    def test_new_project(self):
        """새 프로젝트(init)의 병합 방식은 pr"""
        self.assertEqual(self.values(), ["HERDR_MERGE_MODE=pr"])

    def test_missing(self):
        """병합 방식 칸이 없던 프로젝트는 sync가 빈 값(auto)으로 붙이고 설명도 함께 붙임. 방식이 바뀌지 않음"""
        self.assertEqual(self.after_sync(None), ["HERDR_MERGE_MODE="])
        self.assertIn("HERDR_MERGE_MODE", self.said)
        rows = lines(self.env)
        self.assertTrue(rows[rows.index("HERDR_MERGE_MODE=") - 1].startswith("#"))

    def test_empty(self):
        """병합 방식 칸을 비워 둔 프로젝트는 sync 뒤에도 빈 값"""
        self.assertEqual(self.after_sync("HERDR_MERGE_MODE="), ["HERDR_MERGE_MODE="])

    def test_chosen(self):
        """병합 방식을 정한 프로젝트는 sync 뒤에도 그 값"""
        for mode in "auto", "approve", "user", "pr":
            with self.subTest(mode):
                self.assertEqual(self.after_sync("HERDR_MERGE_MODE=" + mode), ["HERDR_MERGE_MODE=" + mode])


class BrokenMarkersTest(installed.HarnessCase):
    """AGENTS.md 표시가 어긋나면 sync가 멈추고 글을 지우지 않음"""

    def assert_left_alone(self, text, reason):
        agents = self.installed() / "AGENTS.md"
        agents.write_text(text, encoding="utf-8")
        self.assert_refused(reason, "sync", agents.parent)
        self.assertEqual(read(agents), text)

    def test_reversed(self):
        """표시 순서가 뒤집혀 있으면 sync가 실패하고 AGENTS.md를 그대로 둠"""
        self.assert_left_alone("머리\n%s\n가운데\n%s\n꼬리 글 KEEP\n" % (END, BEGIN), "end 표시가 begin 표시보다 앞에 있다")

    def test_repeated(self):
        """표시가 두 번 나오면 sync가 실패하고 AGENTS.md를 그대로 둠"""
        self.assert_left_alone("머리\n{0}\n{1}\n가운데 KEEP\n{0}\n꼬리 KEEP\n{1}\n".format(BEGIN, END), "표시가 두 번 이상 나온다")


class HarnessVersionTest(installed.HarnessCase):
    """하네스 판 번호"""

    def setUp(self):
        super().setUp()
        self.source = self.harness_copy()

    def install(self, name):
        self.harness("init", self.tmp / name, source=self.source)
        return self.tmp / name / ".agents"

    def test_uncommitted_source(self):
        """하네스 원본에 커밋 안 된 변경이 있으면 판 번호에 +dirty"""
        git(self.source, "init", "-q")
        git(self.source, "add", "-A")
        git(self.source, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "c")
        head = git(self.source, "rev-parse", "--short", "HEAD").strip()
        self.assertEqual(read(self.install("clean") / "harness.version"), head + "\n")
        append(self.source / "core/bin/herdr-notify", "# 고치는 중\n")
        self.assertEqual(read(self.install("dirty") / "harness.version"), head + "+dirty\n")

    def test_bytecode_cache(self):
        """설치는 core/bin의 바이트코드 캐시를 옮기지 않음"""
        self.write("harness/core/bin/__pycache__/herdr_lib.cpython-39.pyc", "")
        installed_bin = self.install("proj") / "bin"
        self.assertTrue((installed_bin / "herdr_lib.py").is_file())
        self.assertFalse((installed_bin / "__pycache__").exists())


class SharedDescriptionTest(installed.HarnessCase):
    """한 설명 묶음 아래 연달아 있는 새 칸도 설명과 함께"""

    def test_second_setting_of_a_group(self):
        """묶음 둘째 칸(HERDR_CHECK_FILE_CMD)을 붙일 때도 그 묶음의 설명을 함께"""
        project = self.installed()
        env = project / ".agents/harness.env"
        env.write_text(re.sub(r"(?m)^HERDR_CHECK_FILE_CMD=.*\n", "", read(env)), encoding="utf-8")
        self.harness("sync", project)
        rows = lines(env)
        added = [i for i, line in enumerate(rows) if line.startswith("HERDR_CHECK_FILE_CMD=")]
        self.assertEqual(len(added), 1)
        self.assertTrue(rows[added[0] - 1].startswith("#"), rows[added[0] - 1])
        self.assertEqual(count("HERDR_CHECK_FILE_CMD: 편집 직후", env), 2)


def commands(path):
    """hook 설정 파일에 등록된 명령 전부"""
    return [hook["command"] for groups in json.loads(read(path))["hooks"].values() for group in groups for hook in group["hooks"]]


class MergeHooksTest(installed.HarnessCase):
    """이미 있는 hook 설정에는 빠진 hook만 합침"""

    def setUp(self):
        super().setUp()
        wrapped = '[ -z "${HERDR_ROLE:-}" ] || exec "$CLAUDE_PROJECT_DIR"/.agents/hooks/check-edit.sh'
        mine = {"permissions": {"deny": ["Read(.env)"]}, "hooks": {
            "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "mine.sh"}]}],
            "PostToolUse": [{"matcher": "Edit|Write|MultiEdit|NotebookEdit", "hooks": [{"type": "command", "command": wrapped}]}]}}
        self.settings = self.write("proj/.claude/settings.json", json.dumps(mine))
        self.codex = self.write("proj/.codex/hooks.json", "{bad\n")
        self.ignore = self.write("proj/.gitignore", ".serena/")
        self.project = self.tmp / "proj"
        self.agent = self.project / ".claude/agents/herdr-verifier.md"
        self.said = self.harness("init", self.project)

    def test_gitignore_without_final_newline(self):
        """.gitignore 끝에 줄바꿈이 없어도 덧붙인 줄이 이어 붙지 않음"""
        self.assertIn(".serena/", lines(self.ignore))
        self.assertIn("/docs/.worktrees/", lines(self.ignore))

    def test_all_harness_hooks(self):
        """hook 합침: 하네스 hook이 모두 들어감"""
        wanted, have = commands(ROOT / "core/config/claude-settings.json"), commands(self.settings)
        self.assertEqual([c for c in wanted if not any(c in x for x in have)], [])
        self.assertEqual(sum(".agents/hooks/" in c for c in have), len(wanted))

    def test_own_settings(self):
        """hook 합침: 프로젝트 설정·hook 유지"""
        self.assertEqual(json.loads(read(self.settings))["permissions"], {"deny": ["Read(.env)"]})
        self.assertIn("mine.sh", commands(self.settings))

    def test_wrapped_command(self):
        """hook 합침: 감싼 명령은 이미 있는 것으로 봄"""
        self.assertEqual(sum("check-edit.sh" in c for c in commands(self.settings)), 1)

    def test_second_sync(self):
        """hook 합침: 다시 sync해도 그대로"""
        before = read(self.settings)
        self.harness("sync", self.project)
        self.assertEqual(read(self.settings), before)

    def test_verifier_agent(self):
        """hook 합침: 이미 있는 설정에도 내장 Agent 검증 hook을 덧붙이고 에이전트 정의를 놓음"""
        self.harness("sync", self.project)
        for call in ("verify-agent.py pre", "verify-agent.py stop"):
            self.assertTrue([c for c in commands(self.settings) if call in c], call)
        self.assertEqual(self.agent.read_bytes(), (ROOT / "core/agents/herdr-verifier.md").read_bytes())

    def test_edited_agent(self):
        """sync는 사용자가 고친 에이전트 정의를 덮어쓰지 않고 알림"""
        self.agent.write_text("mine\n")
        self.assertIn("유지: .claude/agents/herdr-verifier.md", self.harness("sync", self.project))
        self.assertEqual(read(self.agent), "mine\n")

    def test_agent_of_an_old_harness(self):
        """sync는 옛 하네스 판 그대로인 에이전트 정의를 새 판으로 바꿈"""
        path = "core/agents/herdr-verifier.md"
        log = subprocess.run(["git", "-C", str(ROOT), "log", "--format=%H", "--", path], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, encoding="utf-8").stdout.split()
        if len(log) < 2:
            self.skipTest("하네스 원본의 이력이 없는 사본(얕은 복제, 내보낸 폴더)에서는 옛 판을 꺼낼 수 없다")
        self.agent.write_text(git(ROOT, "show", log[1] + ":" + path), encoding="utf-8")
        self.assertIn("갱신: .claude/agents/herdr-verifier.md", self.harness("sync", self.project))
        self.assertEqual(self.agent.read_bytes(), (ROOT / path).read_bytes())

    def test_unreadable_json(self):
        """hook 합침: JSON이 아니면 건드리지 않고 알림"""
        self.assertEqual(read(self.codex), "{bad\n")
        self.harness("sync", self.project)
        self.assertEqual(read(self.codex), "{bad\n")
        self.assertIn("codex/hooks.json를 JSON으로 읽지 못해", self.said)


if __name__ == "__main__":
    unittest.main()
