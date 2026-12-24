"""설치된 herdr-clear가 쉬는 세션에만 /clear를 치고, 정리된 근거를 제 시간 안에 본 뒤에만 메시지를 보내는지 확인한다.

실행: python3 -B tests/test_clear_waits.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 끝 코드와 문구의 갈래는 test_clear.py가 원본으로 본다.
시험 하나가 smoke의 검사 하나로 세어지고 docstring 첫 줄이 그 검사의 이름이다.
"""
import json
import time
import unittest

import installed_project as installed
from installed_project import WAIT_SECONDS, fake_hc, lines

setUpModule = installed.setUpModule


def status(state, app="claude-code", born=5):
    """실제 hc get처럼 status는 객체다. app이 None이면 hc가 앱을 알려 주지 않는 세션이다"""
    return {"created_ms": born, "status": {"app": app, "state": state} if app else state}


WORKING, IDLE = status("working"), status("done")
IDLE_CODEX, IDLE_UNKNOWN = status("done", "codex"), status("done", None)
TRIES = 3  # 몇 초뿐인 경계를 다시 보는 횟수
NO_RECORD, NOT_RESTING = "정리됐는지 확인하지 못했다", "쉬고 있지 않아"


class ClearCase(installed.CheckCase):
    """herdr-clear로 Orchestrator의 세션 t61을 정리한다. 세션은 tests/fakes/hc-clearing이 흉내 낸다"""

    def setUp(self):
        super().setUp()
        self.stub = fake_hc(self.tmp / "stub", self.hc_log, "hc-clearing").parent
        (self.stub / "hook").write_text(str(self.project / ".agents/hooks/session-start.sh"))
        self.handoff.mkdir(parents=True)
        self.sessions = self.handoff / "sessions.tsv"
        self.marks = [self.handoff / name for name in (".orchestrator.clear-request", ".orchestrator.ctx")]
        self.fakes = []

    def session_started(self, tool, *sources):
        """그 도구의 세션이 t61에서 떠, 그 source들로 세션 장부에 줄을 남겼다"""
        for source in ("startup",) + sources:
            code, _, err = self.hook("session-start.sh", {"source": source, "session_id": "cl-0"}, HC_TERMINAL_ID="t61", HERDR_TOOL=tool,
                                     HERDR_ROLE="orchestrator")
            self.assertEqual((code, err), (0, ""))

    def clear(self, now, *args, idle=0, confirm=3, **fakes):
        """세션의 상태가 now일 때 정리한다. idle은 쉬기를, confirm은 정리 기록을 기다릴 초다. fakes는 hc-clearing 옆에 둘 파일(_는 -)이다"""
        for path in self.fakes:
            if path.exists():
                path.unlink()
        self.fakes = [self.stub / name.replace("_", "-") for name in fakes]
        for path, text in zip(self.fakes, fakes.values()):
            path.write_text(text)
        (self.stub / "status").write_text(json.dumps(now))
        self.hc_log.write_text("")
        self.marks[0].write_text("%d\n" % time.time())
        self.marks[1].write_text("9\n")
        self.began = time.time()
        done = self.call("bin/herdr-clear", *args, "orchestrator", HERDR_CLEAR_IDLE_WAIT=idle, HERDR_CLEAR_CONFIRM_WAIT=confirm)
        self.ended = time.time()
        return done

    def calls(self, verb):
        """hc가 받은 그 명령들"""
        return [line for line in lines(self.hc_log) if line.split(" ")[0] == verb]

    def typed(self):
        return bool(self.calls("keys"))

    def assert_ends_within(self, limit, clear):
        """정리되지 않은 채 끝나는 그 정리가 limit초 안에 끝난다. /clear를 친 뒤는 늘 그 안이다. 명령 전체는 한도가 10초 이상이면 한 번만
        재고, 그보다 짧으면 기계가 느린 순간일 수 있어 몇 번 다시 본다"""
        for _ in range(1 if limit >= 10 else TRIES):
            self.assert_not_cleared(clear(), NO_RECORD)
            self.assertLessEqual(self.ended - (self.stub / "keys-began").stat().st_mtime, limit)
            took = self.ended - self.began
            if took <= limit:
                return
        self.fail("herdr-clear 전체가 %d초 안에 끝나지 않았다: %.1f초" % (limit, took))

    def assert_cleared(self, done, message="재개"):
        code, out, err = done
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "정리함: orchestrator(t61), 보냄: %s\n" % message)
        self.assertEqual(self.calls("send"), ["send t61 " + message])
        self.assertEqual([mark.name for mark in self.marks if mark.exists()], [])

    def assert_clears(self, *args, message="재개", **options):
        """준 시간 안에 정리하고 메시지를 보낸다. 몇 초뿐인 확인 시간이 모자랐으면 기계가 느린 순간일 수 있어 세션 장부를 되돌려 몇 번 다시 본다"""
        ledger = self.sessions.read_bytes() if self.sessions.exists() else None
        for _ in range(TRIES):
            if ledger is not None:
                self.sessions.write_bytes(ledger)
            elif self.sessions.exists():
                self.sessions.unlink()
            self.done = self.clear(*args, **options)
            if self.done[0] != 3 or NO_RECORD not in self.done[2]:
                break
        self.assert_cleared(self.done, message)

    def assert_not_cleared(self, done, reason, marks=2):
        """까닭을 알리고 끝 코드 3으로 끝나며, 메시지를 보내지 않고 표시 파일을 앞에서부터 marks개 그대로 둔다"""
        code, out, err = done
        self.assertEqual((code, out), (3, ""), err)
        self.assertIn(reason, err)
        self.assertEqual(self.calls("send"), [])
        self.assertEqual([mark.exists() for mark in self.marks[:marks]], [True] * marks)


class ClaudeTest(ClearCase):
    """Claude Code 세션(hc get의 앱이 claude-code)은 정리 근거를 장부의 clear 줄로 본다. 앞서 한 번 정리된 세션이다"""

    def setUp(self):
        super().setUp()
        self.session_started("claude", "clear")

    def test_if_idle(self):
        """herdr-clear --if-idle은 일하는 세션을 정리하지 않음"""
        self.assert_not_cleared(self.clear(WORKING, "--if-idle"), NOT_RESTING)
        self.assertFalse(self.typed())

    def test_never_rests(self):
        """herdr-clear: 기다려도 쉬지 않는 세션에는 /clear를 치지 않고 끝 코드 3"""
        self.assert_not_cleared(self.clear(WORKING), NOT_RESTING)
        self.assertFalse(self.typed())

    def test_rests_later(self):
        """herdr-clear: 기다리는 동안 턴이 끝나면 /clear를 치고 --send 메시지를 보냄"""
        self.assert_clears(WORKING, "--send", "[배정] A-01", message="[배정] A-01", idle=30, after_wait=json.dumps(IDLE))
        called = [line.split(" ")[0] for line in lines(self.hc_log) if line]
        self.assertLess(called.index("wait"), called.index("keys"))

    def test_no_record(self):
        """herdr-clear: /clear를 쳤어도 정리된 기록이 없으면 끝 코드 3, 메시지를 보내지 않고 표시 파일을 둠"""
        self.assert_not_cleared(self.clear(IDLE, source="compact"), NO_RECORD)
        self.assertTrue(self.typed())

    def test_cleared(self):
        """herdr-clear는 /clear를 한 글자씩 치고 정리를 확인한 뒤 재개를 보내며 CLEAR 표시를 지움"""
        self.assert_clears(IDLE)
        self.assertEqual(self.calls("keys"), ["keys t61 / c l e a r enter"])

    def test_other_terminal(self):
        """herdr-clear: 같은 역할의 다른 터미널이 남긴 정리 기록은 이 터미널의 정리로 세지 않음(끝 코드 3, 메시지를 보내지 않고 CLEAR 표시를 둠)"""
        # 맥락 표시(.orchestrator.ctx)는 역할의 것이라 다른 터미널의 hook이 지운다
        self.assert_not_cleared(self.clear(IDLE, term="t60"), NO_RECORD, marks=1)
        self.assertEqual(self.calls("keys"), ["keys t61 / c l e a r enter"])

    def test_one_deadline(self):
        """herdr-clear: 친 뒤의 기다림은 모두 합쳐 HERDR_CLEAR_CONFIRM_WAIT 안에서 끝남(hc wait의 기본 180초를 따로 기다리지 않음)"""
        self.assert_ends_within(12, lambda: self.clear(IDLE, confirm=6, source="compact", slow_wait=""))
        for call in self.calls("wait"):
            self.assertRegex(call, r"^wait t61 --timeout [1-5]$")

    def test_late_record(self):
        """herdr-clear: 마감 뒤에 생긴 정리 기록은 성공으로 받지 않음(끝 코드 3, 메시지를 보내지 않음)"""
        self.assert_not_cleared(self.clear(IDLE, confirm=1, slow_keys="2"), NO_RECORD, marks=1)
        self.assertEqual(self.calls("keys"), ["keys t61 / c l e a r enter"])

    def test_short_deadline(self):
        """herdr-clear: 확인 시간이 짧아도 친 뒤 가라앉기를 기다리느라 다 쓰지 않고 정리 기록을 봄"""
        self.assert_clears(IDLE, confirm=2)

    def test_unknown_app(self):
        """herdr-clear: hc가 앱을 알려 주지 않으면 장부에서 이 터미널의 도구로 가림(Claude Code면 정리된 기록이 없을 때 끝 코드 3)"""
        self.assert_not_cleared(self.clear(IDLE_UNKNOWN, source="compact"), NO_RECORD)
        self.assertTrue(self.typed())


class CodexTest(ClearCase):
    """Codex는 /clear 뒤 첫 메시지를 받을 때에야 SessionStart hook을 부른다. 보내기 전에는 근거가 없어 화면의 거부 문구만 본다"""
    REFUSED = "'/clear' is disabled while a task is in progress."

    def setUp(self):
        super().setUp()
        self.session_started("codex")

    def test_cleared(self):
        """herdr-clear: Codex 세션은 거부 문구가 없으면 메시지를 보내고, 확인하지 못했다고 알림"""
        self.assert_clears(IDLE_CODEX, no_hook="")
        self.assertIn(NO_RECORD, self.done[2])

    def test_unreadable_screen(self):
        """herdr-clear: 화면 읽기(hc read)가 실패하면 거부 문구가 없다고 보지 않음(끝 코드 3, 메시지를 보내지 않음)"""
        self.assert_not_cleared(self.clear(IDLE_CODEX, confirm=2, no_hook="", read_fails=""), NO_RECORD)

    def test_refused(self):
        """herdr-clear: /clear가 거부되면(is disabled) 끝 코드 3"""
        # 거부 문구를 읽을 시간을 넉넉히 준다. 문구를 보면 마감을 기다리지 않고 끝난다
        self.assert_not_cleared(self.clear(IDLE_CODEX, confirm=WAIT_SECONDS, no_hook="", screen=self.REFUSED + "\n"), "/clear를 거부했다")
        self.assertTrue(self.typed())

    def test_slow_screen(self):
        """herdr-clear: 화면을 마감 안에 읽지 못하면 거부 문구가 없다고 보지 않음(끝 코드 3, 메시지를 보내지 않고 hc read를 마감 너머로 기다리지 않음)"""
        self.assert_ends_within(5, lambda: self.clear(IDLE_CODEX, no_hook="", slow_read=""))


class LedgerTest(ClearCase):
    """세션 장부에 이 터미널의 줄이 없는 세션"""

    def ledger_row(self, at, source, *terminal):
        with open(str(self.sessions), "a", encoding="utf-8") as ledger:
            ledger.write("\t".join(["%d" % at, "t", "orchestrator", "claude", "m", "old", source, "", *terminal]) + "\n")

    def test_no_ledger(self):
        """herdr-clear: hc가 앱을 알려 주지 않고 세션 장부에 기록도 없는 세션은 거부 문구가 없으면 정리한 것으로 봄"""
        self.assertFalse(self.sessions.exists())
        self.assert_clears(IDLE_UNKNOWN, no_hook="")

    def test_older_rows(self):
        """herdr-clear: 장부에 이 터미널이 뜨기 전의 줄만 있으면 기록이 없는 세션으로 봄"""
        self.ledger_row(1, "clear")  # 같은 역할의 앞 세션(Claude Code)이 남긴 줄. 터미널 칸을 쓰기 전 판의 것과 쓰는 판의 것
        self.ledger_row(1, "clear", "t61")
        self.assert_clears(status("done", None, int(time.time()) * 1000), no_hook="")

    def test_old_session_not_cleared(self):
        """herdr-clear: 터미널 칸을 쓰기 전에 뜬 Claude Code 세션도 /clear가 적용되지 않으면 끝 코드 3(Claude Code인지는 장부가 아니라 hc가 아는 앱으로 가림)"""
        self.ledger_row(time.time(), "startup")
        self.assert_not_cleared(self.clear(IDLE, no_hook=""), NO_RECORD)
        self.assertTrue(self.typed())

    def test_old_session_cleared(self):
        """herdr-clear: 그런 세션의 /clear가 적용되면 지금 hook이 남긴 이 터미널의 줄로 확인하고 보냄"""
        self.ledger_row(time.time(), "startup")
        self.assert_clears(IDLE)
        self.assertEqual(self.done[2], "")


if __name__ == "__main__":
    unittest.main()
