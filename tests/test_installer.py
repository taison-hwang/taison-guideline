"""설치기(bin/harness, bin/harness-adopt)가 실패하거나 낯선 입력을 만났을 때 프로젝트 파일을 어떻게 남기는지 확인한다.

실행: python3 -B tests/test_installer.py
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RULES = "# 지침\n\n<!-- harness:begin -->\n<!-- harness:end -->\n\n## 프로젝트 규칙\n\n- 주업무: 결제 API\n\n## 연락처\n- 담당: 플랫폼팀\n"
FAIL_COMMAND = '"$CLAUDE_PROJECT_DIR"/.agents/hooks/verify-agent.py fail'


def as_root():
    return os.geteuid() == 0


class InstallerCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        (self.tmp / "home").mkdir()
        self.env = dict(os.environ, HOME=str(self.tmp / "home"), LC_ALL="C.UTF-8")
        self.project = self.tmp / "proj"

    def harness(self, *args, root=ROOT, **env):
        return subprocess.run([sys.executable, "-B", str(root / "bin/harness"), *map(str, args)], env=dict(self.env, **env),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")

    def installed(self):
        done = self.harness("init", self.project)
        self.assertEqual(done.returncode, 0, done.stderr)
        return self.project

    def harness_copy_without(self, relative):
        copy = self.tmp / "harness"
        for top in ("bin", "core", "templates"):
            shutil.copytree(ROOT / top, copy / top, ignore=shutil.ignore_patterns("__pycache__"))
        (copy / relative).unlink()
        return copy

    def read_only(self, folder):
        folder.chmod(0o555)
        self.addCleanup(folder.chmod, 0o755)


class FailedWriteTest(InstallerCase):
    @unittest.skipIf(as_root(), "root는 읽기 전용 폴더에도 쓴다")
    def test_instructions_that_cannot_be_written_fail_without_a_leftover_file(self):
        project = self.installed()
        (project / ".agents/project/instructions.md").unlink()
        self.read_only(project / ".agents/project")
        done = self.harness("sync", project)
        self.assertEqual(done.returncode, 1)
        self.assertIn("오류: 만들지 못했다: .agents/project/instructions.md", done.stderr)
        self.assertEqual(os.listdir(project / ".agents/project"), [])

    @unittest.skipIf(as_root(), "root는 읽기 전용 폴더에도 쓴다")
    def test_rules_that_cannot_be_moved_stay_in_agents_md(self):
        project = self.installed()
        (project / ".agents/project/instructions.md").unlink()
        (project / "AGENTS.md").write_text(RULES, encoding="utf-8")
        self.read_only(project / ".agents/project")
        done = self.harness("sync", project)
        self.assertEqual(done.returncode, 1)
        self.assertIn("오류: 프로젝트 지침을 옮기지 못했다", done.stderr)
        self.assertIn("- 주업무: 결제 API", (project / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertEqual(os.listdir(project / ".agents/project"), [])

    @unittest.skipIf(as_root(), "root는 읽기 전용 폴더에도 쓴다")
    def test_rules_survive_in_both_places_when_agents_md_cannot_be_replaced(self):
        project = self.installed()
        shutil.rmtree(project / ".agents/project")
        (project / "AGENTS.md").write_text(RULES, encoding="utf-8")
        self.read_only(project)
        done = self.harness("sync", project)
        self.assertEqual(done.returncode, 1)
        self.assertIn("오류: AGENTS.md를 줄이지 못했다", done.stderr)
        self.assertIn("- 주업무: 결제 API", (project / ".agents/project/instructions.md").read_text(encoding="utf-8"))
        self.assertIn("- 주업무: 결제 API", (project / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertEqual([name for name in os.listdir(project) if name.startswith("AGENTS.md.")], [])

    def test_unreadable_template_names_the_template_then_the_file_and_leaves_nothing(self):
        copy = self.harness_copy_without("templates/intent.md")
        done = self.harness("init", self.project, root=copy)
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stderr.splitlines(), [
            "오류: 템플릿을 읽지 못했다: %s/templates/intent.md" % copy,
            "오류: 만들지 못했다: intent.md"])
        self.assertEqual([name for name in os.listdir(self.project) if name.startswith("intent.md")], [])


class GitignoreTest(InstallerCase):
    def init_with_gitignore(self, text):
        self.project.mkdir()
        (self.project / ".gitignore").write_bytes(text)
        done = self.harness("init", self.project)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout, (self.project / ".gitignore").read_bytes()

    def test_complete_gitignore_is_not_touched_or_announced(self):
        before = b"/docs/.worktrees/\n/graft/\n/.ignore\n"
        out, after = self.init_with_gitignore(before)
        self.assertEqual(after, before)
        self.assertNotIn("추가: .gitignore", out)

    def test_only_missing_entries_are_appended_and_announced(self):
        out, after = self.init_with_gitignore(b"node_modules\n/graft/")
        self.assertEqual(after, b"node_modules\n/graft/\n/docs/.worktrees/\n/.ignore\n")
        self.assertEqual([line for line in out.splitlines() if line.startswith("추가: .gitignore")],
                         ["추가: .gitignore에 /docs/.worktrees/", "추가: .gitignore에 /.ignore"])


class HookSettingsTest(InstallerCase):
    def init_with_settings(self, text):
        (self.project / ".claude").mkdir(parents=True)
        settings = self.project / ".claude/settings.json"
        settings.write_text(text, encoding="utf-8")
        done = self.harness("init", self.project)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout, settings

    def failure_groups(self, settings):
        return json.loads(settings.read_text(encoding="utf-8"))["hooks"]["PostToolUseFailure"]

    def test_settings_of_an_unexpected_shape_are_left_as_they_are_with_a_notice(self):
        for text in ("[]", '{"hooks":[]}', '{"hooks":{"PreToolUse":"x"}}', '{"hooks":{"Stop":[{"hooks":[{"command":7}]}]}}', "{bad"):
            with self.subTest(text):
                shutil.rmtree(self.project, ignore_errors=True)
                out, settings = self.init_with_settings(text)
                self.assertEqual(settings.read_text(encoding="utf-8"), text)
                self.assertIn("확인 필요: .claude/settings.json를 JSON으로 읽지 못해 하네스 hook을 넣지 않았다.", out)

    def test_failure_hook_under_another_matcher_does_not_count_as_installed(self):
        mine = {"matcher": "Bash", "hooks": [{"type": "command", "command": FAIL_COMMAND, "timeout": 60}]}
        _, settings = self.init_with_settings(json.dumps({"hooks": {"PostToolUseFailure": [mine]}}))
        groups = self.failure_groups(settings)
        self.assertEqual(groups[0], mine)
        self.assertEqual([g["matcher"] for g in groups], ["Bash", "Agent"])
        self.assertEqual(groups[1]["hooks"][0]["command"], FAIL_COMMAND)

    def test_wrapped_failure_hook_does_not_count_as_installed(self):
        wrapped = {"matcher": "Agent", "hooks": [{"type": "command", "command": "x " + FAIL_COMMAND}]}
        _, settings = self.init_with_settings(json.dumps({"hooks": {"PostToolUseFailure": [wrapped]}}))
        commands = [h["command"] for g in self.failure_groups(settings) for h in g["hooks"]]
        self.assertEqual(commands, ["x " + FAIL_COMMAND, FAIL_COMMAND])

    def test_wrapped_hook_of_another_event_counts_as_installed(self):
        wrapped = "exec " + '"$CLAUDE_PROJECT_DIR"/.agents/hooks/check-edit.sh'
        _, settings = self.init_with_settings(json.dumps({"hooks": {"PostToolUse": [{"hooks": [{"type": "command", "command": wrapped}]}]}}))
        commands = [h["command"] for g in json.loads(settings.read_text(encoding="utf-8"))["hooks"]["PostToolUse"] for h in g["hooks"]]
        self.assertEqual([c for c in commands if "check-edit.sh" in c], [wrapped])


class EnvNoticeTest(InstallerCase):
    def test_obsolete_and_overriding_settings_are_reported_and_kept(self):
        project = self.installed()
        env = project / ".agents/harness.env"
        text = env.read_text(encoding="utf-8").replace("HERDR_ORCHESTRATOR_MODEL=\n", "HERDR_ORCHESTRATOR_MODEL=opus\n") + "HERDR_MAX_VERIFIERS=1\n"
        env.write_text(text, encoding="utf-8")
        done = self.harness("sync", project)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("harness.env의 더 쓰지 않는 설정: HERDR_MAX_VERIFIERS (하네스가 읽지 않는다. 지워도 된다)", done.stdout)
        self.assertIn("확인: harness.env에 HERDR_ORCHESTRATOR_MODEL을 적어 두어", done.stdout)
        self.assertEqual(env.read_text(encoding="utf-8"), text)


class AdoptTest(InstallerCase):
    def setUp(self):
        super().setUp()
        self.llm = self.tmp / "llm"
        self.llm.write_text('#!/usr/bin/env bash\ncat >"$ADOPT_PROMPT"; cat "$ADOPT_ANSWER"\n', encoding="utf-8")
        self.llm.chmod(0o755)
        self.prompt, self.answer = self.tmp / "prompt.txt", self.tmp / "answer.json"

    def adopt(self, flag, files=None):
        if files is not None:
            self.answer.write_text(json.dumps({"files": files, "report": "## 보고\n옮긴 것 없음"}), encoding="utf-8")
        return self.harness("sync", flag, self.project, ADOPT_PROMPT=str(self.prompt), ADOPT_ANSWER=str(self.answer),
                            HARNESS_ADOPT_CMD=str(self.llm))

    def test_answer_without_files_prints_the_report_and_writes_no_proposal(self):
        self.installed()
        done = self.adopt("--adopt", {})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.splitlines()[-3:], ["옮길 것이 없다. 초안을 만들지 않았다.", "## 보고", "옮긴 것 없음"])
        self.assertFalse((self.project / "docs/status/adopt-proposal").exists())

    def test_apply_refuses_a_proposal_with_a_missing_file_and_changes_nothing(self):
        project = self.installed()
        before = (project / "intent.md").read_text(encoding="utf-8")
        self.assertEqual(self.adopt("--adopt", {"intent.md": "# 새 의도\n", ".agents/project/worker.md": "- 워커\n"}).returncode, 0)
        (project / "docs/status/adopt-proposal/files/intent.md").unlink()
        done = self.adopt("--adopt-apply")
        self.assertEqual(done.returncode, 1)
        self.assertIn("오류: 초안 파일이 없다: intent.md", done.stderr)
        self.assertEqual((project / "intent.md").read_text(encoding="utf-8"), before)
        self.assertFalse((project / ".agents/project/worker.md").exists())
        self.assertTrue((project / "docs/status/adopt-proposal/base.tsv").exists())

    def test_prompt_lists_project_assets_but_not_harness_ones_or_personal_settings(self):
        project = self.project
        (project / ".claude/skills/dev-flow").mkdir(parents=True)
        (project / ".claude/skills/dev-flow/SKILL.md").write_text("---\nname: dev-flow\ndescription: 구현을 맡긴다\n---\n", encoding="utf-8")
        (project / ".claude/agents").mkdir()
        (project / ".claude/agents/implementer.md").write_text("---\nname: implementer\ndescription: 작업을 구현한다\n---\n", encoding="utf-8")
        (project / ".claude/settings.json").write_text('{"hooks":{"Stop":[{"hooks":[{"type":"command","command":"mine.sh"}]}]}}', encoding="utf-8")
        self.installed()
        (project / ".claude/settings.local.json").write_text('{"hooks":{"Stop":[{"hooks":[{"type":"command","command":"secret.sh"}]}]}}', encoding="utf-8")
        self.assertEqual(self.adopt("--adopt", {}).returncode, 0)
        prompt = self.prompt.read_text(encoding="utf-8")
        self.assertIn("- 스킬 `.claude/skills/dev-flow` (프로젝트 스킬): 구현을 맡긴다", prompt)
        self.assertIn("- 에이전트 `.claude/agents/implementer.md`: 작업을 구현한다", prompt)
        self.assertIn("- hook `.claude/settings.json` Stop: `mine.sh`", prompt)
        self.assertNotIn("secret.sh", prompt)
        self.assertNotIn("herdr-verifier.md`", prompt)
        self.assertNotIn(".agents/hooks/", prompt.split("## 하네스 밖 자산")[1])


if __name__ == "__main__":
    unittest.main()
