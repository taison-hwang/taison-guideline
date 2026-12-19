"""herdr_lib의 셸·jq 흉내 함수가 흉내 내는 도구(tail, [[ ]], jq)와 같은 값을 내는지."""

import sys
from pathlib import Path
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core/bin"))
import herdr_lib as h  # noqa: E402


class TailBytesTest(unittest.TestCase):
    def test_last_n_lines_keep_their_newlines(self):
        self.assertEqual(h.tail_bytes(b"a\nb\nc\n", 2), b"b\nc\n")

    def test_unterminated_last_piece_counts_as_a_line(self):
        self.assertEqual(h.tail_bytes(b"a\nb", 1), b"b")
        self.assertEqual(h.tail_bytes(b"a\n\nb", 2), b"\nb")

    def test_more_lines_than_the_data_has_gives_all_of_it(self):
        self.assertEqual(h.tail_bytes(b"a\nb", 5), b"a\nb")
        self.assertEqual(h.tail_bytes(b"\n", 3), b"\n")

    def test_zero_lines_or_no_data_gives_nothing(self):
        self.assertEqual(h.tail_bytes(b"a\nb\n", 0), b"")
        self.assertEqual(h.tail_bytes(b"", 3), b"")


class BashCmpTest(unittest.TestCase):
    def test_decimal_integers_compare_as_numbers(self):
        self.assertTrue(h.bash_cmp("3", "lt", "10"))
        self.assertFalse(h.bash_cmp("10", "le", "3"))
        self.assertTrue(h.bash_cmp(5, "gt", "-1"))
        self.assertTrue(h.bash_cmp("7", "ge", 7))
        self.assertTrue(h.bash_cmp(" 7\n", "eq", "+7"))
        self.assertTrue(h.bash_cmp("1", "ne", "2"))

    def test_what_is_not_a_plain_decimal_is_left_to_bash(self):
        self.assertTrue(h.bash_cmp("010", "eq", "8"))
        self.assertTrue(h.bash_cmp("0x10", "gt", "15"))


class JqDumpTest(unittest.TestCase):
    def test_numbers_print_as_read_and_del_is_escaped(self):
        self.assertEqual(h.jq_dump({"n": h.Num("10"), "f": [h.Num("1.5")], "s": "a\x7f"}),
                         '{\n  "n": 10,\n  "f": [\n    1.5\n  ],\n  "s": "a\\u007f"\n}')


if __name__ == "__main__":
    unittest.main()
