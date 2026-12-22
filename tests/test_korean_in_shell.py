"""core의 명령·hook과 설치기에 macOS의 bash·awk가 한글을 잘못 다루는 꼴이 없는지 확인한다. 저장소의 원본을 읽는다.

실행: python3 -B tests/test_korean_in_shell.py
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
NAME_THEN_KOREAN = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*[가-힣]")
AWK_COMPARES_KOREAN = re.compile(r'awk .*(==|!=) *"[^"]*[가-힣]')


class KoreanInShellTest(unittest.TestCase):
    """셸 코드의 한글"""

    def setUp(self):
        self.files = [f for top in ("core/bin", "core/hooks") for f in sorted((ROOT / top).iterdir()) if f.is_file()] + [ROOT / "bin/harness"]
        for name in "core/bin/herdr-scope", "core/hooks/session-start.sh":
            self.assertIn(ROOT / name, self.files)

    def found(self, pattern):
        return ["%s:%d: %s" % (f.relative_to(ROOT), n, line) for f in self.files
                for n, line in enumerate(f.read_text(encoding="utf-8", errors="replace").split("\n"), 1) if pattern.search(line)]

    def test_variable_name(self):
        """$이름한글 꼴 없음"""
        # bash 3.2는 UTF-8 로캘에서 뒤에 붙은 한글까지 변수 이름으로 읽는다
        self.assertRegex('echo "$name이"', NAME_THEN_KOREAN)
        self.assertEqual(self.found(NAME_THEN_KOREAN), [])

    def test_awk_locale(self):
        """한글 비교 awk에 LC_ALL=C"""
        # macOS awk는 en_US.UTF-8에서 서로 다른 한글 문자열을 같다고 본다
        self.assertRegex("awk '$5 == \"병합\"'", AWK_COMPARES_KOREAN)
        self.assertEqual([line for line in self.found(AWK_COMPARES_KOREAN) if "LC_ALL=C awk" not in line], [])


if __name__ == "__main__":
    unittest.main()
