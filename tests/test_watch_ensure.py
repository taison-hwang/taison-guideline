"""설치된 herdr-watch --ensure가 감시 루프를 띄우고, 두고, 새 코드로 다시 띄우는 때를 확인한다.

실행: python3 -B tests/test_watch_ensure.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 장부와 설정을 쓰므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule


class EnsureTest(installed.WatchedCase):
    def test_off(self):
        """HERDR_WATCH=0이면 감시자를 띄우지 않음"""
        moment = self.after("off")
        self.assertEqual(moment.runs, [(0, "", "")])
        self.assertNotIn("watch/pid", moment.files)

    def test_released(self):
        """--ensure는 부른 쪽의 출력 파이프를 붙잡지 않고, pid 파일은 감시 루프를 가리킴"""
        moment = self.after_in_time("ensure", lambda story: story.released)
        self.assertTrue(self.told().released, "%d초 안에 출력의 끝이 오지 않았다" % installed.Watching.TIMES_OUT)
        self.assertEqual(moment.runs[0][0], 0, moment.runs)
        self.assertIn("--loop", moment.loop)
        self.assertIn("--loop", self.after("loop").loop, "띄운 감시 루프가 자리를 잡기 전에 끝났다")

    def test_same_code(self):
        """--ensure: 같은 코드로 돌면 그대로 둠"""
        started, moment = self.after("loop"), self.after("ensure again")
        (code, out, err), = moment.runs
        self.assertEqual((code, err), (0, ""), out)
        self.assertIn("이미 돈다", out)
        self.assertRegex(started.files["watch/pid"], r"\A[0-9]+\n\Z")
        self.assertEqual(moment.files["watch/pid"], started.files["watch/pid"])

    def test_new_code(self):
        """--ensure: sync로 코드가 바뀌었으면 감시자를 새로 띄움"""
        before, moment = self.after("ensure again"), self.after("ensure new code")
        self.assertEqual([(code, err) for code, _, err in moment.runs], [(0, "")], moment.runs)
        self.assertIn("--loop", before.loop)
        self.assertFalse(moment.old_loop, "앞 감시자가 아직 돈다")
        self.assertNotEqual(moment.files["watch/pid"], before.files["watch/pid"])
        self.assertIn("--loop", moment.loop)
        self.assertIn("코드가 바뀌어 감시자를 다시 띄운다", moment.files["watch.log"])


if __name__ == "__main__":
    unittest.main()
