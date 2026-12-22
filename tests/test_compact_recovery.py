"""설치된 pre-compact·session-start hook이 compact와 /clear 뒤에 역할과 작업 상태를 되살리는지 확인한다.

실행: python3 -B tests/test_compact_recovery.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다).
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import installed_project as installed

setUpModule = installed.setUpModule


class CompactRecoveryTest(unittest.TestCase):
    """compact 복구"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.handoff = self.home / ".claude/herdr/handoff/demo"
        self.handoff.mkdir(parents=True)
        self.state = self.handoff / "worker-1.md"
        self.state.write_text("".join("상태 %d\n" % n for n in range(1, 101)), encoding="utf-8")
        self.compacts = self.handoff / ".worker-1.compacts"

    def hook(self, name, payload, role="worker-1", harness_home=None):
        env = dict(os.environ, HOME=str(self.home), HERDR_ROLE=role, HERDR_PROJECT="demo")
        env.pop("HERDR_HOME", None)
        if harness_home:
            env["HERDR_HOME"] = str(harness_home)
        done = subprocess.run([str(installed.project / ".agents/hooks" / name)], input=json.dumps(payload), env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout

    def pre_compact(self):
        return self.hook("pre-compact.sh", {"cwd": str(installed.project)})

    def start(self, source, **options):
        """세션 시작 hook이 세션에 넣은 글"""
        output = json.loads(self.hook("session-start.sh", {"source": source}, **options))["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "SessionStart")
        self.assertNotEqual(output["additionalContext"], "")
        return output["additionalContext"]

    def recovered(self):
        self.pre_compact()
        return self.start("compact")

    def test_summary_instructions(self):
        """요약 지시 출력"""
        self.assertIn("수용 기준", self.pre_compact())

    def test_snapshot(self):
        """스냅샷 저장"""
        self.pre_compact()
        branch = subprocess.run(["git", "-C", str(installed.project), "branch", "--show-current"], check=True,
                                stdout=subprocess.PIPE, encoding="utf-8").stdout
        self.assertIn("\n브랜치: " + branch, (self.handoff / "worker-1.snapshot.md").read_text(encoding="utf-8"))

    def test_recovery(self):
        """복구 주입"""
        context = self.recovered()
        self.assertIn("compact 복구", context)
        self.assertIn("상태 40", context)

    def test_recovery_gives_no_other_orders(self):
        """compact 복구가 새 작업이나 정리를 지시하지 않음"""
        context = self.recovered()
        self.assertIn("compact 복구", context)
        self.assertNotIn("새 작업", context)
        self.assertNotIn("CLEAR 요청", context)

    def test_state_length(self):
        """상태 길이 제한"""
        context = self.recovered()
        self.assertIn("\n상태 1\n", context)
        self.assertNotIn("상태 41", context)

    def test_compact_count(self):
        """compact 횟수 누적"""
        for count in ("1", "2"):
            self.start("compact")
            self.assertEqual(self.compacts.read_text().strip(), count)

    def test_role_after_clear(self):
        """clear 뒤 역할과 경로 주입"""
        context = self.start("clear")
        self.assertIn("references/worker.md", context)
        self.assertIn("operating-herdr-sessions", context)

    def test_no_state_after_clear(self):
        """clear 뒤에는 상태 파일을 넣지 않음"""
        self.assertNotIn("상태 1", self.start("clear"))

    def test_clear_resets_compact_count(self):
        """clear로 compact 횟수 초기화"""
        self.compacts.write_text("1\n")
        self.start("clear")
        self.assertFalse(self.compacts.exists())

    def test_orchestrator_reference(self):
        """Orchestrator 역할 파일 안내"""
        self.assertIn("references/orchestrator.md", self.start("startup", role="orchestrator"))

    def guide_line(self, **options):
        """[프로젝트 지침] 줄"""
        lines = [line for line in self.start("startup", harness_home=installed.project, **options).splitlines()
                 if "[프로젝트 지침]" in line]
        self.assertEqual(len(lines), 1, lines)
        return lines[0]

    def add_role_guides(self):
        for name in ("worker.md", "commander.md"):
            guide = installed.project / ".agents/project" / name
            guide.write_text("- 역할 전용\n", encoding="utf-8")
            self.addCleanup(guide.unlink)

    def test_project_guides(self):
        """세션 시작: 프로젝트 공통 지침과 자기 역할 지침의 경로를 주입"""
        self.add_role_guides()
        line = self.guide_line()
        for name in ("instructions.md", "worker.md"):
            self.assertIn("%s/.agents/project/%s" % (installed.project, name), line)

    def test_other_role_guides(self):
        """세션 시작: 다른 역할의 지침과 없는 역할 파일은 주입하지 않음"""
        self.add_role_guides()
        line = self.guide_line(role="orchestrator")
        self.assertIn("%s/.agents/project/instructions.md" % installed.project, line)
        for name in ("worker.md", "commander.md", "orchestrator.md"):
            self.assertNotIn(name, line)

    def test_no_project_guide(self):
        """세션 시작: 프로젝트 지침 파일이 없으면 그 줄을 넣지 않음"""
        guide = installed.project / ".agents/project/instructions.md"
        kept = self.home / "instructions.md"
        shutil.move(str(guide), str(kept))
        self.addCleanup(shutil.move, str(kept), str(guide))
        self.assertNotIn("[프로젝트 지침]", self.start("startup", harness_home=installed.project))

    def test_missing_state(self):
        """상태 파일 없을 때 안내"""
        self.state.unlink()
        self.assertIn("상태 파일 없음", self.recovered())


if __name__ == "__main__":
    unittest.main()
