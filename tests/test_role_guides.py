"""설치된 스킬 문서에 역할마다 지켜야 할 규칙이 남아 있는지 확인한다.

실행: python3 -B tests/test_role_guides.py
읽는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다).
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed
from installed_project import lines, read

setUpModule = installed.setUpModule
AUTOPILOT = "running-herdr-autopilot/"
WORKER, ORCHESTRATOR, COMMANDER = (AUTOPILOT + "references/%s.md" % name for name in ("worker", "orchestrator", "commander"))
FINISH, WAITING, EVENTS, MODELS = (AUTOPILOT + "references/orchestrator-%s.md" % name for name in ("finish", "waiting", "events", "models"))
TDD, CONTEXT = "implementing-with-tdd/SKILL.md", "managing-session-context/SKILL.md"


class RoleGuideTest(unittest.TestCase):
    """문서"""

    def assert_says(self, document, *phrases, headings=()):
        """문서에 그 글이 모두 있고, headings로 시작하는 줄도 있다"""
        path = installed.project / ".agents/skills" / document
        for phrase in phrases:
            self.assertIn(phrase, read(path))
        for heading in headings:
            self.assertTrue(any(line.startswith(heading) for line in lines(path)), heading)

    def test_worker_background_checks(self):
        """워커: 뒤 검사와 쌓기, 보고한 SHA까지만 병합"""
        self.assert_says(WORKER, "herdr-report --bg", "쌓은 작업이 있을 때 병합", "검사 중인 커밋은 amend")

    def test_worker_queue(self):
        """워커: 무거운 명령은 대기열 아래서"""
        self.assert_says(WORKER, "herdr-queue run --role")

    def test_regression_scope(self):
        """회귀는 의존 범위로: 워커·Orchestrator 검증 명령·구현 스킬"""
        self.assert_says(WORKER, "회귀 확인은 바꾼 코드와 그 코드에 의존하는 부분")
        self.assert_says(ORCHESTRATOR, "전체 테스트, 전체 e2e, 전체 게이트를 수용 기준이나 검증 명령에 넣지 않는다")
        self.assert_says(TDD, "회귀 확인은 크기와 상관없이")

    def test_grades(self):
        """등급: Orchestrator 3절·워커 경량 절·구현 스킬이 같은 기준"""
        self.assert_says(ORCHESTRATOR, "### 작업 등급")
        self.assert_says(WORKER, headings=["## 경량 작업"])
        self.assert_says(TDD, headings=["## 작업 크기에 맞춘다"])

    def test_worker_merge(self):
        """워커: 상태별 말머리, 병합은 herdr-verify --status·빨리 감기·[병합완료]"""
        self.assert_says(WORKER, "| Orchestrator의 질문에 답한다", "herdr-verify --status <작업 ID>`로 rebase 뒤 HEAD의 판정",
                         "merge --ff-only", "[병합완료] <작업 ID> <병합한 SHA>")
        self.assertNotIn("patch-id --stable", read(installed.project / ".agents/skills" / WORKER))

    def test_orchestrator_states(self):
        """Orchestrator: 말머리로만 상태 판단, 범위는 커밋으로, 완료 선언 정산"""
        self.assert_says(ORCHESTRATOR, "작업의 상태는 말머리로만 판단한다", "범위는 보고의 요약이 아니라 커밋으로")
        self.assert_says(FINISH, "정산: work-plan", headings=["# Orchestrator: 완료 선언"])

    def test_tdd_skill(self):
        """구현 스킬: 설계·작업 종류별·완료 근거"""
        self.assert_says(TDD, "## 코드를 쓰기 전에", "### 리팩터링", "### 버그 수정", "## 완료 근거", "두 가지 가상 편집")

    def test_orchestrator_queue(self):
        """Orchestrator: 대기열 순번으로 만료, 급함은 임계 경로만"""
        self.assert_says(WAITING, "herdr-queue urgent", "임계 경로에만 쓴다")
        self.assert_says(ORCHESTRATOR, "앞 검사들의 예상 시간까지 더해 만료를 정한다", "이것을 기다려 다음 병합을 미루지 않는다")

    def test_orchestrator_situational_files(self):
        """Orchestrator: 상황이 생길 때만 읽는 파일 넷을 본문의 표와 SKILL.md가 직접 가리킨다"""
        for path in (FINISH, WAITING, EVENTS, MODELS):
            name = path.rsplit("/", 1)[1]
            self.assert_says(path, "# Orchestrator: ")
            self.assert_says(ORCHESTRATOR, "| [%s](%s) |" % (name, name))
            self.assert_says(AUTOPILOT + "SKILL.md", "(references/%s)" % name)

    def test_commander(self):
        """Commander: 실행기 세션, 전하지 못한 보고, herdr-tell, esc esc 금지"""
        self.assert_says(COMMANDER, "herdr-tell", "pending-decisions.md", "esc esc")
        self.assert_says(CONTEXT, "esc esc")

    def test_orchestrator_watch(self):
        """Orchestrator: 감시자와 자동 복구, ERROR는 판정 아님"""
        self.assert_says(EVENTS, "`ERROR`(검증 도구가 판정 없이 끝남)는 판정이 아니다", headings=["## 감시자와 자동 복구"])


if __name__ == "__main__":
    unittest.main()
