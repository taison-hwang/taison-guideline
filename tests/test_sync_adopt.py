"""bin/harness sync --adopt가 LLM의 답으로 초안만 만들고, --adopt-apply가 그 초안만 반영하며, 어긋난 답·링크·원문은 거부하는지 확인한다.

실행: python3 -B tests/test_sync_adopt.py
시험마다 자기 임시 폴더에 깐 프로젝트를 쓴다. LLM 자리에는 정해 둔 답을 내는 명령을 둔다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import shutil
import subprocess
import unittest

import installed_project as installed
from installed_project import ROOT, isolated_env, lines, path_without, read, tree

PROPOSAL = "docs/status/adopt-proposal"
CLAUDE = "@AGENTS.md\n\n- 하루 CRM은 고치지 않는다.\n- 빌드: make check\n"
MOVED = {
    ".agents/project/instructions.md": "# 프로젝트 지침\n\n## 프로젝트 규칙\n\n- 검사 명령: make check\n- 하루 CRM은 고치지 않는다.\n",
    "CLAUDE.md": "@AGENTS.md\n\n프로젝트 지침은 .agents/project/instructions.md에 있다.\n",
}


class SyncAdoptCase(installed.AdoptCase):
    """프로젝트 고유 지침을 LLM으로 정리(sync --adopt)"""

    def setUp(self):
        super().setUp()
        self.claude = self.write("proj/CLAUDE.md", "# 옛 지침\n\n- 하루 CRM은 고치지 않는다.\n- 빌드: make check\n")
        self.project = self.tmp / "proj"
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        self.harness("init", self.project)
        self.claude.write_text(CLAUDE, encoding="utf-8")
        self.agents, self.proposal = self.project / "AGENTS.md", self.project / PROPOSAL

    def sync(self, flag):
        return self.run_adopt(ROOT / "bin/harness", "sync", flag, self.project)

    def propose(self, files):
        self.answer(files)
        code, said = self.sync("--adopt")
        self.assertEqual(code, 0, said)
        self.assertTrue(self.proposal.is_dir(), said)

    def apply(self):
        code, said = self.sync("--adopt-apply")
        self.assertEqual(code, 0, said)

    def assert_refused(self, reason, flag="--adopt"):
        """그 까닭을 알리고 끝 코드 1로 끝나며 프로젝트의 어떤 파일도 바꾸지 않는다"""
        before = tree(self.project)
        code, said = self.sync(flag)
        self.assertEqual(code, 1, said)
        self.assertIn(reason, said)
        self.assertNotIn("Traceback", said)
        self.assertEqual(tree(self.project), before)

    def assert_no_proposal(self, reason):
        self.assert_refused(reason)
        self.assertFalse(self.proposal.exists())


class ProposalTest(SyncAdoptCase):
    """초안을 만들고 반영하기"""

    def setUp(self):
        super().setUp()
        self.before = tree(self.project)
        self.propose(MOVED)

    def change_source(self):
        self.claude.write_text(CLAUDE + "\n- 새 줄\n", encoding="utf-8")

    def test_only_proposal(self):
        """sync --adopt는 초안만 쓰고 원문은 그대로"""
        self.assertEqual(tree(self.project, skip=[PROPOSAL]), self.before)
        self.assertTrue((self.proposal / "README.md").is_file())
        self.assertEqual({name: read(self.proposal / "files" / name) for name in MOVED}, MOVED)

    def test_readme(self):
        """초안 README에 LLM 보고와 반영 방법"""
        readme = read(self.proposal / "README.md")
        self.assertIn("## 옮긴 것\n| 원문 | 옮긴 곳 |", readme)
        self.assertIn("--adopt-apply", readme)

    def test_prompt(self):
        """프롬프트에 원문·정책 표·하네스 블록 지키기·충돌은 사용자 몫"""
        prompt = read(self.prompt)
        self.assertIn("- 하루 CRM은 고치지 않는다.", lines(self.prompt))
        for part in ("## 옮길 곳", "harness:begin", "충돌은 사용자가 정한다"):
            self.assertIn(part, prompt)

    def test_earlier_proposal(self):
        """앞 초안이 남아 있으면 덮어쓰지 않음"""
        self.assert_refused("앞 초안이 남아 있다")

    def test_changed_source(self):
        """초안 뒤 원문이 바뀌면 반영하지 않음"""
        self.change_source()
        self.assert_refused("바뀐 파일이 있다", "--adopt-apply")

    def test_apply(self):
        """sync --adopt-apply가 초안을 반영하고 초안 폴더를 지움"""
        self.sync("--adopt")  # 앞에서 거부된 두 번이 초안을 망치지 않았는지도 본다
        self.change_source()
        self.sync("--adopt-apply")
        self.claude.write_text(CLAUDE, encoding="utf-8")
        self.apply()
        self.assertEqual({name: read(self.project / name) for name in MOVED}, MOVED)
        self.assertFalse(self.proposal.exists())
        self.assertEqual(tree(self.project, skip=MOVED), {k: v for k, v in self.before.items() if k not in MOVED})


class RefusedAnswerTest(SyncAdoptCase):
    """초안을 한 번 반영한 프로젝트에서 거부하는 답·링크·원문"""

    def setUp(self):
        super().setUp()
        self.propose(MOVED)
        self.apply()
        shutil.rmtree(str(self.proposal), ignore_errors=True)
        self.outside = self.tmp / "outside"
        self.outside.mkdir()

    def move_out(self, name):
        """프로젝트의 폴더를 밖으로 옮기고 그 자리에 링크를 둔다"""
        inside, outside = self.project / name, self.outside / name.split("/")[-1]
        inside.rename(outside)
        inside.symlink_to(outside)
        return outside

    def test_harness_command(self):
        """LLM이 쓸 수 없는 것을 바꾸려 하면 초안을 만들지 않음: {".agents/bin/herdr-session": "x"}"""
        self.answer({".agents/bin/herdr-session": "x"})
        self.assert_no_proposal("쓸 수 없는 경로를 바꾸려 했다: .agents/bin/herdr-session")

    def test_parent_folder(self):
        """LLM이 쓸 수 없는 것을 바꾸려 하면 초안을 만들지 않음: {"../evil.md": "x"}"""
        self.answer({"../evil.md": "x"})
        self.assert_no_proposal("쓸 수 없는 경로를 바꾸려 했다: ../evil.md")
        self.assertEqual(list(self.tmp.rglob("evil.md")), [])

    def test_dropped_import(self):
        r"""LLM이 쓸 수 없는 것을 바꾸려 하면 초안을 만들지 않음: {"CLAUDE.md": "no import\n"}"""
        self.answer({"CLAUDE.md": "no import\n"})
        self.assert_no_proposal("@AGENTS.md 줄을 지우려 했다")

    def test_existing_design(self):
        """LLM이 쓸 수 없는 것을 바꾸려 하면 초안을 만들지 않음: {"docs/design/index.md": "x"}"""
        self.answer({"docs/design/index.md": "x"})
        self.assert_no_proposal("있는 파일은 바꾸지 않는다: docs/design/index.md")

    def test_harness_block(self):
        """하네스 표시 블록을 바꾸는 초안은 거부"""
        changed = read(self.agents).replace("## 하네스 기본 규칙", "## 바꾼 규칙")
        self.assertNotEqual(changed, read(self.agents))
        self.answer({"AGENTS.md": changed})
        self.assert_no_proposal("표시 블록")

    def test_not_json(self):
        """LLM 답이 JSON이 아니면 초안 없이 실패"""
        self.reply.write_text("not json\n", encoding="utf-8")
        self.assert_no_proposal("JSON이 아니다")

    def test_linked_claude_file(self):
        """링크인 CLAUDE.md(→AGENTS.md)는 바꾸지 않아 AGENTS.md를 지키고, 프롬프트에 링크라고 알림"""
        self.claude.unlink()
        self.claude.symlink_to("AGENTS.md")
        self.answer({"CLAUDE.md": "@AGENTS.md\n\nmoved\n"})
        self.assert_no_proposal("링크를 거치는 경로는 바꾸지 않는다: CLAUDE.md")
        self.assertIn("원문: CLAUDE.md (링크라 바꾸지 않는다", read(self.prompt))

    def test_linked_guides(self):
        """링크를 거쳐 프로젝트 밖에 쓰는 초안은 거부"""
        outside = self.move_out(".agents/project")
        before = tree(outside)
        self.answer({".agents/project/worker.md": "x\n"})
        self.assert_no_proposal("링크를 거치는 경로는 바꾸지 않는다: .agents/project/worker.md")
        self.assertEqual(tree(outside), before)

    def test_linked_proposal_place(self):
        """초안 폴더 자리가 링크면 쓰지 않음"""
        outside = self.move_out("docs/status")
        before = tree(outside)
        self.answer({".agents/project/worker.md": "x\n"})
        self.assert_no_proposal("초안 폴더 자리에 링크가 있다")
        self.assertEqual(tree(outside), before)

    def test_broken_base(self):
        """깨진 base.tsv는 오류 메시지로 거부(traceback 없음)"""
        self.propose({".agents/project/worker.md": "x\n"})
        (self.proposal / "base.tsv").write_text("broken-line\n")
        self.assert_refused("base.tsv 형식이 틀렸다", "--adopt-apply")

    def test_not_utf8(self):
        """UTF-8이 아닌 원문은 오류 메시지로 멈춤(traceback 없음)"""
        self.answer({".agents/project/worker.md": "x\n"})
        (self.project / "GEMINI.md").write_bytes(b"\xff\xfe bad\n")
        self.assert_refused("UTF-8 글이 아니라 읽지 못했다")

    def test_no_llm(self):
        """LLM 명령이 없으면 알리고 실패"""
        before = tree(self.project)
        env = isolated_env(self.tmp / "home", PATH=path_without(self.tmp / "masked", "claude", "codex"))
        done = subprocess.run([str(ROOT / "bin/harness"), "sync", "--adopt", str(self.project)], env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("LLM 명령이 없다", done.stderr)
        self.assertEqual(tree(self.project), before)


if __name__ == "__main__":
    unittest.main()
