"""설치된 herdr-check·herdr-verify가 HERDR_RUN_TMP=1일 때 임시 파일을 실행별 자리로 돌리고, 그 자리만 지우고, 자리 부족을 코드 실패와
가르는지 확인한다.

실행: python3 -B tests/test_run_tmp.py
부르는 설치본은 installed_project가 고른다(HERDR_TEST_PROJECT, 없으면 새로 깐다). 설정을 바꾸므로 그 사본을 쓴다.
꽉 찬 파일 시스템은 bwrap이 만드는 작은 tmpfs로 만든다. bwrap을 쓸 수 없는 기계에서는 그 시험들을 건너뛴다.
"""
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import unittest

import installed_project as installed
from installed_project import read, wait_until

setUpModule = installed.setUpModule
SMALL = 4 << 20  # 꽉 채울 tmpfs의 크기

# macOS의 mktemp는 인자가 없으면 TMPDIR보다 사용자 임시 폴더를 먼저 쓴다(man mktemp). 다른 OS는 빈 값
USER_TEMP = subprocess.check_output(["getconf", "DARWIN_USER_TEMP_DIR"], text=True).strip().rstrip("/") if sys.platform == "darwin" else ""

# 인자 없는 mktemp와 TMPDIR을 쓰라고 한 mktemp. TMPDIR 밖에 생긴 파일은 자리와 함께 지워지지 않아 바로 지운다
MAKE = 'plain=$(mktemp) told=$(mktemp --tmpdir)\n[ "${plain%/*}" = "$TMPDIR" ] || rm -f "$plain"\n'

# 자기 pid를 적고, TERM을 무시한 채 TMPDIR에 파일을 계속 만든다(지운 것은 다시 만든다)
WRITER = '''import itertools, os, signal, sys, time
signal.signal(signal.SIGTERM, signal.SIG_IGN)
open(sys.argv[1], "w").write(str(os.getpid()))
end = time.monotonic() + 100
for n in itertools.count():
    if time.monotonic() > end:
        break
    try:
        open(os.environ["TMPDIR"] + "/f%d" % (n % 500), "w").close()
    except OSError:
        pass
'''


def can_mount():
    probe = ["bwrap", "--dev-bind", "/", "/", "--size", str(SMALL), "--tmpfs", "/mnt", "true"]
    return bool(shutil.which("bwrap")) and subprocess.run(probe, stderr=subprocess.DEVNULL).returncode == 0


def places(tmp):
    """TMPDIR이 tmp일 때 MAKE의 두 파일이 생길 폴더. macOS에서는 하네스가 인자 없는 mktemp를 옮기지 못한다"""
    return USER_TEMP or tmp, tmp


def dead_pid():
    child = subprocess.Popen(["true"])
    child.wait()
    return child.pid


class SeatCase(installed.CheckCase):
    """검사 명령은 받은 TMPDIR·GOTMPDIR과 MAKE가 만든 두 경로를 단계 이름과 함께 seen에 적는다"""
    ROLE, CACHE = "worker-3", "cache"

    def setUp(self):
        super().setUp()
        self.seats = self.tmp / self.CACHE / "herdr/run-tmp/demo"
        self.seen_log, self.mine = self.tmp / "seen", self.tmp / "mine"
        self.mine.mkdir()
        (self.mine / "keep").touch()
        self.env.update(HERDR_HEAVY_DIR=str(self.tmp / "heavy"), HERDR_HEAVY_POLL="0.1", TMPDIR=str(self.mine), GOTMPDIR=str(self.mine))
        self.settings(HERDR_RUN_TMP="1", HERDR_CHECK_CMD=self.step("light"))
        self.commit(self.repo, {"a.sh": "a\n", "docs/a.md": "a\n"})
        self.work = self.worktree("work")

    def step(self, name, then="true"):
        script = self.write("step-%s.sh" % name, MAKE + 'printf "%%s\\n" "%s $TMPDIR $GOTMPDIR $plain $told" >>"%s"\n%s\n' % (name, self.seen_log, then))
        return '"bash %s"' % script

    def seen(self):
        """단계 이름 → (TMPDIR, GOTMPDIR, MAKE가 만든 두 경로)"""
        rows = [line.split(" ") for line in read(self.seen_log).splitlines()] if self.seen_log.exists() else []
        return {row[0]: tuple(row[1:]) for row in rows}

    def left(self):
        return sorted(path.name for path in self.seats.iterdir()) if self.seats.is_dir() else []

    def assert_seat(self, *steps):
        """그 단계들이 모두 한 실행의 자리를 받았고, 자리는 남지 않았다"""
        seen = self.seen()
        self.assertEqual(sorted(seen), sorted(steps))
        self.assertEqual(len({row[0] for row in seen.values()}), 1, seen)
        for tmp, go, plain, told in seen.values():
            self.assertEqual(tmp, go)
            self.assertEqual((os.path.dirname(plain), os.path.dirname(told)), places(tmp))
            self.assertRegex(tmp, r"\A%s/%s\.[0-9]+\.[^./]+\Z" % (re.escape(str(self.seats)), self.ROLE))
        self.assertEqual(self.left(), [])
        self.assertEqual(os.listdir(str(self.mine)), ["keep"])

    def leave(self, name, folder=None):
        """앞 실행이 남긴 자리. 안에 쓰기 권한이 없는 폴더도 있다"""
        seat = (folder or self.seats) / name
        (seat / "sub").mkdir(parents=True)
        (seat / "sub/file").touch()
        (seat / "sub").chmod(0o500)
        self.addCleanup(lambda: (seat / "sub").exists() and (seat / "sub").chmod(0o700))
        return seat


class CommandsTest(SeatCase):
    """검사 명령이 받는 자리"""

    def test_full(self):
        """전체 검사의 가벼운·무거운 단계. 무거운 단계만 있어도 같음"""
        self.settings(HERDR_CHECK_HEAVY_CMD=self.step("heavy"))
        for light, steps in ((self.step("light"), ["light", "heavy"]), ("", ["heavy"])):
            with self.subTest(steps=steps):
                self.commit(self.repo, {"n": "%d" % len(steps)})
                self.settings(HERDR_CHECK_CMD=light)
                code, _, err = self.check()
                self.assertEqual(code, 0, err)
                self.assert_seat(*steps)
                self.seen_log.unlink()

    def test_gates(self):
        """경량·영향·문서만·주석만 관문과 주석 판별 명령, 편집 뒤 빠른 검사"""
        self.settings(HERDR_CHECK_FILE_CMD=self.step("file"), HERDR_CHECK_AFFECTED_CMD=self.step("affected"), HERDR_CHECK_SKIP_PATHS='"docs/*"',
                      HERDR_CHECK_DOCS_LIGHT="1", HERDR_CHECK_COMMENT_ONLY_CMD=self.step("judge", "exit $(cat %s)" % self.write("judged", "1")))
        self.commit(self.work, {"docs/a.md": "b\n"})
        for args, judged, steps in ((["--light", "main"], 1, ["file"]), (["--files", self.write("demo/a.sh", "a\n")], 1, ["file"]),
                                    (["--affected", "main"], 1, ["file"]), (None, 1, ["judge", "affected"]), (["--affected", "main"], 0, ["judge", "light", "file"])):
            if args is None or judged == 0:
                self.commit(self.work, {"a.sh": "a%d\n" % judged})
            (self.tmp / "judged").write_text(str(judged))
            with self.subTest(steps=steps, args=args):
                code, _, err = self.check(*(args or ["--affected", "main"]), cwd=self.work)
                self.assertEqual(code, 0, err)
                self.assert_seat(*steps)
            self.seen_log.unlink()

    def test_queries(self):
        """조회와, 이미 통과해 돌릴 것이 없는 검사는 자리를 만들지 않음"""
        self.assertEqual(self.check()[0], 0)
        shutil.rmtree(str(self.seats.parent))
        self.check_state()
        self.check_state("--status-of", "HEAD")
        self.assertEqual(self.check()[0], 0)
        self.assertFalse(self.seats.parent.exists())

    def test_off(self):
        """비우면 받은 TMPDIR·GOTMPDIR을 그대로 넘기고 폴더를 만들지 않음"""
        self.settings(HERDR_RUN_TMP="", HERDR_CHECK_HEAVY_CMD=self.step("heavy"))
        self.assertEqual(self.check()[0], 0)
        seen = self.seen()
        self.assertEqual({row[:2] for row in seen.values()}, {(str(self.mine), str(self.mine))})
        self.assertEqual({(os.path.dirname(row[2]), os.path.dirname(row[3])) for row in seen.values()}, {places(str(self.mine))})
        self.assertFalse(self.seats.parent.exists())


class CleanupTest(SeatCase):
    """끝난 실행의 자리와 죽은 실행의 자리만 지움"""

    def test_failed(self):
        """실패하면 끝 코드 1로 기록하고 자리를 지움. 쓰기 권한이 없는 폴더도 지움"""
        self.settings(HERDR_CHECK_CMD=self.step("light", "mkdir $TMPDIR/d; touch $TMPDIR/d/f; chmod 500 $TMPDIR/d; exit 3"))
        self.assertEqual(self.check()[0], 1)
        self.assert_seat("light")
        self.assertEqual(self.check_state().split(" ")[0], "FAIL")

    def test_timed_out(self):
        """시간 초과"""
        self.settings(HERDR_CHECK_CMD=self.step("light", "sleep 60"), HERDR_CHECK_TIMEOUT="1")
        self.assertEqual(self.check()[0], 1)
        self.assert_seat("light")

    def test_links_inside(self):
        """자리 안의 링크를 따라가지 않음"""
        self.settings(HERDR_CHECK_CMD=self.step("light", "mkdir $TMPDIR/d; ln -s %s $TMPDIR/d/out; chmod 500 $TMPDIR/d" % self.mine))
        self.mine.chmod(0o750)
        self.assertEqual(self.check()[0], 0)
        self.assert_seat("light")
        self.assertEqual(self.mine.stat().st_mode & 0o777, 0o750)

    def running(self, then="sleep 60", heavy=False):
        """도중인 검사와 그 자리"""
        name = "heavy" if heavy else "light"
        step = self.step(name, then)
        self.settings(HERDR_CHECK_CMD="" if heavy else step, HERDR_CHECK_HEAVY_CMD=step if heavy else "")
        run = self.start("bin/herdr-check")
        wait_until("검사 명령이 돎", lambda: name in self.seen())
        return run, Path(self.seen()[name][0])

    def test_terminated(self):
        """TERM을 받으면 그 신호로 끝나고, 검사가 TERM을 무시하고 자리에 계속 파일을 만들어도 자리를 남기지 않음"""
        writer, pid = self.write("writer.py", WRITER), self.tmp / "writer.pid"
        for heavy in False, True:
            with self.subTest(heavy=heavy):
                run, _ = self.running("exec python3 %s %s" % (writer, pid), heavy)
                wait_until("파일을 만듦", lambda: self.left() and pid.exists() and read(pid))
                run.process.terminate()
                self.assertEqual(run.finish(), -signal.SIGTERM)
                left = self.left()
                os.kill(int(read(pid)), signal.SIGKILL)
                self.assertEqual(left, [])
                self.seen_log.unlink()
                pid.unlink()

    def test_killed(self):
        """KILL로 남은 자리는 다음 실행이 지우고, 도는 실행의 자리는 둠"""
        run, seat = self.running()
        self.settings(HERDR_CHECK_CMD="true")
        self.assertEqual(self.check(HERDR_ROLE="worker-4", cwd=self.work)[0], 0)
        self.assertEqual(self.left(), [seat.name])
        run.process.kill()
        run.finish()
        self.assertTrue(seat.is_dir())
        self.assertEqual(self.check(HERDR_ROLE="worker-5", cwd=self.work)[0], 0)
        self.assertEqual(self.left(), [])

    def bystanders(self):
        """지우면 안 되는 것들: 산 pid, 이름 꼴이 다른 것, 링크, 다른 프로젝트, HERDR_TMP_ON_DISK의 폴더"""
        dead = dead_pid()
        kept = [self.leave("worker-9.%d.abcdefgh" % os.getpid()), self.leave("notes"), self.leave("worker-9.x.abcdefgh"),
                self.leave("worker-9.0.abcdefgh"), self.leave("worker-9.%d.abc.d" % dead),
                self.leave("worker-9.%d.abcdefgh" % dead, self.seats.parent / "other"),
                self.leave("worker-9.%d.abcdefgh" % dead, self.seats.parents[1] / "tmp/go")]
        link = self.seats / ("worker-8.%d.abcdefgh" % dead)
        link.symlink_to(kept[1])
        return kept + [link], self.leave("worker.9.%d.abcdefgh" % dead)

    def test_next_run_keeps_others(self):
        """다음 실행은 이 프로젝트의 죽은 pid 자리만 지움"""
        kept, stale = self.bystanders()
        self.assertEqual(self.check()[0], 0)
        self.assertEqual([path for path in kept if not (path / "sub/file").exists()], [])
        self.assertFalse(stale.exists())

    def test_clean(self):
        """herdr-clean도 같다. --dry-run은 알리기만 함"""
        kept, stale = self.bystanders()
        builds = self.tmp / "builds"
        builds.mkdir()
        for args in ["--dry-run"], []:
            code, out, err = self.call("bin/herdr-clean", *args, HERDR_CLEAN_TMP=builds)
            self.assertEqual((code, err), (0, ""), out)
            self.assertEqual(re.findall(r"run-tmp/\S+", out), ["run-tmp/demo/" + stale.name])
            self.assertEqual(stale.exists(), bool(args))
        self.assertEqual([path for path in kept if not (path / "sub/file").exists()], [])


class NoRoomTest(SeatCase):
    """자리에 쓸 수 없는 것과 코드 실패를 가름"""

    def assert_held(self, code, err, *words):
        """끝 코드 5이고 기록이 없으며, 안내와 로그가 자리와 까닭을 댄다"""
        self.assertEqual(code, 5, err)
        for text in err, read(self.handoff / (".%s.check.log" % self.ROLE)):
            for word in (str(self.seats), "코드 문제") + words:
                self.assertIn(word, text)
        self.assertNotIn("Traceback", err)
        self.assertEqual(self.check_state(), "NONE")
        self.assertEqual(self.ledger("checks"), [])

    @unittest.skipIf(os.getuid() == 0, "root는 읽기 전용 폴더에도 쓴다")
    def test_read_only(self):
        """자리를 만들 수 없으면 검사를 돌리지 않음"""
        self.seats.mkdir(parents=True)
        self.seats.chmod(0o500)
        self.addCleanup(self.seats.chmod, 0o700)
        code, _, err = self.check()
        self.assert_held(code, err, "Permission denied")
        self.assertEqual(self.seen(), {})

    def test_unsafe_place(self):
        """자리를 모으는 폴더가 링크거나 캐시 경로가 상대면 쓰지 않고, 가리키는 곳을 건드리지 않음"""
        target = self.leave("worker-9.%d.abcdefgh" % dead_pid(), self.tmp / "elsewhere")
        self.seats.parent.mkdir(parents=True)
        self.seats.symlink_to(target.parent)
        code, _, err = self.check()
        self.assert_held(code, err)
        self.call("bin/herdr-clean", HERDR_CLEAN_TMP=self.mine)
        self.assertTrue((target / "sub/file").exists())
        self.assertEqual(self.check(XDG_CACHE_HOME="cache")[0], 5)
        self.assertEqual(self.seen(), {})

    def test_real_failure(self):
        """'Disk quota exceeded'를 찍거나 자기 자리를 지우고 실패한 검사는 FAIL"""
        for n, then in enumerate(("echo 'Disk quota exceeded: No space left on device'; exit 1", "rm -rf $TMPDIR; exit 1")):
            with self.subTest(then=then):
                self.commit(self.repo, {"n": str(n)})
                self.settings(HERDR_CHECK_CMD=self.step("light", then))
                self.assertEqual(self.check()[0], 1)
                self.assertEqual(self.check_state().split(" ")[0], "FAIL")

    def boxed(self, *args, full=False, cwd=None):
        """자리를 모으는 폴더가 4MiB tmpfs인 herdr-check. full이면 미리 채운다"""
        root = self.seats.parent
        root.mkdir(parents=True, exist_ok=True)
        check = self.project / ".agents/bin/herdr-check"
        fill = "head -c 9000000 /dev/zero >%s/full 2>/dev/null; " % root if full else ""
        run = self.spawn("bwrap", "--dev-bind", "/", "/", "--size", SMALL, "--tmpfs", root, "bash", "-c", fill + 'exec "$@"', "_", check, *args, cwd=cwd)
        return run.finish(), run.err

    @unittest.skipUnless(can_mount(), "bwrap으로 tmpfs를 만들 수 없다")
    def test_already_full(self):
        """쓸 자리가 없으면 하네스 캐시를 정리해 보고, 그래도 없으면 검사를 돌리지 않음"""
        unused = self.tmp / self.CACHE / "herdr/check/demo/worker-old"
        unused.mkdir(parents=True)
        code, err = self.boxed(full=True)
        self.assert_held(code, err, "No space left")
        self.assertEqual((self.seen(), unused.exists()), ({}, False))

    @unittest.skipUnless(can_mount(), "bwrap으로 tmpfs를 만들 수 없다")
    def test_filled_by_check(self):
        """검사가 자리를 다 채우고 실패하면 전체·영향 검사 모두 FAIL로 적지 않음"""
        filling = "head -c 9000000 /dev/zero >$TMPDIR/big || exit 1"
        self.settings(HERDR_CHECK_CMD=self.step("light", filling), HERDR_CHECK_AFFECTED_CMD=self.step("affected", filling))
        self.commit(self.work, {"b.sh": "b\n"})
        for args in [], ["--affected", "main"]:
            with self.subTest(args=args):
                code, err = self.boxed(*args, cwd=self.work)
                self.assert_held(code, err, "No space left")
        self.settings(HERDR_CHECK_FILE_CMD=self.step("file", filling))
        self.assertEqual(self.boxed("--files", self.write("demo/a.sh", "a\n"))[0], 5)

    @unittest.skipUnless(can_mount(), "bwrap으로 tmpfs를 만들 수 없다")
    def test_filled_before_heavy(self):
        """가벼운 단계가 자리를 다 채우고 통과해 무거운 단계를 돌릴 수 없으면 FAIL로 적지 않음"""
        self.settings(HERDR_CHECK_CMD=self.step("light", "head -c 9000000 /dev/zero >$TMPDIR/big; exit 0"), HERDR_CHECK_HEAVY_CMD=self.step("heavy"))
        code, err = self.boxed()
        self.assert_held(code, err, "No space left")

    @unittest.skipUnless(can_mount(), "bwrap으로 tmpfs를 만들 수 없다")
    def test_filled_but_passed(self):
        """자리를 다 채웠어도 통과한 검사는 PASS"""
        self.settings(HERDR_CHECK_CMD=self.step("light", "head -c 9000000 /dev/zero >$TMPDIR/big; exit 0"))
        self.assertEqual(self.boxed()[0], 0)
        self.assertEqual(self.check_state().split(" ")[0], "PASS")


class ReportTest(SeatCase):
    """검사를 거치는 보고"""

    @unittest.skipIf(os.getuid() == 0, "root는 읽기 전용 폴더에도 쓴다")
    def test_held(self):
        """자리에 쓸 수 없으면 일반·경량 모두 [완료]를 보내지 않고, 검사 실패가 아니라 임시 자리를 볼 것을 알림"""
        self.commit(self.work, {"b.sh": "b\n"})
        self.settings(HERDR_CHECK_FILE_CMD=self.step("file"))
        self.seats.mkdir(parents=True)
        self.seats.chmod(0o500)
        self.addCleanup(self.seats.chmod, 0o700)
        for grade in "", "등급: 경량\n":
            with self.subTest(grade=grade):
                self.turn("start", '<hc from="t1">[배정] T-1 — 요약\n%sworktree: %s' % (grade, self.work))
                code, out, err = self.report("[완료] T-1 요약", cwd=self.work)
                self.assertEqual(code, 1, out + err)
                self.assertIn(str(self.seats), err)
                self.assertIn("임시 자리(HERDR_RUN_TMP) 때문일 수도 있다", err)
                self.assertNotIn("실패해", err)
                self.assert_not_sent("[완료]")
        self.assertEqual(self.seen(), {})


class VerifyTest(installed.TimedVerifyCase):
    """헤드리스 검증 세션이 받는 자리. 검증 도구 앞에 환경을 적는 껍데기를 둔다"""

    def setUp(self):
        super().setUp()
        self.seats = self.tmp / self.CACHE / "herdr/run-tmp/demo"
        self.seen = self.tmp / "seen"
        tool = self.agent / "bin/codex"
        tool.rename(self.agent / "codex-real")
        tool.write_text('#!/usr/bin/env bash\n' + MAKE + 'printf "%%s\\n" "$TMPDIR" "${GOTMPDIR-}" "$plain" "$told" >"%s"\nexec "%s" "$@"\n'
                        % (self.seen, self.agent / "codex-real"), encoding="utf-8")
        tool.chmod(0o755)
        self.env["TMPDIR"] = str(self.tmp)
        self.settings(HERDR_RUN_TMP="1")

    def assert_seat(self):
        tmp, go, plain, told = read(self.seen).splitlines()
        self.assertEqual((os.path.dirname(tmp), go), (str(self.seats), tmp))
        self.assertEqual((os.path.dirname(plain), os.path.dirname(told)), places(tmp))
        self.assertRegex(os.path.basename(tmp), r"\A%s\.[0-9]+\.[^./]+\Z" % self.ROLE)
        self.assertEqual(os.listdir(str(self.seats)), [])
        return tmp

    def test_judged(self):
        """판정을 내면 자리를 지우고, 지시문이 그 자리를 알림"""
        for answer in "PASS", "ISSUES":
            with self.subTest(answer=answer):
                self.change(answer)
                self.assertEqual(self.judge("T-" + answer)[0], self.EXIT[answer])
                self.assertIn(self.assert_seat(), self.prompt())

    def test_ran_too_long(self):
        """시간 제한을 넘기면 끝 코드 6, 자리 없음"""
        self.limits(2, poll=1)
        self.change("RUNLONG")
        self.assertEqual(self.judge("T-1")[0], 6)
        self.assert_seat()

    def test_terminated(self):
        """취소하면 끝 코드 143, 자리 없음"""
        self.change("RUNLONG")
        run = self.judging("T-1")
        self.within(30, "검증 도구가 뜸", lambda: self.sleeps("97.3"))
        run.process.terminate()
        self.assertEqual(run.finish(), 143)
        self.assert_seat()

    @unittest.skipIf(os.getuid() == 0, "root는 읽기 전용 폴더에도 쓴다")
    def test_no_room(self):
        """자리에 쓸 수 없으면 검증을 띄우지 않고 보류(끝 코드 7). 횟수·오류에 세지 않고 검증 worktree도 남기지 않음"""
        self.change("PASS")
        self.seats.mkdir(parents=True)
        self.seats.chmod(0o500)
        self.addCleanup(self.seats.chmod, 0o700)
        code, out, _ = self.judge("T-1")
        self.assertEqual(code, 7)
        self.assertIn(str(self.seats), out)
        self.assertFalse(self.seen.exists() or self.verify_folder("T-1").exists())
        self.assertEqual(self.verdicts("T-1"), [])

    def test_off(self):
        """비우면 TMPDIR도 지시문도 그대로"""
        self.settings(HERDR_RUN_TMP="")
        self.change("PASS")
        self.assertEqual(self.judge("T-1")[0], 0)
        tmp, go, _, _ = read(self.seen).splitlines()
        self.assertEqual((tmp, go), (str(self.tmp), self.env.get("GOTMPDIR", "")))
        self.assertNotIn("임시 파일", self.prompt())
        self.assertFalse(self.seats.parent.exists())


class AgentTest(installed.AgentCase):
    """내장 Agent 검증은 환경 변수를 받을 수 없어 지시문으로 자리를 알림"""

    def test_told(self):
        """검증 worktree 안의 폴더를 TMPDIR로 쓰게 하고, 검증이 끝나면 worktree와 함께 없어짐"""
        self.settings(HERDR_RUN_TMP="1")
        self.change("PASS")
        rid, _ = self.requested("T-1")
        seat = self.verify_folder("T-1") / ".herdr-tmp"
        self.assertTrue(seat.is_dir())
        self.assertIn("export TMPDIR=%s GOTMPDIR=%s" % (seat, seat), self.request(rid)["prompt"])
        self.assertFalse((self.tmp / self.CACHE / "herdr/run-tmp").exists())
        self.agent_called(rid, "toolu_9")
        self.assertIsNone(self.agent_stopped(rid, "toolu_9", "판정: PASS"))
        self.assertFalse(seat.parent.exists())

    def test_off(self):
        """비우면 폴더도 안내도 없음"""
        self.change("PASS")
        rid, _ = self.requested("T-1")
        self.assertFalse((self.verify_folder("T-1") / ".herdr-tmp").exists())
        self.assertNotIn("TMPDIR", self.request(rid)["prompt"])


if __name__ == "__main__":
    unittest.main()
