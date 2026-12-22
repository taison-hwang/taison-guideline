"""bin/harness가 프로젝트 지침 장치(.agents/project)를 만들고, 옛 AGENTS.md의 '프로젝트 규칙' 절을 그리로 옮기고, 그 뒤로는 고치지 않는지 확인한다.

실행: python3 -B tests/test_project_guides.py
새 프로젝트의 모양은 installed_project가 고른 설치본을 읽기만 하고(HERDR_TEST_PROJECT, 없으면 새로 깐다),
나머지는 시험마다 자기 임시 폴더의 프로젝트를 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import os
import shutil
import unittest

import installed_project as installed
from installed_project import count, lines, read

setUpModule = installed.setUpModule

GUIDE = ".agents/project/instructions.md"
EMPTY_SLOT = "- 검사 명령: <"  # 지침 틀에만 있는, 프로젝트가 채울 칸
MARKERS = "<!-- harness:begin -->\n<!-- harness:end -->\n"


def mode(path):
    return path.stat().st_mode & 0o777


def has_empty_slot(path):
    return any(line.startswith(EMPTY_SLOT) for line in lines(path))


class NewProjectTest(unittest.TestCase):
    """프로젝트 지침 장치: 새 프로젝트"""

    def setUp(self):
        self.guide, self.agents = installed.project / GUIDE, installed.project / "AGENTS.md"

    def test_created(self):
        """init이 프로젝트 지침 파일을 만든다(이름 치환, 채울 항목)"""
        self.assertIn("프로젝트 지침 — demo", read(self.guide))
        self.assertTrue(has_empty_slot(self.guide))

    def test_mode(self):
        """새 지침 파일의 권한은 umask를 따른다(mktemp의 0600이 아니다)"""
        umask = os.umask(0)
        os.umask(umask)
        self.assertEqual(oct(mode(self.guide)), oct(0o666 & ~umask))

    def test_block_points_to_guides(self):
        """하네스 블록이 프로젝트 지침 폴더를 가리킨다"""
        self.assertRegex(read(self.agents), r"(?m)^- 프로젝트 지침: .*\.agents/project/instructions\.md")

    def test_no_slot_in_agents(self):
        """새 프로젝트의 AGENTS.md에는 프로젝트 규칙을 채우는 칸이 없다(한 곳에만 둔다)"""
        self.assertFalse(has_empty_slot(self.agents))


class FilledGuidesTest(installed.HarnessCase):
    """프로젝트 지침 장치: 이미 채운 프로젝트"""

    def setUp(self):
        super().setUp()
        self.project = self.installed()
        for name, text in (("instructions.md", "# 우리 지침\n- 고유 규칙 XYZ\n"), ("worker.md", "- 워커 전용\n"),
                           ("verifier.md", "- 검증 전용\n"), ("notes/x.md", "n\n")):
            self.write("demo/.agents/project/" + name, text)

    def guides(self):
        """그 폴더 아래 파일의 내용과 하위 폴더(None)"""
        folder = self.project / ".agents/project"
        return {str(path.relative_to(folder)): None if path.is_dir() else path.read_bytes() for path in folder.rglob("*")}

    def test_sync_leaves_guides_alone(self):
        """sync는 프로젝트 지침 폴더를 고치지 않는다(공통·역할별·그 밖의 파일)"""
        before = self.guides()
        self.assertEqual(sorted(before), ["instructions.md", "notes", "notes/x.md", "verifier.md", "worker.md"])
        for _ in range(2):
            self.harness("sync", self.project)
        self.assertEqual(self.guides(), before)

    def test_sync_leaves_agents_text_alone(self):
        """장치가 이미 있으면 AGENTS.md의 표시 밖 글을 옮기지 않는다"""
        agents = self.project / "AGENTS.md"
        agents.write_text(read(agents) + "- 고유 규칙 ABC\n", encoding="utf-8")
        before = read(agents)
        for _ in range(2):
            self.assertNotIn("옮김", self.harness("sync", self.project))
        self.assertEqual(read(agents), before)


class OldInstallTest(installed.HarnessCase):
    """프로젝트 지침 장치: 장치가 없고 AGENTS.md '프로젝트 규칙' 절에 지침을 적어 둔 옛 설치"""

    # 코드 블록 안의 '# '과 하위 제목은 그 절의 일부다
    RULES = "- 주업무: 결제 API\n- 검사 명령: make check\n\n```bash\n# 통합 테스트\nmake it\n```\n\n### 배포\n- 금요일 배포 금지\n"

    def setUp(self):
        super().setUp()
        self.project = self.installed("proj-old")
        shutil.rmtree(str(self.project / ".agents/project"))
        self.guide = self.project / GUIDE
        self.agents = self.write("proj-old/AGENTS.md", "# 에이전트 지침 — proj-old\n\n머리말 한 줄\n\n" + MARKERS
                                 + "\n## 프로젝트 규칙\n\n" + self.RULES + "\n## 연락처\n- 담당: 플랫폼팀\n")
        self.said = self.harness("sync", self.project)

    def test_moved(self):
        """옛 설치: sync가 '프로젝트 규칙' 절을 장치로 옮긴다(코드 블록·하위 제목 포함, 순서 유지)"""
        self.assertIn("\n" + self.RULES, read(self.guide))
        self.assertIn("프로젝트 지침 — proj-old", read(self.guide))

    def test_no_template_slots(self):
        """옛 설치: 옮긴 파일에 채울 항목 틀을 겹쳐 넣지 않는다"""
        self.assertNotIn("- 주업무: <", read(self.guide))
        self.assertEqual([line for line in lines(self.guide) if line.startswith("- 검사 명령:")], ["- 검사 명령: make check"])

    def test_rest_stays(self):
        """옛 설치: 다음 절과 머리말은 옮기지 않고 AGENTS.md에 그대로"""
        self.assertNotIn("플랫폼팀", read(self.guide))
        self.assertTrue(read(self.agents).startswith("# 에이전트 지침 — proj-old\n\n머리말 한 줄\n\n"))
        self.assertTrue(read(self.agents).endswith("\n## 연락처\n- 담당: 플랫폼팀\n"))

    def test_pointer_only(self):
        """옛 설치: AGENTS.md의 절에는 옮긴 곳을 가리키는 줄만 남는다"""
        section = read(self.agents).split("\n## 프로젝트 규칙\n", 1)[1].split("\n## 연락처\n", 1)[0]
        left = [line for line in section.split("\n") if line]
        self.assertEqual(len(left), 1, left)
        self.assertIn(GUIDE, left[0])
        for moved in ("결제 API", "금요일 배포 금지", "make it"):
            self.assertNotIn(moved, read(self.agents))

    def test_single_block(self):
        """옛 설치: 하네스 블록은 그대로 하나"""
        self.assertEqual(count("harness:begin", self.agents), 1)
        self.assertEqual(count("하네스 기본 규칙", self.agents), 1)

    def test_announced(self):
        """옛 설치: 옮긴 것을 알린다"""
        self.assertIn("옮김: AGENTS.md", self.said)

    def test_second_sync(self):
        """옛 설치: 다시 sync해도 더 옮기거나 고치지 않는다"""
        before = read(self.agents), read(self.guide)
        self.assertNotIn("옮김", self.harness("sync", self.project))
        self.assertEqual((read(self.agents), read(self.guide)), before)

    def test_deleted_guide(self):
        """옛 설치: 옮긴 뒤 장치 파일을 지우고 sync하면 가리키는 줄을 지침으로 옮기지 않고 틀을 다시 만든다"""
        before = read(self.agents)
        self.guide.unlink()
        self.assertNotIn("옮김", self.harness("sync", self.project))
        self.assertTrue(has_empty_slot(self.guide))
        self.assertNotIn("로 옮겼다", read(self.guide))
        self.assertEqual(read(self.agents), before)


class MoveOnInitTest(installed.HarnessCase):
    """프로젝트 지침 장치: 지침이 있던 프로젝트의 init"""

    def init(self, text, **options):
        """그 AGENTS.md가 있는 프로젝트에 깔고 (지침 파일, AGENTS.md, 알린 글)을 낸다"""
        agents = self.write("proj/AGENTS.md", text)
        said = self.harness("init", agents.parent, **options)
        return agents.parent / GUIDE, agents, said

    def test_section_before_block(self):
        """기존 프로젝트 init: 표시 블록 앞의 '프로젝트 규칙' 절도 옮기고 블록과 뒤 글은 그대로"""
        guide, agents, _ = self.init("# 지침\n\n## 프로젝트 규칙\n- 앞에 둔 규칙\n" + MARKERS + "꼬리 글\n")
        self.assertIn("- 앞에 둔 규칙", lines(guide))
        self.assertNotIn("앞에 둔 규칙", read(agents))
        self.assertIn("하네스 기본 규칙", read(agents))
        self.assertTrue(read(agents).endswith("<!-- harness:end -->\n꼬리 글\n"))
        self.assertNotIn("하네스 기본 규칙", read(guide))
        self.assertNotIn("harness:begin", read(guide))
        self.assertEqual(count("harness:begin", agents), 1)

    def test_no_section(self):
        """'프로젝트 규칙' 절이 없으면 틀만 만들고 기존 글은 그대로"""
        guide, agents, _ = self.init("# 기존 규칙\n- 우리 규칙")
        for _ in range(2):
            self.assertTrue(has_empty_slot(guide))
            self.assertTrue(read(agents).startswith("# 기존 규칙\n- 우리 규칙\n"))
            self.harness("sync", agents.parent)

    def test_blank_section(self):
        """빈 줄·공백뿐인 '프로젝트 규칙' 절은 옮기지 않는다(틀만 만든다)"""
        text = "# 지침\n\n## 프로젝트 규칙\n\n  \n\n## 다음\n- x\n"
        guide, agents, said = self.init(text)
        self.assertTrue(has_empty_slot(guide))
        self.assertNotIn("옮김", said)
        self.assertTrue(read(agents).startswith(text))

    def init_with_fences(self):
        return self.init("""\
# 지침

예시:
```md
## 프로젝트 규칙
- 예시 규칙
```

## 진짜
- 진짜 글

## 프로젝트 규칙
- 목록 안 코드:
  ```sh
# 주석 줄
  make it
  ```
- 이어짐 [설계](docs/design/index.md) [위](#x) [웹](https://e.x/a) [절대](/abs) `[코드](docs/x.md)`
- 네 칸 코드:
````md
```
# 안쪽 줄
````
- 제목 붙은 [링크](docs/t.md "제목") 자동 [웹2](<https://e.x/b>) ``[코드2](docs/y.md)``
##\t탭 제목
- 탭 뒤 글

## 끝
""")[:2]

    def test_headings_in_code(self):
        """코드 블록 안의 '프로젝트 규칙' 줄은 절로 보지 않고, 들여쓴 코드 블록 안의 '# '도 제목이 아니다"""
        guide, agents = self.init_with_fences()
        self.assertEqual(sum(line.startswith("- 이어짐 ") for line in lines(guide)), 1)
        self.assertIn("# 주석 줄", lines(guide))
        self.assertNotIn("예시 규칙", read(guide))
        self.assertNotIn("진짜 글", read(guide))
        self.assertIn("```md\n## 프로젝트 규칙\n- 예시 규칙\n```\n\n## 진짜\n- 진짜 글\n", read(agents))
        self.assertNotIn("이어짐", read(agents))

    def test_relative_links(self):
        """옮긴 본문의 저장소 안 상대 링크는 새 위치에 맞추고, 앵커·웹·절대 경로·코드 안 글은 그대로"""
        guide, _ = self.init_with_fences()
        self.assertIn("[설계](../../docs/design/index.md) [위](#x) [웹](https://e.x/a) [절대](/abs) `[코드](docs/x.md)`", read(guide))

    def test_fence_length(self):
        """펜스는 연 문자·길이로 닫고(네 칸 펜스 안의 세 칸은 닫지 않음), 탭으로 띄운 '##'도 절의 끝"""
        guide, agents = self.init_with_fences()
        self.assertIn("# 안쪽 줄", lines(guide))
        self.assertNotIn("탭 뒤 글", read(guide))
        self.assertIn("##\t탭 제목\n- 탭 뒤 글\n", read(agents))

    def test_titled_links(self):
        """제목 붙은 상대 링크도 맞추고, <…> 링크·두 칸 코드 조각은 그대로"""
        guide, _ = self.init_with_fences()
        self.assertIn('[링크](../../docs/t.md "제목") 자동 [웹2](<https://e.x/b>) ``[코드2](docs/y.md)``', read(guide))

    def init_with_edges(self):
        text = ("# 지침\n\n## 프로젝트 규칙\n- 시작\n```sh\n```~\n# 안쪽\n```\n"
                "- 링크 [s](<docs/spec notes.md>) [q](docs/q.md 'q')\n  ## 연락처\n- 들여쓴 제목 뒤\n")
        self.write("proj/AGENTS.md", "").chmod(0o640)
        return self.init(text, umask=0o077)[:2]

    def test_closing_fence(self):
        """닫는 펜스는 연 문자만(```~는 닫지 않음), 세 칸까지 들여쓴 '##'도 절의 끝"""
        guide, agents = self.init_with_edges()
        self.assertIn("# 안쪽", lines(guide))
        self.assertNotIn("들여쓴 제목 뒤", read(guide))
        self.assertIn("  ## 연락처\n- 들여쓴 제목 뒤\n", read(agents))

    def test_quoted_links(self):
        """<…> 꼴과 작은따옴표 제목 붙은 상대 링크도 새 위치에 맞춤"""
        guide, _ = self.init_with_edges()
        self.assertIn("[s](<../../docs/spec notes.md>) [q](../../docs/q.md 'q')", read(guide))

    def test_modes(self):
        """새 지침 파일은 umask를 따르고, 옮긴 뒤 AGENTS.md의 권한은 그대로"""
        guide, agents = self.init_with_edges()
        self.assertEqual((oct(mode(guide)), oct(mode(agents))), (oct(0o600), oct(0o640)))

    def test_linked_agents(self):
        """AGENTS.md가 심볼릭 링크면 링크는 두고 링크 대상의 절을 옮김"""
        real = self.write("real-agents.md", "# 지침\n\n## 프로젝트 규칙\n- 링크 쪽 규칙\n")
        project = self.tmp / "proj"
        project.mkdir()
        (project / "AGENTS.md").symlink_to(real)
        self.harness("init", project)
        self.assertEqual(os.readlink(str(project / "AGENTS.md")), str(real))
        self.assertTrue(read(real).startswith("# 지침\n\n## 프로젝트 규칙\n"))
        self.assertNotIn("링크 쪽 규칙", read(real))
        self.assertIn("- 링크 쪽 규칙", lines(project / GUIDE))

    def test_missing_template(self):
        """지침 틀을 못 읽으면 실패로 끝내고 빈 지침 파일을 남기지 않는다"""
        source, project = self.harness_copy(), self.tmp / "proj"
        (source / "templates/project/instructions.md").unlink()
        self.assert_refused("템플릿을 읽지 못했다", "init", project, source=source)
        self.assertEqual(list(project.glob(".agents/project/*")), [])

    def test_special_folder_name(self):
        """폴더 이름에 &·역슬래시가 있어도 지침 틀의 이름을 그대로 넣는다"""
        self.assertIn("프로젝트 지침 — R&D\\1", read(self.installed("R&D\\1") / GUIDE))


if __name__ == "__main__":
    unittest.main()
