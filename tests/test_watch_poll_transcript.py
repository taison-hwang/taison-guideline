"""설치된 herdr-watch --once가 사용자 입력 hook의 기록이 없어도 Commander의 대화 기록(Claude·Codex)에서 마지막 사용자 입력을 읽는지 확인한다.

실행: python3 -B tests/test_watch_poll_transcript.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 장부와 설정을 쓰므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import unittest

import installed_project as installed

setUpModule, tearDownModule = installed.setUpModule, installed.tearDownModule


class TranscriptTest(installed.PolledCase):
    def assert_more(self, step, more):
        """그 걸음까지, 대화 기록이 생기기 전보다 그만큼 더 보냈다"""
        self.assert_ran(self.after(step))
        self.assertEqual(len(self.sent(step)), len(self.sent("cleared")) + more)

    def test_claude_typed(self):
        """상태 조회: hook 기록이 없어도 Claude 대화 기록의 사용자 입력으로 간격을 다시 잼(보고·도구 결과는 빼고)"""
        self.assert_more("claude typed", 0)

    def test_claude_idle(self):
        """상태 조회: 기록의 마지막 사용자 입력이 무입력 시간보다 오래면 보냄"""
        self.assert_more("claude idle", 1)

    def test_codex_typed(self):
        """상태 조회: Codex 대화 기록도 같은 규칙(herdr-report 꼬리는 사용자 입력 아님)"""
        self.assert_more("codex typed", 1)


if __name__ == "__main__":
    unittest.main()
