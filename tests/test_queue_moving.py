"""herdr-queue가 적는 대기 기록에서 읽은 멈춘 시간: 대기열이 움직이면 새로 재고, 줄을 다시 넣은 것으로는 새로 재지 않는다."""

import os
from pathlib import Path
import shutil
import sys
import time
import unittest

from test_check_gate_branches import BIN, QUEUE, QueueCase, TmpCase, subprocess, wait_until

sys.path.insert(0, str(BIN))
import herdr_lib  # noqa: E402

DEAD = "999999999-x"  # 살아 있을 수 없는 프로세스 번호


class ReadTest(TmpCase):
    def setUp(self):
        super().setUp()
        self.folder = self.tmp / "wait"
        self.folder.mkdir()

    def spans(self, *spans, moved=None):
        for n, text in enumerate(spans):
            (self.folder / ("%d-%d" % (os.getpid(), n))).write_text(text + "\n")
        if moved is not None:
            (self.folder / ".moved").write_text(moved)

    def read(self, now=1000.0):
        return herdr_lib.queue_wait(str(self.folder), now)

    def test_움직인_적이_없으면_기다린_시간이_모두_멈춘_시간이다(self):
        self.spans("100 130", "150 170", "160 175.5")
        self.assertEqual(self.read(), (55.5, 55.5))

    def test_움직인_때마다_멈춘_시간을_새로_재고_가장_긴_것을_낸다(self):
        self.spans("100 200", moved="100.0 2 a\n110.0 1 a\n150.0 1 b\n")
        self.assertEqual(self.read(), (100, 50))
        self.spans("100 200", moved="160.0 1 b\n170.0 1 c\n")
        self.assertEqual(self.read(), (100, 60))

    def test_멈춘_시간은_줄을_다시_넣어_구간이_끊겨도_이어진다(self):
        self.spans("100 140", "145 180", "181 200", moved="120 1 a\n")
        self.assertEqual(self.read(), (94, 74))

    def test_아직_기다리는_줄은_지금까지_세고_죽은_줄은_마지막으로_적은_때까지_센다(self):
        now = time.time()
        self.spans("%.3f" % (now - 50))
        self.assertAlmostEqual(self.read(now)[0], 50, delta=0.01)
        dead = self.folder / DEAD
        dead.write_text("%.3f\n" % (now - 90))
        os.utime(str(dead), (now - 70, now - 70))
        self.assertAlmostEqual(self.read(now)[1], 70, delta=0.01)

    def test_기록이_없거나_깨졌으면_움직이지_않은_것으로_보고_읽을_수_있는_것만_센다(self):
        self.assertEqual(herdr_lib.queue_wait(str(self.tmp / "none"), 10.0), (0, 0))
        self.spans("100 200", "깨짐 1", "")
        (self.folder / "1-binary").write_bytes(b"\xff\xfe\x00")
        (self.folder / "1-folder").mkdir()
        (self.folder / ".moved").write_bytes(b"\xff\xfe 1 a\n\n-5 1 a\nnan 1 a\n")
        self.assertEqual(self.read(), (100, 100))
        (self.folder / ".moved").unlink()
        (self.folder / ".moved").mkdir()
        self.assertEqual(self.read(), (100, 100))


class RecordTest(QueueCase):
    """멈춘 시간은 1초 넘게 기다린 뒤의 값으로 가른다. 대기열은 0.1초마다 본다"""

    def setUp(self):
        super().setUp()
        self.folder = self.tmp / "wait"
        self.folder.mkdir()
        self.holder, _ = self.hold()

    def verifier(self, role="v", cwd=None, given=True):
        env = dict(self.env, HERDR_QUEUE_WAIT_DIR=str(self.folder)) if given else self.env
        p = subprocess.Popen([QUEUE, "run", "--role", role, "--", "true"], env=env, cwd=str(cwd or self.tmp), stderr=subprocess.PIPE, text=True)
        self.started.append(p)
        self.wait_ticket(role, "wait")
        return p

    def mark(self, folder, heavy=None):
        """herdr-verify가 내장 Agent의 검증 worktree에 두는 폴더. 기다린 것을 적을 대기열을 가리킨다"""
        folder.mkdir(parents=True)
        (folder / ".queue").write_text("%s\n" % (heavy or self.env["HERDR_HEAVY_DIR"]), encoding="utf-8")

    def leave(self, p):
        p.terminate()
        self.end(p)

    def now(self, folder=None):
        return herdr_lib.queue_wait(str(folder or self.folder), time.time())

    def assert_moved(self, moved):
        """앞서 1.2초를 기다린 뒤 일어난 일이 움직임이면 멈춘 시간이 그보다 짧은 채 새로 재지고, 아니면 기다린 시간 그대로 이어진다"""
        time.sleep(0.5)
        waited, still = self.now()
        (self.assertGreater if moved else self.assertLess)(waited - still, 0.3)

    def test_실행_중인_줄이_바뀌면_움직임이다(self):
        self.start("next", "2222", "sleep", "60")
        self.wait_ticket("next", "wait")
        self.verifier()
        time.sleep(1.2)
        self.holder.terminate()
        self.wait_ticket("next", "run")
        self.assert_moved(True)

    def test_줄을_다시_넣어_뒤로_간_뒤에도_실행_중인_줄이_바뀌면_움직임이다(self):
        self.leave(self.verifier())
        self.start("next", "2222", "sleep", "60")
        self.wait_ticket("next", "wait")
        self.verifier()
        time.sleep(1.2)
        self.holder.terminate()
        self.wait_ticket("next", "run")
        self.assert_moved(True)

    def test_앞에_선_줄이_빠지면_움직임이다(self):
        ahead = self.start("ahead", "2222", "true")
        self.wait_ticket("ahead", "wait")
        self.verifier()
        time.sleep(1.2)
        self.leave(ahead)
        self.assert_moved(True)

    def test_뒤에_선_줄이_늘거나_빠진_것은_움직임이_아니다(self):
        self.verifier()
        time.sleep(0.6)
        behind = self.start("behind", "2222", "true")
        self.wait_ticket("behind", "wait")
        time.sleep(0.6)
        self.leave(behind)
        self.assert_moved(False)

    def test_급한_줄이_앞에_끼어든_것은_움직임이_아니다(self):
        self.verifier()
        time.sleep(1.2)
        self.start("behind", "2222", "true")
        self.wait_ticket("behind", "wait")
        self.q("urgent", "behind")
        self.assert_moved(False)

    def test_멈춘_대기열에서_두_검증이_번갈아_줄을_다시_넣어도_처음_말고는_움직임이_아니다(self):
        mine, other = self.verifier(), self.start("other", "2222", "true")
        self.wait_ticket("other", "wait")
        for _ in range(4):
            self.leave(mine)
            mine = self.verifier()
            time.sleep(0.3)
            self.leave(other)
            other = self.start("other", "2222", "true")
            self.wait_ticket("other", "wait")
            time.sleep(0.3)
        self.assertIsNone(self.holder.poll())
        waited, still = self.now()
        self.assertGreater(waited, 2)
        self.assertLess(waited - still, 0.3)

    def test_깨진_움직임_기록은_버리고_다시_적는다(self):
        running = self.wait_ticket("h", "run")["id"]
        (self.folder / ".moved").write_text("1 ² %s\n" % running, encoding="utf-8")
        p = self.verifier()
        self.holder.terminate()
        self.assertEqual(self.end(p)[0], 0)
        self.assertGreaterEqual(len((self.folder / ".moved").read_bytes().splitlines()), 2)

    def test_환경_없이도_검증_worktree_안이면_그_폴더에_적고_밖이면_적지_않는다(self):
        marked = self.tmp / "wt" / ".herdr-queue-wait"
        inside = self.tmp / "wt" / "a" / "b"
        inside.mkdir(parents=True)
        self.mark(marked)
        self.verifier(cwd=inside, given=False)
        self.verifier("outside", given=False)
        time.sleep(0.5)
        self.assertGreater(self.now(marked)[0], 0.4)
        self.assertEqual(len([x for x in marked.iterdir() if not x.name.startswith(".")]), 1)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_검증_worktree_안에서_돌린_다른_대기열의_줄은_적지_않는다(self):
        folder = self.tmp / "wt" / ".herdr-queue-wait"
        self.mark(folder, self.tmp / "real")
        self.verifier(cwd=folder.parent, given=False)
        time.sleep(0.3)
        self.assertEqual([x.name for x in folder.iterdir()], [".queue"])

    def test_받은_폴더도_다른_대기열의_것이거나_표시가_깨졌으면_적지_않고_돈다(self):
        marks = {"other": str(self.tmp / "real").encode(), "empty": b"", "binary": b"\xff\xfe\x00\n"}
        folders = [self.tmp / name for name in marks] + [self.tmp / "folder"]
        for folder in folders:
            folder.mkdir()
            if folder.name in marks:
                (folder / ".queue").write_bytes(marks[folder.name])
            else:
                (folder / ".queue").mkdir()
            self.folder = folder
            waiter = self.verifier(folder.name)
            time.sleep(0.3)
            self.assertEqual([x.name for x in folder.iterdir()], [".queue"], folder.name)
            self.leave(waiter)

    def test_받은_폴더에_표시가_없으면_적고_이_대기열을_가리켜도_적는다(self):
        marked = self.tmp / "marked"
        self.mark(marked)
        for folder in self.folder, marked:
            self.folder = folder
            self.verifier(folder.name)
            time.sleep(0.5)
            self.assertGreater(self.now()[0], 0.4, folder.name)

    def test_검증이_끝나_지운_worktree를_뒤늦게_끝난_줄이_되살리지_않는다(self):
        folder = self.tmp / "wt"
        self.mark(folder / ".herdr-queue-wait")
        p = self.verifier(cwd=folder, given=False)
        shutil.rmtree(str(folder))
        self.holder.terminate()
        self.assertEqual(self.end(p)[0], 0)
        self.assertFalse(folder.exists())


if __name__ == "__main__":
    unittest.main()
