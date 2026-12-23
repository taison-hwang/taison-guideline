"""설치된 worker-turn hook이 받은 [배정]·[병합]만 received.tsv에 적고 [배정] 원문을 남기는지 확인한다.

실행: python3 -B tests/test_received_orders.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다).
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import time
import unittest

import installed_project as installed
from installed_project import read

setUpModule = installed.setUpModule


class ReceivedOrdersTest(installed.CheckCase):
    """받은 지시와 판정 기록. 배정과 병합 지시를 하나씩 받고 지시가 아닌 글도 받은 워커다"""
    ROLE = "worker-7"
    FIRST = [["배정", "B-01", "일반", ""], ["병합", "B-01", "일반", ""]]

    def setUp(self):
        super().setUp()
        self.handoff.mkdir(parents=True)  # 다른 세션이 이미 쓰던 인계 폴더다
        self.began = int(time.time())
        self.given('<hc from="t1j">[배정] B-01 — 내용', "[병합] B-01, 판정 PASS", "그냥 질문")

    def given(self, *prompts):
        for prompt in prompts:
            self.assertIsNone(self.turn("start", prompt))

    def orders(self):
        """장부에 적힌 (말머리, 작업, 등급, 독립 검증)"""
        rows = self.ledger("received")[1:]
        self.assertEqual({(len(row), row[2]) for row in rows}, {(8, "worker-7")})
        return [row[4:] for row in rows]

    def test_header(self):
        """받은 지시 기록 머리글"""
        self.assertEqual(self.ledger("received")[0], ["epoch", "time", "role", "session_id", "tag", "task", "grade", "verify"])

    def test_assignment(self):
        """배정을 받은 시각 기록"""
        row = self.ledger("received")[1]
        self.assertEqual(row[2:], ["worker-7", "", "배정", "B-01", "일반", ""])
        self.assertTrue(self.began <= int(row[0]) <= time.time(), row)
        self.assertRegex(row[1], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d")

    def test_merge(self):
        """병합 지시도 기록(작업 ID 뒤 문장부호 제거)"""
        self.assertEqual(self.orders()[1], ["병합", "B-01", "일반", ""])

    def test_not_an_order(self):
        """말머리 없는 입력은 기록하지 않음"""
        self.assertEqual(self.orders(), self.FIRST)

    def test_verification(self):
        """[검증]은 더 기록하지 않음"""
        self.given("[검증] X-01 묶음")
        self.assertEqual(self.orders(), self.FIRST)

    def test_mentioned(self):
        """본문에서 [병합]·[배정]을 언급만 한 글과 작업 이름이 없는 지시는 기록하지 않음"""
        self.given('<hc from="t1j">[진행] 참고: [병합] 전이면 다시 본다', "[답변] 지난 [배정] 때 받은 기준대로 한다", "[병합] , 작업 이름 없음")
        self.assertEqual(self.orders(), self.FIRST)

    def test_required_verification(self):
        """[배정]의 독립 검증 요구를 기록(없음이면 기록 안 함)"""
        self.given("[배정] B-02 — 저장\n수용 기준: 다시 읽힌다\n독립 검증: 다시 읽기", "[배정] B-03 — 저장\n독립 검증: 없음")
        self.assertEqual(self.orders(), self.FIRST + [["배정", "B-02", "일반", "필요"], ["배정", "B-03", "일반", ""]])

    def test_text(self):
        """[배정] 원문을 검증 서브에이전트용으로 남김"""
        text = "[배정] B-02 — 저장\n수용 기준: 다시 읽힌다\n독립 검증: 다시 읽기"
        self.given(text)
        self.assertEqual(read(self.handoff / "assign/worker-7/B-02.txt"), text + "\n")

    def test_long_text(self):
        """긴 [배정] 원문(>20000바이트)도 끝 항목까지 전부 저장"""
        text = "[배정] B-04 — 긴 원문\n%s\n독립 검증: 끝 항목 ZZ-LAST" % ("가나다라마바사 " * 1800)
        self.assertGreater(len(text.encode()), 22000)
        self.given(text)
        self.assertEqual(read(self.handoff / "assign/worker-7/B-04.txt"), text + "\n")
        self.assertEqual(self.orders(), self.FIRST + [["배정", "B-04", "일반", "필요"]])


if __name__ == "__main__":
    unittest.main()
