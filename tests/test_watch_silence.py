"""시험에서 부른 설치본의 명령이 사용자에게 실제 알림(herdr notification, notify-send)을 보내지 않는지 확인한다.

실행: python3 -B tests/test_watch_silence.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 장부와 설정을 쓰므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule


class SilenceTest(installed.WatchedCase):
    def test_testing_mark(self):
        """시험 표지는 알림 설정이 1이어도 실제 전송을 차단"""
        moment = self.after("notify")
        self.assert_ran(moment, "알림: 보낼 경로 없음(기록만)\n")
        self.assertRegex(moment.files["notify.log"], "\t없음\t\\[demo\\] 격리 시험\t실제 알림 없음\n")
        self.assertEqual(moment.notified, "")

    def test_restart(self):
        """감시자 시험은 사용자 알림 명령을 실행하지 않음"""
        moment = self.after("holder_lost")
        self.assert_ran(moment)
        self.assertEqual(moment.notified, "")
        told = [line.split("\t") for line in moment.files["notify.log"].split("\n") if "Orchestrator 자동 재기동" in line]
        self.assertEqual([row[1] for row in told[:1]], ["없음"], told)

    def test_whole_story(self):
        """감시자 전체 시험에서 사용자 알림 명령 없음"""
        moment = self.after("stop")
        self.assert_ran(moment, "감시자: 껐다\n")
        self.assertNotRegex(moment.notified, "(?m)notification show|^notify-send ")


if __name__ == "__main__":
    unittest.main()
