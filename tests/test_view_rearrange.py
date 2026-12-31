"""설치된 herdr-view가 다른 패널의 자리를 지키며 보기 패널을 다시 놓고, 지킬 수 없으면 옮기지 않는 것을 가짜 herdr 화면으로 확인한다.

실행: python3 -B tests/test_view_rearrange.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule


class RearrangeTest(installed.ViewedCase):
    def test_shell_outside(self):
        """보기 패널 밖의 라벨 없는 패널은 자리·크기까지 그대로"""
        before, look = self.after(("shell_outside", "before")), self.viewed(("shell_outside", "after"))
        self.assertEqual(look.outside(), before.outside())
        self.assertEqual(look.grid(), "2 2 1")

    def test_shell_between(self):
        """보기 패널 사이에 낀 라벨 없는 패널이 있으면 열기만 하고 옮기지 않아 그 패널의 자리·크기가 그대로"""
        before, look = self.after(("shell_between", "before")), self.viewed(("shell_between", "after"))
        self.assertEqual(len(look.labelled("hc:w-5")), 1)
        self.assertEqual(look.outside(), before.outside())
        self.assertNotRegex(look.log, "(?m)^kill")
        self.assertIn("다시 놓지 않는다", look.runs[0][2])

    def test_shells_interleaved(self):
        """겉으로 사각형을 이뤄도 나누기가 다른 패널과 섞여 있으면 옮기지 않음"""
        before, look = self.after(("shells_interleaved", "before")), self.viewed(("shells_interleaved", "after"))
        self.assertEqual(look.beside(), before.beside())

    def test_labelled_anchor(self):
        """기준 패널이 hc: 라벨이어도 옮기지 않음"""
        before, look = self.after(("labelled_anchor", "before")), self.viewed(("labelled_anchor", "others opened"))
        (anchor,) = [p["pane_id"] for p in before.labelled("hc:w-2")]
        self.assertNotRegex(look.log, "(?m)^kill .* %s$" % anchor)
        self.assertEqual(len(look.labelled("hc:w-8")), 1)

    def test_role_of_the_anchor(self):
        """기준 패널과 같은 역할이면 또 만들지 않음"""
        self.assertNotRegex(self.viewed(("labelled_anchor", "own role")).log, "(?m)^pane split")

    def test_restored(self):
        """닫고 다시 나눠 바둑판, 모든 역할이 원래 세션에 다시 붙음"""
        def kept(look):
            return [p for p in look.panes if p["pane_id"] == "w1:p1" or p["tab_id"] != "w1:t1"], look.rect("w1:p1")
        for place in "", " in another pane":
            before, look = self.after(("stacked", "before" + place)), self.viewed(("stacked", "after" + place))
            self.assertEqual(look.grid(), "2 2 1")
            self.assertEqual(kept(look), kept(before))
            self.assertEqual({p["label"]: look.state["run"][p["pane_id"]][1:] for p in look.labelled("hc:w-") if p["tab_id"] == "w1:t1"},
                             {"hc:w-%d" % n: ["attach", "t%d" % n] for n in range(1, 6)})


def closed_test(number):
    def test(self):
        self.assertEqual(self.viewed(("reopened", number)).grid(), "2 2")
    test.__doc__ = "2x2에서 %d번째를 닫고 새로 열면 다시 2x2" % number
    return test


for closed in range(1, 5):
    setattr(RearrangeTest, "test_%d_closed" % closed, closed_test(closed))


if __name__ == "__main__":
    unittest.main()
