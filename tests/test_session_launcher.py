"""설치된 herdr-session이 인자와 harness.env로 고르는 도구·모델·effort와, --dry-run으로 내는 명령 줄을 확인한다.

실행: python3 -B tests/test_session_launcher.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import re
import unittest

import installed_project as installed
from installed_project import read

setUpModule = installed.setUpModule
AUTOPILOT = ".agents/skills/running-herdr-autopilot/"
# 검사 이름에 든 글 → 명령 줄에서 그것이 있어야 할 모양. {root}는 프로젝트의 경로다
CLAUDE_PARTS = {
    "role=worker-1": " --label role=worker-1 ",
    "project=demo": " --label project=demo ",
    "HERDR_ROLE=worker-1": " HERDR_ROLE=worker-1 ",
    "HERDR_HOME=": " HERDR_HOME={root} ",
    "bin:": " PATH={root}/.agents/bin:",
    "HERDR_CTX_GUARD_OFF=1": " HERDR_CTX_GUARD_OFF=1 ",
    "CLAUDE_CODE_AUTO_COMPACT_WINDOW=400000": " CLAUDE_CODE_AUTO_COMPACT_WINDOW=400000 ",
    "dangerously-skip-permissions": " claude --dangerously-skip-permissions ",
    "model sonnet": " --model sonnet ",
    "effort high": " --effort high ",
    "A-01": " [배정] A-01\n",
}
CODEX_PARTS = {
    "no-daemon": " codex --no-daemon ",
    "yolo": " --yolo ",
    "dangerously-bypass-hook-trust": " --dangerously-bypass-hook-trust ",
    "model_auto_compact_token_limit=400000": " -c model_auto_compact_token_limit=400000\n",
    "gpt-6.2-astra": " -m gpt-6.2-astra ",
}


class CommandLineTest(installed.LauncherCase):
    """실행기: 명령 줄에 든 것"""


def part_test(part, args):
    def test(self):
        command, _ = self.dry_run(*args)
        self.assertIn(part.format(root=self.project.resolve()), command)
    return test


for tool, parts, launch in (("claude", CLAUDE_PARTS, ("--task", "[배정] A-01", "--model", "sonnet", "worker-1", "claude", "high")),
                            ("codex", CODEX_PARTS, ("orchestrator", "codex"))):
    for number, (title, part) in enumerate(parts.items()):
        method = part_test(part, launch)
        method.__doc__ = "%s 명령에 없음: %s" % (tool, title)
        setattr(CommandLineTest, "test_%s_%02d" % (tool, number), method)


class OptionTest(installed.LauncherCase):
    """실행기: 자율 모드, --here, 부모와의 관계"""

    def test_claude_without_autonomy(self):
        """자율 모드 끄면 claude 권한 우회 없음"""
        self.settings(HERDR_AUTONOMOUS="0")
        self.assertNotIn("dangerously", self.assert_agent("claude", "opus", "medium", "worker-1", "claude")[0])

    def test_codex_without_autonomy(self):
        """자율 모드 끄면 codex yolo 없음"""
        self.settings(HERDR_AUTONOMOUS="0")
        self.assertNotIn("yolo", self.assert_agent("codex", "gpt-6.1-sol", "high", "worker-1", "codex")[0])

    def test_here_outside_terminal(self):
        """--here: hc 터미널 밖이면 hc 터미널을 열고 붙는다"""
        command, _ = self.dry_run("--here", "commander", "codex")
        self.assertRegex(command, "^hc run --bg --json --label role=commander --label project=demo .* && hc attach ")

    def test_here_inside_terminal(self):
        """--here: hc 터미널 안이면 그 터미널에 라벨"""
        command, _ = self.dry_run("--here", "commander", "codex", HC_TERMINAL_ID="t5")
        self.assertRegex(command, "^hc label t5 role=commander project=demo ")

    def test_worker_outlives_parent(self):
        """워커는 부모(Orchestrator)가 끝나도 남음"""
        self.assertIn("--outlive-parent", self.dry_run("worker-1", "codex")[0].split())

    def test_outlive_parent_once(self):
        """--outlive-parent를 적어도 한 번만 붙음"""
        self.assertEqual(self.dry_run("--outlive-parent", "orchestrator", "codex")[0].count("--outlive-parent"), 1)


class SettingsTest(installed.LauncherCase):
    """실행기: harness.env의 역할별 도구·모델·effort"""

    def configure(self):
        self.settings(HERDR_ORCHESTRATOR_TOOL="claude", HERDR_ORCHESTRATOR_MODEL="opus", HERDR_ORCHESTRATOR_EFFORT="high",
                      HERDR_WORKER_TOOL="codex", HERDR_WORKER_MODEL="gpt-6.1-terra", HERDR_WORKER_EFFORT="xhigh")

    def test_no_tool(self):
        """도구 생략·설정 없음이면 거부"""
        self.assert_refused_launch(2, "도구를 정하지 못했다", "--dry-run", "worker-1")

    def test_template(self):
        """harness.env 템플릿에 역할별 도구 칸"""
        env = read(installed.project / ".agents/harness.env")
        for name in ("HERDR_WORKER_TOOL", "HERDR_ORCHESTRATOR_TOOL"):
            self.assertRegex(env, "(?m)^%s=" % name)

    def test_orchestrator(self):
        """Orchestrator 도구·모델을 설정에서"""
        self.configure()
        self.assert_agent("claude", "opus", "high", "orchestrator")

    def test_orchestrator_other_tool(self):
        """Orchestrator 도구 대체는 Astra와 지정 effort"""
        self.configure()
        self.assert_agent("codex", "gpt-6.2-astra", "high", "orchestrator", "codex")

    def test_orchestrator_other_tool_keeps_effort(self):
        """Orchestrator 도구 대체 시 지정 effort 유지"""
        self.configure()
        self.settings(HERDR_ORCHESTRATOR_EFFORT="xhigh")
        self.assert_agent("codex", "gpt-6.2-astra", "xhigh", "orchestrator", "codex")

    def test_orchestrator_below_floor(self):
        """설정한 Claude Sonnet Orchestrator는 시작 전 차단"""
        self.configure()
        self.settings(HERDR_ORCHESTRATOR_MODEL="sonnet")
        self.assert_refused_launch(4, r"\[차단\].*Opus", "--dry-run", "orchestrator")

    def test_worker(self):
        """워커 도구·모델·effort를 설정에서"""
        self.configure()
        self.assertIn(" codex --no-daemon ", self.assert_agent("codex", "gpt-6.1-terra", "xhigh", "worker-1")[0])

    def test_other_effort(self):
        """설정과 다른 effort 인자는 거부"""
        self.configure()
        self.assert_refused_launch(2, "HERDR_WORKER_EFFORT", "--dry-run", "worker-1", "low")

    def test_other_model(self):
        """설정과 다른 --model 인자는 거부"""
        self.configure()
        self.assert_refused_launch(2, "HERDR_WORKER_MODEL", "--dry-run", "--model", "gpt-x", "worker-1")

    def test_same_arguments(self):
        """설정과 같은 인자는 받음"""
        self.configure()
        self.assert_agent("codex", "gpt-6.1-terra", "xhigh", "--model", "gpt-6.1-terra", "worker-1", "xhigh")

    def test_role_without_settings(self):
        """설정이 빈 역할은 인자를 받음"""
        self.configure()
        self.assert_agent("codex", "gpt-6.1-sol", "low", "commander", "codex", "low")

    def test_orchestrator_guide(self):
        """Orchestrator 문서: 설정 값은 인자로 바꾸지 않음"""
        self.assertIn("올리지 않는다. 다른 값을 적으면 실행기가 거부한다", read(installed.project / AUTOPILOT / "references/orchestrator-models.md"))

    def test_skill_example(self):
        """SKILL 예시에 effort 인자 없음"""
        examples = re.findall(r"herdr-session .*worker-1.*", read(installed.project / AUTOPILOT / "SKILL.md"))
        self.assertNotEqual(examples, [])
        self.assertNotIn("worker-1 high", read(installed.project / AUTOPILOT / "SKILL.md"))

    def test_worker_other_tool(self):
        """다른 도구를 적으면 설정 모델을 넘기지 않음"""
        self.configure()
        self.assert_agent("claude", "opus", "medium", "worker-1", "claude")

    def test_verifier_settings(self):
        """워커는 검증 설정을 쓰지 않음"""
        self.configure()
        self.settings(HERDR_VERIFIER_TOOL="claude", HERDR_VERIFIER_MODEL="opus", HERDR_VERIFIER_EFFORT="xhigh")
        self.assertIn(" codex --no-daemon ", self.assert_agent("codex", "gpt-6.1-terra", "xhigh", "worker-1")[0])

    def test_cleared_settings(self):
        """역할 설정을 다시 비움"""
        self.configure()
        self.clear_roles()
        self.assertNotRegex(read(self.project / ".agents/harness.env"), "(?m)^HERDR_[A-Z]+_(TOOL|MODEL|EFFORT)=.")
        for role in ("orchestrator", "worker-1"):
            self.assert_refused_launch(2, "도구를 정하지 못했다", "--dry-run", role)

    def test_codex_orchestrator_below_floor(self):
        """Codex Terra·Luna Orchestrator는 시작 전 차단"""
        for model in ("gpt-6.1-terra", "gpt-6-luna"):
            self.assert_refused_launch(4, r"\[차단\].*" + model, "--dry-run", "--model", model, "orchestrator", "codex")

    def test_orchestrator_top_models(self):
        """상위 Codex Astra와 Claude Fable은 허용"""
        self.assert_agent("codex", "gpt-6.2-astra", "medium", "--model", "gpt-6.2-astra", "orchestrator", "codex")
        self.assert_agent("claude", "fable", "medium", "--model", "fable", "orchestrator", "claude")


if __name__ == "__main__":
    unittest.main()
