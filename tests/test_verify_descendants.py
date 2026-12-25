"""설치된 herdr-verify가 끝나기 전에 검증이 띄운 프로세스를 모두 거두는지, timeout 명령이 없는 기계에서도 그런지 확인한다.

실행: python3 -B tests/test_verify_descendants.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다. 자손을 환경 표지로 찾는 시험은 /proc가 있는 기계(리눅스)에서만 돈다.
"""
from pathlib import Path
import shutil
import time
import unittest

import installed_project as installed
from installed_project import path_without

setUpModule = installed.setUpModule


@installed.needs_proc
class ReapTest(installed.TimedVerifyCase):
    """실행 제한 4초, 감시 주기 7.7초"""

    def setUp(self):
        super().setUp()
        self.limits(4, poll=7.7)

    def test_watchdog(self):
        """독립 검증: 정상·취소·즉시 실패 뒤 감시 루프의 sleep이 남지 않음"""
        self.judged_before("V-35", "SILENT", "PASS")
        for answer, task, stop_after, code in ("PASS", "V-35", None, 0), ("RUNLONG", "V-36", 2, 143), ("SILENT", "V-37", None, 6):
            with self.subTest(answer):
                self.change(answer)
                self.assertEqual(self.judged_and_left(task, stop_after), (code, []))

    def test_left_behind(self):
        """독립 검증: 검증자가 뒤에 띄워 둔 프로세스도 실행기가 끝나기 전에 끝냄(기존 결함), 판정은 그대로 PASS"""
        self.change("BGLEAK")
        self.assertEqual(self.judged_and_left("V-39"), (0, []))
        self.assertEqual(self.status("V-39"), "PASS")

    def test_queued_command(self):
        """독립 검증: 대기열 명령을 돌리던 검증을 취소하면 그 명령까지 끝난 뒤 실행기가 끝남(기존 결함)"""
        self.change("QLONG")
        self.assertEqual(self.judged_and_left("V-38", 2), (143, []))


@installed.needs_proc
class BareSystemTest(installed.TimedVerifyCase):
    """PATH가 가짜 도구와 /usr/bin·/bin뿐이고 timeout이 없다. 감시 주기 0.5초"""

    def setUp(self):
        super().setUp()
        self.limits(2, poll=0.5)
        links = self.tmp / "notimeout"
        links.mkdir()
        for place in "/usr/bin", "/bin":
            for command in Path(place).iterdir():
                if command.name != "timeout" and not (links / command.name).is_symlink():
                    (links / command.name).symlink_to(command)
        self.assertIsNone(shutil.which("timeout", path=str(links)))
        self.env["PATH"] = "%s:%s:%s" % (self.agent / "bin", self.tmp / "stub", links)

    def test_left_behind(self):
        """독립 검증: timeout이 없어도 판정(PASS)을 내고 검증자가 남긴 프로세스를 거둔 뒤 끝남"""
        self.change("BGLEAK")
        self.assertEqual(self.judged_and_left("V-42"), (0, []))
        self.assertEqual(self.status("V-42"), "PASS")

    def test_stubborn(self):
        """독립 검증: timeout 없이 TERM을 무시하는 검증도 묶음째 KILL해 ERROR, 남은 자손 없음"""
        self.judged_before("V-43", "PASS")
        self.limits(1)
        self.change("STUBBORN")
        self.assertEqual(self.judged_and_left("V-43"), (6, []))

    def test_unfinished_wait(self):
        """독립 검증: 대기 상한으로 끊긴 검증은 대기열 기록이 열린 채 끝나도 ERROR(대기 상한), --status NONE"""
        self.judged_before("V-44", "PASS")
        self.limits(12, wait=1)
        self.change("QKILL")
        holder = self.hold_queue(6)
        code, out, err = self.judge("V-44")
        self.assertEqual(holder.finish(), 0, holder.err)
        self.assertEqual(code, 6, out + err)
        self.assertIn("대기열 대기가 상한 HERDR_VERIFY_WAIT_MAX=1초를 넘었다", self.last_record("V-44"))
        self.assertEqual(self.status("V-44"), "NONE")


class NoTimeoutTest(installed.TimedVerifyCase):
    """지금 PATH에서 timeout만 가렸다. 대기열 설정은 기본값이다"""

    def setUp(self):
        super().setUp()
        for name in "HERDR_HEAVY_DIR", "HERDR_HEAVY_POLL", "HERDR_HEAVY_FORCE_SLOTS":
            del self.env[name]

    def masked(self, *commands):
        return path_without(self.tmp / "masked", *commands, path=self.env["PATH"])

    def test_codex(self):
        """timeout이 없어도 codex 검증을 띄워 PASS"""
        path = self.masked("timeout")
        self.assertTrue(shutil.which("git", path=path))
        self.change("PASS")
        code, out, err = self.judge("V-45", PATH=path)
        self.assertEqual(code, 0, out + err)
        self.assertNotIn("unbound variable", out + err)
        self.assertTrue(self.last_call().startswith("exec "), self.last_call())
        self.assertEqual(self.status("V-45"), "PASS")

    def test_claude(self):
        """timeout이 없어도 codex 대신 claude(fable·medium)로 검증해 PASS"""
        self.judged_before("V-47", "PASS")
        self.settings(HERDR_VERIFIER_FALLBACK_TOOL="claude")
        self.change("PASS")
        code, out, err = self.judge("V-47", PATH=self.masked("timeout", "codex"))
        self.assertEqual(code, 0, out + err)
        self.assertNotIn("unbound variable", out + err)
        self.assertRegex(self.last_call(), r"^-p .*--model fable --effort medium")
        self.assertEqual([[row[7], *row[9:12]] for row in self.verdicts("V-47")][1:], [["PASS", "claude", "fable", "medium"]])

    def test_ran_too_long(self):
        """timeout이 없어도 실행 상한을 넘기면 끊고 ERROR(실행 시간 제한), 남은 sleep 없음"""
        self.limits(3, poll=1)
        self.change("RUNLONG")
        path = self.masked("timeout")
        began = time.monotonic()
        code, out, err = self.judge("V-48", PATH=path)
        took = time.monotonic() - began
        left = self.sleeping("97.3")
        self.assertEqual(code, 6, out + err)
        self.assertLess(took, 30)
        self.assertEqual((len(self.sleeps("97.3")), left), (1, []))
        self.assertIn("실행 시간 제한 HERDR_VERIFY_TIMEOUT=3초를 넘었다", self.last_record("V-48"))


if __name__ == "__main__":
    unittest.main()
