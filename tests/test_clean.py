"""herdr-clean이 지우는 것과 두는 것, 출력 줄과 끝 코드."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest


BIN = Path(__file__).resolve().parents[1] / "core/bin"
DAY = 86400
HOOK_STUB = """#!/usr/bin/env python3
import os, sys
with open(os.environ["STUB_LOG"], "a") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
sys.stderr.write(os.environ.get("STUB_SAYS", ""))
sys.stdout.write(os.environ.get("STUB_VERDICT", ""))
sys.exit(int(os.environ.get("STUB_RC", "0")))
"""


def age(path, days):
    then = time.time() - days * DAY
    os.utime(path, (then, then))


class CleanTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        agents = self.root / "proj/.agents"
        (agents / "bin").mkdir(parents=True)
        (agents / "hooks").mkdir()
        shutil.copy2(BIN / "herdr-clean", agents / "bin/herdr-clean")
        shutil.copy2(BIN / "herdr_lib.py", agents / "bin/herdr_lib.py")
        (agents / "hooks/verify-agent.py").write_text(HOOK_STUB)
        subprocess.run(["git", "init", "-q", str(self.root / "proj")], check=True)
        self.clean = str(agents / "bin/herdr-clean")
        self.cache = self.root / "cache/herdr"
        self.handoff = self.root / "home/.claude/herdr/handoff/demo"
        self.tmp = self.root / "tmp"
        self.hook_log = self.root / "hook.log"
        for d in (self.cache, self.handoff, self.tmp):
            d.mkdir(parents=True)
        self.env = dict(os.environ, HOME=str(self.root / "home"), XDG_CACHE_HOME=str(self.root / "cache"),
                        HERDR_PROJECT="demo", HERDR_CLEAN_TMP=str(self.tmp), STUB_LOG=str(self.hook_log))

    def run_clean(self, *args, **env):
        return subprocess.run([self.clean, *args], env=dict(self.env, **env), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8")

    def worktree(self, rel, megabytes=0):
        wt = self.cache / rel
        wt.mkdir(parents=True)
        if megabytes:
            (wt / "big.bin").write_bytes(b"x" * (megabytes * 1048576))
        return wt

    def agent_worktree(self, rel, request):
        wt = self.worktree(rel)
        (wt / ".herdr-owner").write_text("agent:%s\n" % request)
        (self.handoff / "agent-verify").mkdir(exist_ok=True)
        (self.handoff / "agent-verify" / (request + ".json")).write_text("{}")
        return wt

    def locks(self):
        return sorted(str(p.relative_to(self.cache)) for p in self.cache.rglob("*.lockd*"))

    def test_idle_worktrees_of_this_project_are_removed_and_counted(self):
        check, verify = self.worktree("check/demo/worker-1", megabytes=2), self.worktree("verify/demo/worker-1-T-1")
        other = self.worktree("check/other/worker-1")
        done = self.run_clean()
        self.assertEqual((done.returncode, done.stdout), (0, "지움: check/demo/worker-1 (2MB)\n"
                                                             "지움: verify/demo/worker-1-T-1 (0MB)\n"
                                                             "정리함: 2개, 약 2MB\n"))
        self.assertFalse(check.exists() or verify.exists())
        self.assertTrue(other.is_dir())
        self.assertEqual(self.locks(), [])

    def test_idle_review_worktree_is_removed(self):
        review = self.worktree("review/demo/worker-1-T-1")
        self.assertIn("지움: review/demo/worker-1-T-1", self.run_clean().stdout)
        self.assertFalse(review.exists())

    def test_dry_run_lists_the_same_but_removes_nothing(self):
        check = self.worktree("check/demo/worker-1", megabytes=2)
        old_log = self.handoff / ".worker-1.check.log"
        old_log.write_text("x")
        age(old_log, 20)
        done = self.run_clean("--dry-run")
        self.assertEqual((done.returncode, done.stdout), (0, "지움: check/demo/worker-1 (2MB)\n"
                                                             "지울 것: 2개, 약 2MB (--dry-run)\n"))
        self.assertTrue(check.is_dir() and old_log.is_file())
        self.assertEqual(self.locks(), [])

    def test_worktree_locked_by_a_live_process_is_left(self):
        busy = self.worktree("check/demo/worker-busy")
        lock = self.cache / "check/demo/worker-busy.lockd"
        lock.mkdir()
        (lock / "pid").write_text("%d\n" % os.getpid())
        done = self.run_clean()
        self.assertEqual((done.returncode, done.stdout), (0, "쓰는 중이라 둔다: check/demo/worker-busy\n정리함: 0개, 약 0MB\n"))
        self.assertTrue(busy.is_dir())
        self.assertEqual((lock / "pid").read_text(), "%d\n" % os.getpid())

    def test_open_agent_request_keeps_its_worktree_and_the_lock_is_released(self):
        wt = self.agent_worktree("verify/demo/worker-1-A", "req1")
        done = self.run_clean(STUB_VERDICT="KEEP\n")
        self.assertEqual((done.returncode, done.stdout),
                         (0, "쓰는 중이라 둔다(내장 Agent 검증 요청): verify/demo/worker-1-A\n정리함: 0개, 약 0MB\n"))
        self.assertTrue(wt.is_dir())
        self.assertEqual(self.locks(), [])
        self.assertEqual(self.hook_log.read_text(), "reclaim %s\n" % (self.handoff / "agent-verify/req1.json"))

    def test_lock_is_released_before_the_kept_line_is_written(self):
        self.agent_worktree("verify/demo/worker-1-A", "req1")
        read_end, write_end = os.pipe()
        os.close(read_end)
        try:
            subprocess.run([self.clean], env=dict(self.env, STUB_VERDICT="KEEP\n"), stdout=write_end, stderr=subprocess.DEVNULL)
        finally:
            os.close(write_end)
        self.assertEqual(self.locks(), [])

    def test_closed_agent_request_frees_its_worktree(self):
        wt = self.agent_worktree("verify/demo/worker-1-A", "req1")
        done = self.run_clean(STUB_VERDICT="FREE\n")
        self.assertEqual((done.returncode, done.stdout), (0, "지움: verify/demo/worker-1-A (0MB)\n정리함: 1개, 약 0MB\n"))
        self.assertFalse(wt.exists())
        self.assertEqual(self.locks(), [])

    def test_dry_run_asks_the_hook_without_closing_the_request(self):
        wt = self.agent_worktree("verify/demo/worker-1-A", "req1")
        done = self.run_clean("--dry-run", STUB_VERDICT="FREE\n")
        self.assertEqual(done.stdout, "지움: verify/demo/worker-1-A (0MB)\n지울 것: 1개, 약 0MB (--dry-run)\n")
        self.assertTrue(wt.is_dir())
        self.assertEqual(self.hook_log.read_text(), "reclaim %s dry\n" % (self.handoff / "agent-verify/req1.json"))

    def test_worktree_is_left_when_the_hook_fails_or_answers_something_else(self):
        wt = self.agent_worktree("verify/demo/worker-1-A", "req1")
        failed = self.run_clean(STUB_VERDICT="FREE\n", STUB_RC="3")
        odd = self.run_clean(STUB_VERDICT="MAYBE\n")
        self.assertEqual(failed.stdout, "요청 상태를 확인하지 못해 둔다(verify-agent.py reclaim 끝 코드 3): verify/demo/worker-1-A\n"
                                        "정리함: 0개, 약 0MB\n")
        self.assertEqual(odd.stdout, "요청 상태를 확인하지 못해 둔다(verify-agent.py reclaim 끝 코드 0): verify/demo/worker-1-A\n"
                                     "정리함: 0개, 약 0MB\n")
        self.assertTrue(wt.is_dir())
        self.assertEqual(self.locks(), [])

    def test_lines_come_out_in_order_with_what_the_hook_prints(self):
        self.worktree("check/demo/worker-1")
        self.agent_worktree("verify/demo/worker-1-A", "req1")
        done = subprocess.run([self.clean], env=dict(self.env, STUB_VERDICT="KEEP\n", STUB_SAYS="hook이 한 말\n"),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8")
        self.assertEqual(done.stdout, "지움: check/demo/worker-1 (0MB)\n"
                                      "hook이 한 말\n"
                                      "쓰는 중이라 둔다(내장 Agent 검증 요청): verify/demo/worker-1-A\n"
                                      "정리함: 1개, 약 0MB\n")

    def test_owner_mark_without_a_request_file_does_not_ask_the_hook(self):
        wt = self.worktree("verify/demo/worker-1-B")
        (wt / ".herdr-owner").write_text("agent:gone\n")
        done = self.run_clean()
        self.assertEqual(done.stdout, "지움: verify/demo/worker-1-B (0MB)\n정리함: 1개, 약 0MB\n")
        self.assertFalse(wt.exists() or self.hook_log.exists())

    def test_only_hidden_log_and_out_files_older_than_14_days_are_removed(self):
        old = [self.handoff / ".worker-1.check.log", self.handoff / ".worker-1.verify-T-1.out"]
        kept = [self.handoff / ".fresh.log", self.handoff / "visible.log", self.handoff / ".worker-1.check"]
        for f in old + kept:
            f.write_text("x")
        for f in old + kept[1:]:
            age(f, 20)
        folder = self.handoff / ".folder.log"
        folder.mkdir()
        age(folder, 20)
        done = self.run_clean()
        self.assertEqual((done.returncode, done.stdout), (0, "정리함: 2개, 약 0MB\n"))
        self.assertFalse(any(f.exists() for f in old))
        self.assertTrue(all(f.exists() for f in kept) and folder.is_dir())

    def go_build(self, parent, name, dir_days, file_days):
        d = parent / name
        d.mkdir(parents=True)
        (d / "obj").write_text("x")
        age(d / "obj", file_days)
        age(d, dir_days)
        return d

    def test_go_build_folders_untouched_for_a_day_are_removed(self):
        go_cache = self.cache / "tmp/go"
        stale = self.go_build(self.tmp, "go-build1", 2, 3)
        in_use = self.go_build(self.tmp, "go-build2", 2, 0)
        fresh = self.go_build(self.tmp, "go-build3", 0, 0)
        other = self.go_build(self.tmp, "other-build", 2, 3)
        stale_on_disk = self.go_build(go_cache, "go-build4", 2, 3)
        dry = self.run_clean("--dry-run")
        self.assertEqual(dry.stdout, "지움: %s (0MB)\n지움: %s (0MB)\n지울 것: 2개, 약 0MB (--dry-run)\n" % (stale, stale_on_disk))
        self.assertTrue(stale.is_dir() and stale_on_disk.is_dir())
        done = self.run_clean()
        self.assertEqual((done.returncode, done.stdout),
                         (0, "지움: %s (0MB)\n지움: %s (0MB)\n정리함: 2개, 약 0MB\n" % (stale, stale_on_disk)))
        self.assertFalse(stale.exists() or stale_on_disk.exists())
        self.assertTrue(in_use.is_dir() and fresh.is_dir() and other.is_dir())

    def test_unknown_argument_cleans_nothing_and_exits_2_with_usage(self):
        wt = self.worktree("check/demo/worker-1")
        done = self.run_clean("--help")
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("herdr-clean --dry-run", done.stderr)
        self.assertTrue(wt.is_dir())


if __name__ == "__main__":
    unittest.main()
