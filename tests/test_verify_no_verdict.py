"""설치된 herdr-verify가 판정 줄 없이 끝난 검증을 ERROR로만 남기고, 수용 기준과 앞 기록을 검증자에게 바르게 넘기는지 확인한다.

실행: python3 -B tests/test_verify_no_verdict.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
from pathlib import Path
import unittest

import installed_project as installed
from installed_project import read

setUpModule = installed.setUpModule


class NoVerdictTest(installed.DirectVerifyCase):
    """검증 도구가 판정 줄을 남기지 않는 작업 V-05"""

    def setUp(self):
        super().setUp()
        self.head = self.change("SILENT")

    def silent(self):
        """판정 없이 끝난 검증 한 번"""
        code, out, err = self.judge("V-05")
        self.assertEqual(code, 6, out + err)

    def test_error(self):
        """판정 줄이 없으면 ERROR로 기록하고 판정·횟수에 넣지 않음"""
        self.silent()
        self.assertIn("판정 줄을 남기지 않았다", read(Path(self.record("V-05", self.head))))
        self.assertEqual([row[7:9] for row in self.verdicts("V-05")], [["ERROR", self.record("V-05", self.head)]])
        self.assertEqual(self.status("V-05"), "NONE")

    def test_again(self):
        """ERROR 뒤에는 같은 패치를 다시 검증할 수 있음(앞 기록은 덮지 않음)"""
        self.silent()
        first = Path(self.record("V-05", self.head))
        first.write_text(read(first) + "앞 기록\n", encoding="utf-8")
        self.silent()
        self.assertEqual(len(list((self.handoff / "verify").glob("V-05-*.md"))), 2)
        self.assertTrue(read(first).endswith("앞 기록\n"))

    def test_too_many_errors(self):
        """ERROR가 HERDR_VERIFY_MAX_ERRORS번 쌓이면 띄우지 않음"""
        self.silent()
        self.silent()
        before = self.verifications()
        code, out, err = self.judge("V-05")
        self.assertEqual(code, 7, out + err)
        self.assertIn("검증 도구 오류 반복", out + err)
        self.assertEqual(self.verifications(), before)

    def test_focus(self):
        """--focus면 ERROR 상한 뒤에도 다시 검증"""
        self.silent()
        self.silent()
        self.assertEqual(self.judge("V-05")[0], 7)
        self.answer("PASS")
        code, out, err = self.judge("V-05", "--focus", "도구 설정을 고쳤다")
        self.assertEqual(code, 0, out + err)
        self.assertEqual([row[7] for row in self.verdicts("V-05")], ["ERROR", "ERROR", "PASS"])


class PromptTest(installed.DirectVerifyCase):
    def test_long_record(self):
        """긴 앞 기록을 넘겨도 프롬프트는 올바른 UTF-8이고 기록 경로를 알려 줌"""
        head = self.change("ISSUES")
        self.assertEqual(self.judge("V-07")[0], 1)
        Path(self.record("V-07", head)).write_text("판정: ISSUES\n" + "가" * 5000, encoding="utf-8")
        self.change("PASS")
        code, out, err = self.judge("V-07")
        self.assertEqual(code, 0, out + err)
        prompt = (self.agent / "prompt.last").read_bytes().decode("utf-8")  # 깨진 글자가 있으면 여기서 실패한다
        self.assertIn("앞 판정 기록(%s)" % self.record("V-07", head), prompt)
        self.assertIn("더 필요하면 그 파일을 직접 읽는다", prompt)
        self.assertIn("가가가", prompt)

    def test_no_assignment(self):
        """[배정] 원문이 없으면 실행하지 않음"""
        self.change("PASS")
        before = self.verifications()
        code, out, err = self.verify("V-77")
        self.assertEqual(code, 2, out + err)
        self.assertIn("--criteria", out + err)
        self.assertEqual(self.verifications(), before)


if __name__ == "__main__":
    unittest.main()
