"""설치된 herdr-verify --cancel이 그 역할·작업의 검증만 끝내는지, 그 뒤 실행이 알릴 것만 알리는지 확인한다.

실행: python3 -B tests/test_verify_cancel.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import os
import signal
import subprocess
import threading
import time
import unittest

import installed_project as installed
from installed_project import git, read

setUpModule = installed.setUpModule


def alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False


class CancelTest(installed.VerifyCase):
    def setUp(self):
        super().setUp()
        self.earlier_work()
        self.settings(HERDR_VERIFY_CODE="1")
        self.addCleanup(self.stop_child)

    def stop_child(self):
        """시험이 실패해 남은, 검증 도구의 자식을 끝낸다"""
        child = self.agent / "cancel.child"
        if child.exists() and read(child).strip():
            command = subprocess.run(["ps", "-o", "args=", "-p", read(child).strip()], stdout=subprocess.PIPE, encoding="utf-8").stdout
            if command.strip() == "sleep 91.7":
                os.kill(int(read(child)), signal.SIGKILL)

    def child_started(self):
        """검증 도구가 30초 안에 띄운 자식의 PID"""
        child = self.agent / "cancel.child"
        return int(self.within(30, "검증 도구가 자식을 띄움", lambda: child.exists() and read(child).strip()))

    def lock(self, task):
        return self.verify_folder(task).with_name(self.verify_folder(task).name + ".lockd")

    def reported_and_started(self):
        """보고한 V-25의 검증이 도는 (herdr-verify, 검증 도구의 자식) PID"""
        self.assigned("V-25", {"c25.txt": "c25\n"})
        self.answer("CANCEL")
        self.reported("[완료] V-25 x")
        child = self.child_started()
        return int(read(self.lock("V-25") / "pid")), child

    def cancel(self, *args, **options):
        """--cancel의 끝 코드와, 표준 출력·오류를 합친 글"""
        code, out, err = self.verify("--cancel", *args, **options)
        return code, out + err

    def cancelled(self):
        """Orchestrator가 V-25의 검증을 취소하고 그 뒤 실행까지 끝난 상태"""
        started = self.reported_and_started()
        code, out = self.cancel("--role", "worker-13", "V-25", HERDR_ROLE="orchestrator")
        self.assertEqual(code, 0, out)
        self.assertEqual(out.count("취소했다"), 1, out)
        self.within_sent("t13", "[검증 취소] V-25")
        cleaned = lambda: not (any(map(alive, started)) or self.verify_folder("V-25").exists() or self.lock("V-25").exists())
        self.give(1, cleaned)
        self.by_then(cleaned(), "취소를 알리고 1초 안에 검증을 정리함")
        self.background_done()
        return started

    def assert_no_verdict(self, task):
        """판정 표에 줄이 없고 잠금도 남지 않았다"""
        self.assertEqual(self.verdicts(task), [])
        self.assertFalse(self.lock(task).exists())

    def test_cancel(self):
        """herdr-verify --cancel은 그 역할·작업의 검증을 TERM으로 끝내고 검증 세션·worktree·잠금을 정리하며 판정 표에 줄을 남기지 않음"""
        verify, child = self.cancelled()
        self.assertFalse(alive(verify))
        self.assertFalse(alive(child))
        self.assert_no_verdict("V-25")
        self.assertFalse(self.verify_folder("V-25").exists())
        self.assertNotIn(self.verify_folder("V-25").name, git(self.repo, "worktree", "list"))

    def test_told_once(self):
        """취소된 검증의 뒤 실행은 [완료]·판정 없음 대신 작성 세션에 취소를 한 번만 알림"""
        self.cancelled()
        self.assertEqual([text.split(" 커밋 ")[0] for text in self.sent("t13")], ["[검증 취소] V-25"])
        (progress,) = self.sent("t9")
        self.assertIn("검사·독립 검증 중(뒤에서)", progress)

    def test_nothing_to_cancel(self):
        """도는 검증이 없으면 --cancel은 끝 코드 1"""
        self.cancelled()
        code, out = self.cancel("--role", "worker-13", "V-25", HERDR_ROLE="orchestrator")
        self.assertEqual(code, 1, out)
        self.assertIn("취소할 검증이 없다", out)

    def test_merged_meanwhile(self):
        """뒤 실행은 그 작업의 [병합완료] 뒤면 [완료]를 다시 보내지 않음"""
        head = self.assigned("V-26", {"c26.txt": "c26\n"})
        self.close_gate("PASS")
        self.reported("[완료] V-26 x")
        self.within_started(0)
        with open(str(self.handoff / "reports.tsv"), "a", encoding="utf-8") as reports:
            reports.write("%d\tx\tworker-13\ts\t병합완료\tV-26\t%s\t\t[병합완료] V-26\n" % (time.time(), head))
        self.open_gate()
        self.within(30, "뒤 실행이 병합을 알아봄", lambda: any("병합완료" in read(out) for out in self.handoff.glob(".worker-13.bg-V-26-*.out")))
        self.background_done()
        self.assertEqual([row[7] for row in self.verdicts("V-26")], ["PASS"])
        self.assertEqual(self.sent("t9", "[완료] V-26"), [])

    def test_flags(self):
        """herdr-verify는 모드 플래그 둘(--cancel --bg, --status --bg)과 --cancel 없는 --role을 사용법 오류(2)로 거절"""
        self.assigned("V-26", {"c26.txt": "c26\n"})
        for reason, args in (("하나만 쓴다", ("--cancel", "--bg")), ("하나만 쓴다", ("--status", "--bg")), ("--cancel과 함께만", ("--role", "worker-13", "--status"))):
            code, out, err = self.verify(*args, "V-26")
            self.assertEqual((code, out), (2, ""), args)
            self.assertIn(reason, err)
        self.background_done()
        self.assertEqual(self.verifications(), 0)

    def test_waiting_verification(self):
        """--cancel은 같은 작업의 잠금을 기다리던 검증도 끄고 판정 줄을 남기지 않음"""
        self.assigned("V-27", {"c27.txt": "c27\n"})
        self.answer("CANCEL")
        first = self.start("bin/herdr-verify", "V-27", cwd=self.work)
        self.child_started()
        second = self.start("bin/herdr-verify", "V-27", cwd=self.work)
        self.give(1, lambda: "끝나기를 기다린다" in second.err)
        self.by_then("끝나기를 기다린다" in second.err, "둘째가 뜬 지 1초 안에 잠금을 기다림")
        for run in first, second:  # 끝난 자식을 거두지 않으면 --cancel에는 아직 살아 있는 것으로 보인다
            threading.Thread(target=run.process.wait, daemon=True).start()
        code, out = self.cancel("V-27")
        self.assertEqual(code, 0, out)
        self.assertEqual(out.count("취소했다"), 2, out)
        for run in first, second:
            self.assertIn(run.finish(), (143, -signal.SIGTERM), run.out + run.err)  # 셸의 $?로는 둘 다 143이다
        self.assert_no_verdict("V-27")

    def test_reused_pid(self):
        """--cancel은 잠금 PID가 herdr-verify가 아니면 끄지 않음"""
        self.assigned("V-27", {"c27.txt": "c27\n"})
        foreign = subprocess.Popen(["sleep", "97.9"])
        self.addCleanup(foreign.wait)
        self.addCleanup(foreign.kill)
        self.lock("V-27").mkdir(parents=True)
        (self.lock("V-27") / "pid").write_text("%d\n" % foreign.pid)
        code, out = self.cancel("V-27")
        self.assertEqual(code, 1, out)
        self.assertIn("herdr-verify가 아니다", out)
        self.assertIsNone(foreign.poll())

    def test_after_failed_check(self):
        """검사 FAIL 뒤 취소된 검증은 판정 없음 대신 취소를 한 번만 알림"""
        self.assigned("V-29", {"broken.txt": ""})
        self.answer("CANCEL")
        self.reported("[완료] V-29 x")
        self.within_sent("t13", "[검사 FAIL] V-29")
        self.child_started()
        code, out = self.cancel("V-29")
        self.assertEqual(code, 0, out)
        self.within_sent("t13", "[검증 취소] V-29")
        self.background_done()
        self.assertEqual([text.split(" 커밋 ")[0] for text in self.sent("t13")], ["[검사 FAIL] V-29", "[검증 취소] V-29"])


if __name__ == "__main__":
    unittest.main()
