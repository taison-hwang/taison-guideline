"""설치된 herdr-view가 보기 패널을 기준 패널 옆에 하나씩 열어 바둑판으로 놓는 것을 가짜 herdr 화면으로 확인한다.

실행: python3 -B tests/test_view_grid.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule


class FirstViewTest(installed.ViewedCase):
    def test_beside_anchor(self):
        """첫 보기 패널은 기준 오른쪽"""
        self.assertRegex(self.viewed(("first", "opened")).log, "(?m)^pane split w1:p1 --direction right --no-focus")

    def test_name_and_attach(self):
        """보기 패널 이름과 크기를 맞추는 접속"""
        look = self.viewed(("first", "opened"))
        self.assertRegex(look.log, "(?m)^pane rename w1:p9 hc:orchestrator$")
        self.assertEqual(look.state["run"]["w1:p9"], ["herdr-view:orchestrator/hc", "attach", "t7"])


class GridTest(installed.ViewedCase):
    def test_other_panes_stay(self):
        """다른 탭의 보기 패널과 기준 패널은 옮기지 않음"""
        look = self.viewed(("grid", 9))
        self.assertNotRegex(look.log, "(?m)^kill .* (w1:p1|w1:p2)$")
        self.assertEqual(look.rect("w1:p1")["width"], 216)

    def test_labels_and_focus(self):
        """옮긴 패널의 라벨과 포커스 유지"""
        look = self.viewed(("grid", 9))
        self.assertEqual(len([p for p in look.labelled("hc:w-") if p["tab_id"] == "w1:t1"]), 9)
        splits = [line for line in look.log.split("\n") if line.startswith("pane split")]
        self.assertTrue(splits)
        self.assertEqual([line for line in splits if "--no-focus" not in line], [])

    def test_same_role(self):
        """같은 역할의 보기 패널이 있으면 만들지 않고, 이미 바둑판이면 닫지 않음"""
        self.assertNotRegex(self.viewed(("same_role", "asked again")).log, "(?m)^(pane split|kill)")


def grid_test(count, rows):
    def test(self):
        self.assertEqual(self.viewed(("grid", count)).grid(), rows)
    test.__doc__ = "보기 패널 %d개는 바둑판(%s)" % (count, rows)
    return test


for number, wanted in enumerate(("1", "1 1", "2 1", "2 2", "2 2 1", "2 2 2", "3 3 1", "3 3 2", "3 3 3"), 1):
    setattr(GridTest, "test_%d_views" % number, grid_test(number, wanted))


if __name__ == "__main__":
    unittest.main()
