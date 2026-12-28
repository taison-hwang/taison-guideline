"""검사 관문의 드문 가지: 대기열에서 빠지거나 거둔 줄, 그 끝 코드를 받은 herdr-check와 뒤에서 도는 herdr-report."""

import glob
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest


BIN = Path(__file__).resolve().parents[1] / "core/bin"
QUEUE = str(BIN / "herdr-queue")
HC_STUB = """#!/bin/sh
echo "$*" >>"$HC_LOG"
case "$1" in
  ls) case "$*" in *role=orchestrator*) echo '{"terminals":[{"address":"t9"}]}' ;; *) echo '{"terminals":[]}' ;; esac ;;
  get) echo '{}' ;;
esac
"""


def wait_until(cond, secs=20.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return bool(cond())


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class TmpCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.heavy = self.tmp / "heavy"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("HERDR_", "HC_", "GIT_"))}
        self.env.update(
            HOME=str(self.tmp / "home"), XDG_CACHE_HOME=str(self.tmp / "cache"), HERDR_HEAVY_DIR=str(self.heavy),
            HERDR_HEAVY_POLL="0.1", HERDR_SCOPE="0", HERDR_NOTIFY="0", HERDR_WATCH="0", HERDR_TESTING="1",
            HERDR_CLEAN_TMP=str(self.tmp / "cleantmp"), HERDR_PROJECT="p",
            GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        for d in ("home", "cache", "cleantmp"):
            (self.tmp / d).mkdir()
        self.started = []
        self.addCleanup(self.stop_started)

    def stop_started(self):
        for p in self.started:
            if p.poll() is None:
                p.terminate()
            p.communicate()

    def git(self, *args, cwd):
        return subprocess.run(["git", *args], cwd=str(cwd), env=self.env, check=True, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True).stdout.strip()

    def commit(self, repo, name):
        (repo / name).write_text(name + "\n")
        self.git("add", name, cwd=repo)
        self.git("commit", "-q", "-m", name, cwd=repo)
        return self.git("rev-parse", "HEAD", cwd=repo)

    def repo(self, name="repo"):
        repo = self.tmp / name
        repo.mkdir()
        self.git("init", "-q", "-b", "main", cwd=repo)
        return repo

    def tickets(self):
        out = []
        for path in glob.glob(str(self.heavy / "tickets" / "*.json")):
            try:
                out.append(json.loads(Path(path).read_text()))
            except (OSError, ValueError):
                pass
        return out

    def wait_ticket(self, role, state):
        hit = lambda: [t for t in self.tickets() if t["role"] == role and t["state"] == state]
        self.assertTrue(wait_until(lambda: bool(hit())), "%s 역할의 %s 줄이 생기지 않았다: %s" % (role, state, self.tickets()))
        return hit()[0]


class QueueCase(TmpCase):
    def setUp(self):
        super().setUp()
        self.env["HERDR_HEAVY_ENV_FILE"] = str(self.tmp / "no-harness.env")

    def q(self, *args):
        p = subprocess.run([QUEUE, *args], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def start(self, role, sha, *command, extra=(), cwd=None):
        p = subprocess.Popen([QUEUE, "run", "--role", role, "--sha", sha, *extra, "--", *command], env=self.env,
                             cwd=str(cwd) if cwd else None, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        self.started.append(p)
        return p

    def end(self, p):
        """(끝 코드, 표준 오류)"""
        err = p.communicate(timeout=20)[1]
        return p.returncode, err

    def hold(self, role="h", sha="1111111111111111"):
        """자리를 쥔 줄과 그 줄이 돌리는 명령의 프로세스 번호"""
        pidfile = self.tmp / ("%s.pid" % role)
        p = self.start(role, sha, "sh", "-c", 'echo $$ >"$0"; exec sleep 60', str(pidfile))
        self.wait_ticket(role, "run")
        self.assertTrue(wait_until(lambda: pidfile.exists() and pidfile.read_text().strip()))
        return p, int(pidfile.read_text())


class QueueDropTest(QueueCase):
    def test_drop은_대기_줄을_빼고_기다리던_쪽은_75로_끝난다(self):
        holder, _ = self.hold()
        waiter = self.start("w", "abcdef1234567890", "true")
        self.wait_ticket("w", "wait")
        self.assertEqual(self.q("drop", "w"), "뺌: p/w abcdef123456(대기 중)\n")
        rc, err = self.end(waiter)
        self.assertEqual(rc, 75)
        self.assertIn("[대기열] 대기열에서 이 줄을 뺐다(herdr-queue drop)\n", err)
        self.assertIsNone(holder.poll())

    def test_drop은_실행_중인_줄을_그대로_둔다(self):
        holder, child = self.hold()
        self.assertEqual(self.q("drop", "h"),
                         "그대로 둠: p/h 111111111111(실행 중 — drop 은 대기 줄만 뺀다. 실행 중도 빼려면 --running)\n"
                         "뺄 대기 줄이 없다: p/h\n")
        time.sleep(0.5)
        self.assertIsNone(holder.poll())
        self.assertTrue(alive(child))

    def test_drop_running은_실행_중인_줄의_명령까지_끄고_75로_끝낸다(self):
        holder, child = self.hold()
        self.assertEqual(self.q("drop", "h", "--running"), "뺌: p/h 111111111111(실행 중 — 끔)\n")
        rc, err = self.end(holder)
        self.assertEqual(rc, 75)
        self.assertIn("[대기열] 이 줄을 실행 중에 뺐다(herdr-queue drop --running, 실패 아님)\n", err)
        self.assertTrue(wait_until(lambda: not alive(child)))
        self.assertEqual(self.tickets(), [])

    def test_drop_sha는_그_SHA로_시작하는_줄만_뺀다(self):
        self.hold()
        keep = self.start("w", "aaaa000000000000", "true")
        gone = self.start("w", "bbbb000000000000", "true")
        wait_until(lambda: len([t for t in self.tickets() if t["role"] == "w"]) == 2)
        self.assertEqual(self.q("drop", "w", "--sha", "cccc"), "뺄 대기 줄이 없다: p/w cccc\n")
        self.assertEqual(self.q("drop", "w", "--sha", "bbbb"), "뺌: p/w bbbb00000000(대기 중)\n")
        self.assertEqual(self.end(gone)[0], 75)
        self.assertIsNone(keep.poll())

    def test_drop은_다른_프로젝트의_줄을_건드리지_않는다(self):
        self.hold()
        waiter = self.start("w", "abcdef1234567890", "true")
        self.wait_ticket("w", "wait")
        self.assertEqual(self.q("drop", "w", "--project", "other"), "뺄 대기 줄이 없다: other/w\n")
        self.assertIsNone(waiter.poll())


class QueueNormalTest(QueueCase):
    def test_normal은_대기_줄의_급함을_푼다(self):
        self.hold()
        self.start("w", "abcdef1234567890", "true")
        self.wait_ticket("w", "wait")
        self.assertEqual(self.q("urgent", "w"), "급함: p/w 대기 중인 검사 1건을 맨 앞으로 옮겼다\n")
        self.assertEqual(self.wait_ticket("w", "wait")["prio"], 0)
        self.assertEqual(self.q("normal", "w"), "보통: p/w 급함 표시를 풀었다\n")
        self.assertEqual(self.wait_ticket("w", "wait")["prio"], 5)

    def test_normal은_다음_검사에_걸어_둔_급함_예약을_지운다(self):
        self.assertEqual(self.q("urgent", "r"), "급함: p/r의 다음 검사 한 번을 맨 앞에 세운다(지금 대기 중인 검사 없음)\n")
        self.assertIn("다음 검사 급함 예약: p/r\n", self.q())
        self.assertEqual(self.q("normal", "r"), "보통: p/r 급함 표시를 풀었다\n")
        self.assertNotIn("급함 예약", self.q())


class QueueSupersedeTest(QueueCase):
    def setUp(self):
        super().setUp()
        self.work = self.repo()
        self.old = self.commit(self.work, "a")
        self.new = self.commit(self.work, "b")

    def test_뒤_커밋의_줄이_들어오면_그_커밋이_품는_실행_중인_줄을_76으로_끝낸다(self):
        pidfile = self.tmp / "old.pid"
        first = self.start("merged", self.old, "sh", "-c", 'echo $$ >"$0"; exec sleep 60', str(pidfile), extra=("--supersede",), cwd=self.work)
        self.wait_ticket("merged", "run")
        self.assertTrue(wait_until(lambda: pidfile.exists() and pidfile.read_text().strip()))
        second = self.start("merged", self.new, "true", extra=("--supersede",), cwd=self.work)
        rc, err = self.end(first)
        self.assertEqual(rc, 76)
        self.assertIn("[대기열] 뒤 커밋의 검사가 이 검사를 거뒀다(그 커밋이 이 커밋을 품는다)\n", err)
        self.assertTrue(wait_until(lambda: not alive(int(pidfile.read_text()))))
        rc, err = self.end(second)
        self.assertEqual(rc, 0)
        self.assertIn("[대기열] 거둠: p/merged %s(실행 중) — %s 가 품는다\n" % (self.old[:12], self.new[:12]), err)

    def test_뒤_커밋의_줄이_들어오면_그_커밋이_품는_대기_줄을_76으로_끝낸다(self):
        holder, _ = self.hold()
        first = self.start("merged", self.old, "true", extra=("--supersede",), cwd=self.work)
        self.wait_ticket("merged", "wait")
        second = self.start("merged", self.new, "true", extra=("--supersede",), cwd=self.work)
        rc, err = self.end(first)
        self.assertEqual(rc, 76)
        self.assertIn("[대기열] 뒤 커밋의 검사가 이 검사를 거뒀다\n", err)
        self.assertIsNone(holder.poll())
        holder.terminate()
        rc, err = self.end(second)
        self.assertEqual(rc, 0)
        self.assertIn("[대기열] 거둠: p/merged %s(대기 중) — %s 가 품는다\n" % (self.old[:12], self.new[:12]), err)

    def test_같은_커밋과_품지_않는_커밋과_다른_역할의_줄은_거두지_않는다(self):
        holder, _ = self.hold()
        same = self.start("merged", self.new, "true", cwd=self.work)
        other_role = self.start("worker-1", self.old, "true", cwd=self.work)
        wait_until(lambda: len(self.tickets()) == 3)
        again = self.start("merged", self.new, "true", extra=("--supersede",), cwd=self.work)
        wait_until(lambda: len(self.tickets()) == 4)
        older = self.start("merged", self.old, "true", extra=("--supersede",), cwd=self.work)
        wait_until(lambda: len(self.tickets()) == 5)
        time.sleep(0.5)
        for p in (same, other_role, again, older):
            self.assertIsNone(p.poll())
        holder.terminate()
        self.assertEqual([self.end(p)[0] for p in (same, other_role)], [0, 0])
        rc, err = self.end(again)
        self.assertEqual(rc, 0)
        self.assertIn("[대기열] 거두지 않음: p/merged %s(같은 커밋)\n" % self.new[:12], err)
        self.assertNotIn("p/worker-1 %s" % self.old[:12], err)
        self.assertNotIn("거둠:", err)
        rc, err = self.end(older)
        self.assertEqual(rc, 0)
        self.assertIn("[대기열] 거두지 않음: p/merged %s(이 커밋이 품지 않음)\n" % self.new[:12], err)


class ProjectCase(TmpCase):
    """core/bin을 .agents/bin에 둔 프로젝트. 무거운 검사는 $HOME/go 가 생길 때까지 기다린다"""
    HEAVY = 'while [ ! -e "$HOME/go" ]; do sleep 0.1; done'

    def setUp(self):
        super().setUp()
        self.proj = self.repo("p")
        shutil.copytree(str(BIN), str(self.proj / ".agents" / "bin"), ignore=shutil.ignore_patterns("__pycache__"))
        self.set_env_file("HERDR_CHECK_HEAVY_CMD='%s'\n" % self.HEAVY)
        (self.proj / ".gitignore").write_text(".agents/\n")
        self.git("add", ".gitignore", cwd=self.proj)
        self.sha = self.commit(self.proj, "a")
        self.bin = self.proj / ".agents" / "bin"
        self.handoff = self.tmp / "home" / ".claude" / "herdr" / "handoff" / "p"
        self.env["HERDR_ROLE"] = "worker-1"

    def set_env_file(self, text):
        (self.proj / ".agents" / "harness.env").write_text(text)

    def go(self):
        (self.tmp / "home" / "go").write_text("")

    def rows(self, name):
        path = self.handoff / name
        return [x.split("\t") for x in path.read_text().splitlines()[1:]] if path.exists() else []


class CheckGoneTest(ProjectCase):
    def check(self, cwd, role="worker-1"):
        p = subprocess.Popen([str(self.bin / "herdr-check")], cwd=str(cwd), env=dict(self.env, HERDR_ROLE=role),
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.started.append(p)
        return p

    def status(self, sha, role="worker-1"):
        return subprocess.run([str(self.bin / "herdr-check"), "--status-of", sha], cwd=str(self.proj),
                              env=dict(self.env, HERDR_ROLE=role), stdout=subprocess.PIPE, text=True).stdout

    def test_실행_중에_대기열에서_빠진_검사는_7로_끝나고_실패로_기록하지_않는다(self):
        p = self.check(self.proj)
        self.wait_ticket("worker-1", "run")
        subprocess.run([str(self.bin / "herdr-queue"), "drop", "worker-1", "--running"], env=self.env, check=True,
                       stdout=subprocess.DEVNULL)
        out, err = p.communicate(timeout=20)
        self.assertEqual(p.returncode, 7)
        self.assertIn("검사 DROPPED %s (대기열 끝 코드 75 — 실패 아님)\n" % self.sha[:12], err)
        self.assertEqual(out, "")
        self.assertEqual(self.status(self.sha), "NONE\n")
        row = self.rows("checks.tsv")[-1]
        self.assertEqual((row[2], row[4], row[5]), ("worker-1", self.sha, "DROPPED"))

    def test_병합_뒤_검사는_품는_앞_커밋의_검사를_거두고_거둔_쪽은_7로_끝난다(self):
        self.set_env_file("HERDR_CHECK_HEAVY_CMD='[ -e b ] || %s'\n" % self.HEAVY)
        new = self.commit(self.proj, "b")
        old_tree = self.tmp / "old"
        self.git("worktree", "add", "-q", "--detach", str(old_tree), self.sha, cwd=self.proj)
        first = self.check(old_tree, role="merged")
        self.wait_ticket("merged", "run")
        second = self.check(self.proj, role="merged")
        _, err = first.communicate(timeout=20)
        self.assertEqual(first.returncode, 7)
        self.assertIn("검사 SUPERSEDED %s (대기열 끝 코드 76 — 실패 아님)\n" % self.sha[:12], err)
        _, err = second.communicate(timeout=20)
        self.assertEqual(second.returncode, 0, err)
        self.assertEqual(self.status(self.sha, role="merged"), "NONE\n")
        self.assertEqual(self.status(new, role="merged"), "PASS %s\n" % new)
        self.assertEqual(sorted((r[4], r[5]) for r in self.rows("checks.tsv")), sorted([(self.sha, "SUPERSEDED"), (new, "PASS")]))


class CheckTimeoutTest(ProjectCase):
    def test_시간_초과_안내를_쓰지_못해도_실패_기록은_남는다(self):
        self.set_env_file("HERDR_CHECK_CMD='sleep 3'\nHERDR_CHECK_TIMEOUT=1\n")
        p = subprocess.Popen([str(self.bin / "herdr-check")], cwd=str(self.proj), env=self.env,
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.addCleanup(p.kill)
        p.stderr.readline()
        p.stderr.close()
        p.wait(timeout=20)
        status = subprocess.run([str(self.bin / "herdr-check"), "--status-of", self.sha], cwd=str(self.proj), env=self.env,
                                stdout=subprocess.PIPE, text=True).stdout
        self.assertEqual(status.split()[:2], ["FAIL", self.sha])
        self.assertEqual(self.rows("checks.tsv")[-1][5], "FAIL")


class ReportBackgroundTest(ProjectCase):
    """메인 체크아웃에서 워커가 보낸 [완료]: 커밋된 HEAD를 뒤에서 검사하고 결과대로 알린다"""

    def setUp(self):
        super().setUp()
        stub = self.tmp / "stub"
        stub.mkdir()
        (stub / "hc").write_text(HC_STUB)
        (stub / "hc").chmod(0o755)
        self.hc_log = self.tmp / "hc.log"
        self.env.update(PATH="%s:%s" % (stub, self.env["PATH"]), HC_LOG=str(self.hc_log), HC_TERMINAL_ID="t13")
        (self.proj / "uncommitted.txt").write_text("x\n")
        self.short = self.sha[:12]

    def report(self, message):
        p = subprocess.run([str(self.bin / "herdr-report"), "--bg", message], cwd=str(self.proj), env=self.env,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.addCleanup(self.wait_bg_end)

    def sent(self):
        return self.hc_log.read_text().splitlines() if self.hc_log.exists() else []

    def wait_sent(self, start):
        self.assertTrue(wait_until(lambda: any(x.startswith(start) for x in self.sent())),
                        "보내지 않았다: %s\n%s\n%s" % (start, "\n".join(self.sent()), self.bg_out()))
        return next(x for x in self.sent() if x.startswith(start))

    def bg_out(self):
        return "".join(Path(f).read_text() for f in glob.glob(str(self.handoff / ".worker-1.bg-*.out")))

    def marks(self):
        return glob.glob(str(self.handoff / ".worker-1.bg-*.run"))

    def wait_bg_end(self):
        self.go()
        wait_until(lambda: not self.marks() and not self.tickets())

    def test_검사가_통과하면_완료에_검사_표시를_붙여_보낸다(self):
        self.report("[완료] T-00 요약")
        self.wait_sent("send t9 [진행] T-00 커밋 %s 검사 중(뒤에서)" % self.short)
        self.go()
        self.wait_sent("send t9 [완료] T-00 요약 · 검사 PASS %s (worker-1 t13 " % self.sha)
        self.assertTrue(wait_until(lambda: not self.marks()))

    def test_디스크가_모자라_검사를_돌리지_못하면_완료_대신_검사_보류를_알린다(self):
        self.set_env_file("HERDR_CHECK_HEAVY_CMD=true\nHERDR_MIN_DISK_GB=999999999\n")
        self.report("[완료] T-01 요약")
        note = self.wait_sent("send t13 [검사 보류] T-01 커밋 %s — 디스크 여유가 모자라 검사를 돌리지 않았다(코드 문제 아님). 로그: " % self.short)
        self.assertTrue(note.endswith('herdr-report "[차단] T-01 디스크 여유 부족 …"로 올린다.'), note)
        self.wait_sent("send t9 [진행] T-01 커밋 %s 디스크 여유 부족으로 검사 보류 (worker-1 t13 " % self.short)
        self.assertTrue(wait_until(lambda: not self.marks()))
        self.assertFalse([x for x in self.sent() if x.startswith("send t9 [완료]")])

    def test_검사_줄이_대기열에서_빠지면_완료_대신_검사_빠짐을_작성_세션에만_알린다(self):
        self.report("[완료] T-02 요약")
        self.wait_ticket("worker-1", "run")
        subprocess.run([str(self.bin / "herdr-queue"), "drop", "worker-1", "--running"], env=self.env, check=True,
                       stdout=subprocess.DEVNULL)
        self.assertEqual(
            self.wait_sent("send t13 [검사 빠짐]"),
            "send t13 [검사 빠짐] T-02 커밋 %s — 검사 줄이 대기열에서 빠졌다(herdr-queue drop, 실패 아님). "
            "[완료]는 보내지 않았다. 다시 보내려면 herdr-report --bg." % self.short)
        self.assertTrue(wait_until(lambda: not self.marks()))
        self.assertEqual([x.split(" (worker-1")[0] for x in self.sent() if x.startswith("send t9 ")],
                         ["send t9 [진행] T-02 커밋 %s 검사 중(뒤에서) 예상 미상(지난 검사 기록 없음) · 대기열 0건" % self.short])

    def test_검사가_도는_사이_같은_작업의_병합완료를_보냈으면_완료를_다시_보내지_않는다(self):
        self.report("[완료] T-03 요약")
        self.wait_ticket("worker-1", "run")
        with open(str(self.handoff / "reports.tsv"), "a") as f:
            f.write("\t".join([str(int(time.time()) + 1), "t", "worker-1", "", "병합완료", "T-03", self.sha, "", "m"]) + "\n")
        self.go()
        want = "이 실행이 도는 사이 T-03 의 [병합완료]를 보냈다. [완료]를 다시 보내지 않는다(검사 PASS %s).\n" % self.sha
        self.assertTrue(wait_until(lambda: want in self.bg_out()), self.bg_out())
        self.assertTrue(wait_until(lambda: not self.marks()))
        self.assertFalse([x for x in self.sent() if x.startswith("send t9 [완료]")])


if __name__ == "__main__":
    unittest.main()
