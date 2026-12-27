"""설치된 herdr-watch --poll로 상태 주기 조회를 켜고 끝내는 것, 켜진 동안 /clear 뒤의 Commander에 다시 알리는 것을 확인한다.

실행: python3 -B tests/test_watch_poll_switch.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 장부와 설정을 쓰므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import subprocess
import unittest

import installed_project as installed

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule


class SwitchTest(installed.PolledCase):
    def test_off(self):
        """상태 조회: 처음엔 꺼짐"""
        self.assert_ran(self.after("off"), "상태 조회: 꺼짐\n")

    def test_on(self):
        """상태 조회: 켜기, 다시 켜면 설정만 바꿈(한 프로젝트에 하나)"""
        moment = self.after("on")
        self.assertEqual([(code, err) for code, _, err in moment.runs], [(0, "")] * 3)
        first, again, status = (out for _, out, _ in moment.runs)
        self.assertIn("켰다", first)
        self.assertIn("이미 켜져", again)
        self.assertIn("목표 A 전체", status)
        self.assertIn("watch/poll", moment.files)

    def test_bad_interval(self):
        """상태 조회: 잘못된 간격은 거부"""
        (code, out, err), = self.after("bad interval").runs
        self.assertEqual((code, out), (2, ""))
        self.assertIn("초 단위 숫자", err)

    def test_decision_waits(self):
        """상태 조회: 결정 대기·쉼은 완료가 아니어서 감시자가 끄지 않음"""
        moment = self.after("decision waits")
        self.assert_ran(moment)
        self.assertIn("watch/poll", moment.files)

    def test_no_reason(self):
        """상태 조회: 끝낼 때 근거가 없으면 거부"""
        moment = self.after("no reason")
        (code, out, err), = moment.runs
        self.assertEqual((code, out), (2, ""))
        self.assertIn("근거", err)
        self.assertIn("watch/poll", moment.files)

    def test_done(self):
        """상태 조회: --poll done이면 끝나고 근거를 남기며 더 보내지 않음"""
        before, sent, moment = self.sent("no reason"), self.sent("done"), self.after("done")
        self.assert_ran(moment, "상태 조회: 끝냈다(done)\n", "", "상태 조회: 꺼짐\n")
        self.assertNotIn("watch/poll", moment.files)
        self.assertEqual(sent, before)
        self.assertIn("\tdone\t목표 A 전체\t최종 [완료] 확인", moment.files["watch/poll.history"])


class ClearedCommanderTest(installed.PolledCase):
    def started(self):
        """/clear 뒤 hook이 낸 글(UTF-8 로캘, ISO8859-1 로캘)과 거기서 Commander가 읽는 글. 받아들이는 글이 옛 검사와 같게 jq로 읽는다"""
        runs = self.after("cleared").runs
        self.assertEqual([(code, err) for code, _, err in runs], [(0, "")] * 2)
        return [(out, subprocess.run(["jq", "-r", ".hookSpecificOutput.additionalContext"], input=out.encode("utf-8", "surrogateescape"),
                                     stdout=subprocess.PIPE, check=True).stdout.decode("utf-8", "surrogateescape")) for _, out, _ in runs]

    def test_told_again(self):
        """상태 조회: /clear 뒤 Commander에 켜져 있음과 끝내는 법을 다시 알림"""
        (_, told), _ = self.started()
        for text in "상태 주기 조회 켜짐", "목표 A 전체", "poll done":
            self.assertIn(text, told)

    def test_goal_in_line(self):
        """상태 조회: 목표는 알림 줄 가운데에 줄바꿈 없이 들어감"""
        (_, told), _ = self.started()
        self.assertIn("(목표: 목표 A 전체). 받으면", told)

    def test_locale(self):
        """UTF-8이 아닌 로캘(ISO8859-1)에서도 hook의 한글 출력이 같음"""
        utf8, iso = self.started()
        self.assertIn("상태 주기 조회 켜짐", utf8[1])
        self.assertEqual(iso, utf8)


if __name__ == "__main__":
    unittest.main()
